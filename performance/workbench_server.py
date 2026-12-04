"""Loopback-only VERSEFORGE Workbench server (GA matrix, reuse-first production, 3D stage & robot dispatch)."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

from performance.console_progress import ConsoleProgressReporter
from performance.error_window import build_error_info, sanitize_error_text, show_error_exit_window
from performance.live_pipeline import DEFAULT_BODY_PROFILE, DEFAULT_ENV_FILE, run_live_pipeline
from performance.preview_server import make_preview_server
from performance.program import file_hash, load_program
from performance.robot_connection import (
    DEFAULT_LOCAL_SDK,
    DEFAULT_REMOTE_ROOT,
    DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
    ParamikoRunner,
    RobotConnection,
    RobotDeployer,
    build_deployment,
)
from performance.window_launcher import open_app_window, wait_for_http_health
from poetry_agent.aesthetics import failure_code
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.ga_matrix import run_ga_poem_matrix
from poetry_agent.studio import STUDIO_PROTOCOL, run_studio
from verseforge_config import load_config

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(__file__).resolve().parent / "workbench_web"


def list_verified_programs(programs_root: Path) -> list[dict]:
    """Discover all verified program packages under programs_root sorted newest first."""
    root = Path(programs_root).resolve()
    if not root.is_dir():
        return []
    discovered = []
    for manifest in root.rglob("program_manifest.json"):
        pkg_dir = manifest.parent.resolve()
        if any(part.is_symlink() for part in [pkg_dir, *pkg_dir.parents]):
            continue
        try:
            mtime = manifest.stat().st_mtime
        except OSError:
            mtime = 0.0
        discovered.append((mtime, pkg_dir))
    discovered.sort(key=lambda item: item[0], reverse=True)

    items = []
    seen_ids = set()
    for _, pkg_dir in discovered:
        try:
            loaded = load_program(pkg_dir)
            pid = file_hash(pkg_dir / "program_manifest.json")
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        items.append({
            "id": pid,
            "title": loaded["title"],
            "directory_name": pkg_dir.name,
            "directory": str(pkg_dir),
            "duration_s": loaded["duration_s"],
            "fps": loaded["fps"],
            "body_sha256": loaded.get("body_sha256"),
            "reviewed_for_hardware": bool((loaded.get("hardware") or {}).get("reviewed_for_hardware")),
        })
    return items


class Studio:
    def __init__(
        self,
        database,
        runner=run_studio,
        *,
        config: dict | None = None,
        mock_mode: bool = False,
        allow_gui: bool = True,
        window_mode: str = "app",
        error_window: bool = True,
        preview_port: int = 8766,
        programs_root: Path | None = None,
        runtime_root: Path | None = None,
        work_root: Path | None = None,
        console: ConsoleProgressReporter | None = None,
        window_opener=open_app_window,
        error_presenter=show_error_exit_window,
        server_ref: list | None = None,
        preview_embedding_origins=(),
    ):
        self.database, self.runner = Path(database), runner
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.config = dict(config or load_config())
        self.mock_mode = bool(mock_mode)
        self.allow_gui = bool(allow_gui)
        self.window_mode = window_mode
        self.error_window = bool(error_window)
        self.preview_port = int(preview_port)
        self.actual_preview_port = int(preview_port)
        self.programs_root = Path(programs_root or (ROOT / "var" / "programs")).resolve()
        self.runtime_root = Path(runtime_root or (ROOT / "var" / "runtime")).resolve()
        self.work_root = Path(work_root or (ROOT / "var")).resolve()
        self.console = console or ConsoleProgressReporter()
        self.window_opener = window_opener
        self.error_presenter = error_presenter
        self.server_ref = server_ref or []
        self.preview_embedding_origins = tuple(preview_embedding_origins)

        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.tokens: dict[str, str] = {}
        self.live_jobs: dict[str, dict] = {}
        self.live_workflows: dict[str, dict] = {}
        self._preview_server = None
        self._preview_thread = None

        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs("
                "id TEXT PRIMARY KEY, created REAL, prompt TEXT, status TEXT, result TEXT, error TEXT, request TEXT)"
            )
            if "request" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN request TEXT")
            db.execute(
                "UPDATE jobs SET status='failed', error='服务曾重启，请重新生成。' "
                "WHERE status NOT IN ('completed','awaiting_selection','failed')"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS workflows("
                "id TEXT PRIMARY KEY, job_id TEXT, created REAL, status TEXT, payload TEXT)"
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database)
        try:
            with db:
                yield db
        finally:
            db.close()

    def preview_url(self) -> str:
        return f"http://127.0.0.1:{self.actual_preview_port}/"

    def ensure_preview_server(self, default_program: Path | None = None) -> str:
        """Start or reuse the 3D robot Display Stage server and refresh its catalog."""
        with self.lock:
            if self._preview_server is not None:
                try:
                    if default_program is not None:
                        pid = self._preview_server.catalog.set_default(Path(default_program))
                        if pid and pid in self._preview_server.catalog.snapshots:
                            self._preview_server.snapshot = self._preview_server.catalog.snapshots[pid]
                    self._preview_server.catalog.refresh()
                except Exception:
                    pass
                return self.preview_url()

            if self.preview_port > 0:
                try:
                    health = wait_for_http_health(f"http://127.0.0.1:{self.preview_port}/", timeout_s=0.6)
                    same_roots = (
                        health.get("application") == "VF-Preview"
                        and health.get("programs_root") == str(self.programs_root)
                        and health.get("runtime_root") == str(self.runtime_root)
                    )
                    if same_roots:
                        self.actual_preview_port = self.preview_port
                        return self.preview_url()
                except Exception:
                    pass

            default_dir = Path(default_program) if default_program else (self.programs_root / "jianggan-native-v1")
            port_free = False
            if self.preview_port > 0:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.25)
                    port_free = s.connect_ex(("127.0.0.1", self.preview_port)) != 0
            bind_port = self.preview_port if (self.preview_port > 0 and port_free) else 0
            server = make_preview_server(
                default_dir,
                bind_port,
                programs_root=self.programs_root,
                runtime_root=self.runtime_root,
                embedding_origins=self.preview_embedding_origins,
            )
            self._preview_server = server
            self.actual_preview_port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self._preview_thread = thread
            return self.preview_url()

    def close_preview_server(self) -> None:
        with self.lock:
            if self._preview_server is not None:
                try:
                    self._preview_server.shutdown()
                    self._preview_server.server_close()
                except Exception:
                    pass
                self._preview_server = None
                self._preview_thread = None

    def open_display_stage(self, *, program_id: str | None = None, mode: str = "robot", title: str = "") -> dict:
        base_url = self.ensure_preview_server()
        qs = []
        if program_id:
            qs.append(f"id={program_id}")
        if mode in ("robot", "local"):
            qs.append(f"mode={mode}")
        url = base_url + ("?" + "&".join(qs) if qs else "")
        res = self.window_opener(url, title=title or "VERSEFORGE · 3D 展示台", window_mode=self.window_mode)
        self.console.info("preview", f"3D 展示台已自动弹出：{url} ({res.get('method', res.get('reason', 'ok'))})", percent=84)
        return {"url": url, **res}

    def update(self, identity, state, result=None, error=None):
        with self.connect() as db:
            db.execute(
                "UPDATE jobs SET status=?, result=COALESCE(?,result), error=? WHERE id=?",
                (state, json.dumps(result, ensure_ascii=False) if result is not None else None, error, identity),
            )

    def add(self, data):
        with self.lock, self.connect() as db:
            active = db.execute(
                "SELECT count(*) FROM jobs WHERE status NOT IN ('completed','awaiting_selection','failed')"
            ).fetchone()[0]
            if active >= 3:
                raise OverflowError("已有任务正在创作，请稍候。")
            identity = uuid4().hex
            db.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",
                (identity, time.time(), data["prompt"], "queued", None, None, json.dumps(data, ensure_ascii=False)),
            )
            self.live_jobs[identity] = {
                "stage": "queued",
                "percent": 1,
                "completed_candidates": 0,
                "total_candidates": int(data.get("ga_generations", 3)) * int(data.get("ga_population", 3))
                if data.get("ga_matrix", True)
                else 1,
                "rows": [],
                "logs": ["已加入创作队列..."],
            }
        self.pool.submit(self.work, identity, data)
        return identity

    def work(self, identity, data):
        phase = "queued"
        logs: list[str] = []

        def push_log(msg: str) -> None:
            logs.append(sanitize_error_text(msg))
            if len(logs) > 80:
                del logs[:-80]

        def progress(state):
            nonlocal phase
            phase = state
            push_log(f"阶段切换 -> {state}")
            self.update(identity, state)
            with self.lock:
                if identity in self.live_jobs:
                    self.live_jobs[identity]["stage"] = state
                    self.live_jobs[identity]["logs"] = list(logs)

        try:
            use_ga = bool(data.get("ga_matrix", True)) and self.runner is run_studio
            use_mock = bool(data.get("mock", self.mock_mode))
            if use_ga:
                gens = int(data.get("ga_generations", 3))
                pop = int(data.get("ga_population", 3))
                self.update(identity, "planning")
                push_log(f"启动 {gens} 代 × {pop} 候选遗传算法诗稿矩阵（mock={use_mock}）")

                def on_ga_event(event: dict) -> None:
                    self.console.on_ga_event(event)
                    kind = event.get("event")
                    with self.lock:
                        live = self.live_jobs.setdefault(identity, {})
                        live["percent"] = event.get("percent", live.get("percent", 5))
                        if kind == "ga_stage":
                            live["stage"] = event.get("stage", "planning")
                            push_log(event.get("message", ""))
                        elif kind == "ga_brief":
                            live["brief"] = event.get("brief")
                            live["total_candidates"] = event.get("total_candidates", gens * pop)
                            push_log(f"题目解析完成，开始演化 {live['total_candidates']} 首候选")
                        elif kind == "ga_candidate":
                            live["stage"] = "evolving"
                            live["completed_candidates"] = event.get("completed_candidates", 0)
                            live["total_candidates"] = event.get("total_candidates", gens * pop)
                            live["rows"] = event.get("rows", [])
                            cand = event.get("candidate") or {}
                            poem = cand.get("poem") or {}
                            push_log(
                                f"{cand.get('id')} [{cand.get('operator_label')}] "
                                f"《{poem.get('title', '无题')}》 适应度={cand.get('fitness')}"
                            )
                        live["logs"] = list(logs)

                result = run_ga_poem_matrix(
                    data["prompt"],
                    genre=data.get("genre", "modern"),
                    style_mode=data.get("style_mode", "rpe_v6"),
                    expansion_mode=data.get("expansion_mode", "expand_v1"),
                    expansion_model=data.get("expansion_model", "deepseek-reasoner"),
                    auto_polish=data.get("auto_polish", "off") == "on",
                    preference=data.get("preference", ""),
                    previous=data.get("previous"),
                    generations=gens,
                    population_size=pop,
                    mock=use_mock,
                    progress_cb=on_ga_event,
                )
                result["poem"] = result.get("recommended_poem")
                self.console.print_ga_matrix_summary(result)
                self.update(identity, "awaiting_selection", result)
                with self.lock:
                    self.live_jobs.pop(identity, None)
                return

            options = (
                {
                    "independent_editor": data.get("auto_polish", "off") == "on",
                    "candidate_count": 2,
                    "style_mode": data.get("style_mode", "rpe_v6"),
                    "expansion_mode": data.get("expansion_mode", "expand_v1"),
                    "expansion_model": data.get("expansion_model", "deepseek-reasoner"),
                    "classical_mode": "methods_evolution",
                }
                if self.runner is run_studio
                else {}
            )
            result = self.runner(
                data["prompt"],
                data["genre"],
                data["preference"],
                data.get("previous"),
                progress=progress,
                **options,
            )
            self.update(identity, "completed", result)
            with self.lock:
                self.live_jobs.pop(identity, None)
        except Exception as error:
            code = failure_code(error)
            messages = {
                "output_length": "这次创作超出输出上限，请重试或缩短样题。",
                "workflow_budget_exhausted": "本次创作已达到总预算，未能完成初稿。",
                "service_error": "创作服务暂时未能完成请求，请稍后再试。",
            }
            user_msg = messages.get(code, sanitize_error_text(str(error)) or "这次题目理解或生成未完成，请重试。")
            err_info = build_error_info(stage=phase or "ga_matrix", exc=error, message=user_msg, exit_code=2, logs=logs)
            self.console.error_box(err_info)
            self.error_presenter(err_info, blocking=False, allow_gui=self.allow_gui and self.error_window)
            self.update(identity, "failed", result={"failure_code": code, "phase": phase, "error_report": err_info}, error=user_msg)
            with self.lock:
                self.live_jobs.pop(identity, None)

    def jobs(self, identity=None):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = (
                db.execute("SELECT * FROM jobs WHERE id=?", (identity,)).fetchall()
                if identity
                else db.execute("SELECT id,created,prompt,status,error,result FROM jobs ORDER BY created DESC LIMIT 60").fetchall()
            )
        values = [dict(row) for row in rows]
        for row in values:
            if "result" in row:
                row["result"] = json.loads(row["result"]) if row["result"] else None
                if not identity:
                    res = row["result"] or {}
                    row["title"] = (res.get("poem") or res.get("recommended_poem") or {}).get("title")
                    del row["result"]
            if "request" in row:
                row["request"] = json.loads(row["request"]) if row["request"] else {}
        if identity and values:
            with self.lock:
                live = self.live_jobs.get(identity)
                if live:
                    values[0]["live_progress"] = dict(live)
            return values[0]
        return None if identity else values

    def _save_workflow(self, wf_id: str, job_id: str, payload: dict) -> None:
        safe = json.loads(json.dumps(payload, ensure_ascii=False))
        with self.lock:
            self.live_workflows[wf_id] = safe
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO workflows(id, job_id, created, status, payload) VALUES(?,?,?,?,?)",
                (wf_id, job_id, safe.get("created", time.time()), safe.get("status", "running"), json.dumps(safe, ensure_ascii=False)),
            )

    def get_workflow(self, wf_id: str) -> dict | None:
        with self.lock:
            if wf_id in self.live_workflows:
                return dict(self.live_workflows[wf_id])
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT payload FROM workflows WHERE id=?", (wf_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def get_playable_workflow(self, identity: str) -> dict | None:
        """Rebind a persisted render to the active preview server after a restart."""
        from urllib.parse import parse_qs, urlencode, urlsplit
        from .program import file_hash

        row = self.get_workflow(identity)
        if not row or row.get("status") != "completed" or not row.get("program_id") or not row.get("program_dir"):
            return row
        old = urlsplit(row.get("preview_url") or "")
        mode = "robot" if parse_qs(old.query).get("mode") == ["robot"] else "local"
        with self.lock:
            directory = Path(row["program_dir"]).resolve()
            directory.relative_to(self.programs_root)
            identity_hash = row["program_id"]
            if file_hash(directory / "program_manifest.json") != identity_hash:
                raise ValueError("排演节目包校验失败，未播放。")
            server = self._preview_server
            if server is None:
                self.ensure_preview_server(directory)
            elif identity_hash not in server.catalog.snapshots:
                self.ensure_preview_server(directory)
            if self._preview_server is not None:
                try:
                    self._preview_server.catalog.get(identity_hash)
                except KeyError as exc:
                    raise ValueError("找不到通过校验的排演节目包。") from exc
            url = self.preview_url() + "?" + urlencode({"id":identity_hash,"mode":mode})
        return {**row,"preview_url":url}

    def start_production_workflow(
        self,
        *,
        job_id: str,
        poem: dict | None,
        candidate_id: str | None,
        genre: str,
        options: dict,
        existing_program_dir: Path | None = None,
        transient_password: str | None = None,
        ssh_runner=None,
        cancel_event=None,
    ) -> str:
        wf_id = "wf-" + uuid4().hex[:12]
        created = time.time()
        wf_state = {
            "id": wf_id,
            "job_id": job_id,
            "candidate_id": candidate_id,
            "created": created,
            "status": "running",
            "stage": "initializing",
            "percent": 15,
            "reused_program": False,
            "program_dir": str(existing_program_dir) if existing_program_dir else None,
            "program_id": None,
            "preview_url": None,
            "signal_verification": None,
            "error_report": None,
            "logs": ["正在初始化节目制作与实机联动流水线..."],
        }
        self._save_workflow(wf_id, job_id, wf_state)
        self.pool.submit(
            self._run_production_workflow,
            wf_id,
            job_id,
            poem,
            candidate_id,
            genre,
            options,
            existing_program_dir,
            transient_password,
            ssh_runner,
            cancel_event,
        )
        return wf_id

    def _run_production_workflow(
        self,
        wf_id: str,
        job_id: str,
        poem: dict | None,
        candidate_id: str | None,
        genre: str,
        options: dict,
        existing_program_dir: Path | None,
        transient_password: str | None,
        ssh_runner=None,
        cancel_event=None,
    ) -> None:
        wf_state = self.get_workflow(wf_id) or {"id": wf_id, "job_id": job_id, "logs": []}
        logs: list[str] = list(wf_state.get("logs") or [])
        stamp = time.strftime("%Y%m%d-%H%M%S")
        work_dir = (self.work_root / f"wf-{stamp}-{wf_id[-6:]}").resolve()
        mode = options.get("robot_mode") or self.config.get("robot_mode", "simulate")
        host = (options.get("host") or self.config.get("host") or "").strip() or None
        voice_engine = options.get("voice_engine") or self.config.get("voice_engine", "auto")
        transport = options.get("transport") or self.config.get("transport", "auto")
        overwrite = bool(options.get("overwrite", False))
        use_mock = bool(options.get("mock", self.mock_mode))
        if use_mock and voice_engine == "auto":
            voice_engine = "mock"

        def push_log(msg: str) -> None:
            logs.append(sanitize_error_text(msg))
            if len(logs) > 100:
                del logs[:-100]

        def save_state(**updates) -> None:
            wf_state.update(updates)
            wf_state["logs"] = list(logs)
            self._save_workflow(wf_id, job_id, wf_state)

        def on_progress(ev: dict) -> None:
            self.console.on_pipeline_event(ev)
            stage = ev.get("stage", "")
            st = ev.get("state", "")
            detail = ev.get("detail", "")
            pct_map = {
                "poem": 25,
                "audio": 45,
                "plan": 62,
                "build": 75,
                "preview": 82,
                "upload": 86,
                "check": 90,
                "play": 95,
                "execute": 98 if st == "done" else 90,
            }
            push_log(f"[{stage}] {st}" + (f" ({detail})" if detail else ""))
            save_state(stage=f"{stage}:{st}", percent=pct_map.get(stage, wf_state.get("percent", 50)))

        def on_ready(info: dict) -> None:
            self.ensure_preview_server(Path(info["program_dir"]))
            display_mode = "robot" if mode in ("live", "simulate") else "local"
            opened = self.open_display_stage(
                program_id=info["program_id"],
                mode=display_mode,
                title=info.get("title", ""),
            )
            push_log(f"节目包就绪并已弹出 3D 展示台：{opened['url']}")
            save_state(
                program_dir=info["program_dir"],
                program_id=info["program_id"],
                preview_url=opened["url"],
                percent=85,
            )

        def on_telemetry(row: dict) -> None:
            self.console.on_telemetry_event(row)
            ev_name = row.get("event")
            if ev_name in ("started", "hal_feedback", "finished", "failed"):
                push_log(f"[信号] {ev_name}: {row.get('status') or row.get('feedback_kind') or row.get('session_id') or ''}")
                save_state()

        # Pass transient SSH password strictly via a temporary env var scoped to this call if supplied
        injected_env_name = None
        previous_env_val = None
        password_env = (options.get("password_env") or self.config.get("password_env") or "").strip() or None
        try:
            if transient_password:
                injected_env_name = f"VF_TMP_SSH_{wf_id[-8:].upper()}"
                previous_env_val = os.environ.get(injected_env_name)
                os.environ[injected_env_name] = transient_password
                password_env = injected_env_name

            poem_file = None
            if existing_program_dir is None:
                if not poem or not poem.get("title") or not poem.get("lines"):
                    raise ValueError("未提供有效的选定诗稿")
                creation_dir = work_dir / "creation"
                creation_dir.mkdir(parents=True, exist_ok=True)
                poem_file = creation_dir / "poem.json"
                poem_file.write_text(json.dumps({"poem": poem, "title": poem["title"], "lines": poem["lines"]}, ensure_ascii=False, indent=2), encoding="utf-8")

            res = run_live_pipeline(
                work_dir=work_dir,
                poem_path=poem_file,
                program_out=self.programs_root / work_dir.name,
                sdk_root=Path(options.get("sdk_root") or self.config.get("sdk_root") or DEFAULT_LOCAL_SDK),
                body_profile=Path(options.get("body_profile") or self.config.get("body_profile") or DEFAULT_BODY_PROFILE),
                body_source=options.get("body_source") or self.config.get("body_source", "forms"),
                form_catalog=options.get("form_catalog") or self.config.get("form_catalog") or None,
                genre=genre or "modern",
                voice_engine=voice_engine,
                audio_dir=options.get("audio_dir"),
                env_file=DEFAULT_ENV_FILE,
                overwrite=overwrite,
                mode=mode,
                transport=transport,
                host=host,
                user=options.get("user") or self.config.get("user", "robot"),
                port=int(options.get("port") or self.config.get("port", 22)),
                identity=Path(options["identity"]) if options.get("identity") else (Path(self.config["identity"]) if self.config.get("identity") else None),
                password_env=password_env,
                remote_sdk=options.get("remote_sdk") or self.config.get("remote_sdk", DEFAULT_REMOTE_SDK),
                remote_root=options.get("remote_root") or self.config.get("remote_root", DEFAULT_REMOTE_ROOT),
                domain_id=int(options.get("domain_id") or self.config.get("domain_id", 100)),
                dds_profile=(options.get("dds_profile") or self.config.get("dds_profile") or "").strip() or None,
                telemetry=self.runtime_root / "telemetry.jsonl",
                allow_unreviewed_safe=not bool(options.get("strict_hardware_review", self.config.get("strict_hardware_review", False))),
                fast_simulate=bool(options.get("fast_simulate", self.config.get("fast_simulate", False))),
                progress_cb=on_progress,
                on_program_ready=on_ready,
                on_telemetry_event=on_telemetry,
                mock_choreography=use_mock,
                existing_program_dir=existing_program_dir,
                programs_root=self.programs_root,
                ssh_runner=ssh_runner,
                cancel_event=cancel_event,
            )
            push_log(f"全流程完成！reused_program={res.get('reused_program')} | signal_verified={res.get('signal_verification', {}).get('dispatched_verified')}")
            save_state(
                status="completed",
                stage="completed",
                percent=100,
                reused_program=bool(res.get("reused_program")),
                program_dir=res.get("program_dir"),
                program_id=res.get("program_id"),
                signal_verification=res.get("signal_verification"),
            )
        except InterruptedError:
            push_log('用户已请求立即停止，本次播放已取消。')
            save_state(status='stopped',stage='stopped')
        except Exception as exc:
            err_info = build_error_info(
                stage=wf_state.get("stage") or "production",
                exc=exc,
                exit_code=2,
                logs=logs,
                work_dir=work_dir,
            )
            self.console.error_box(err_info)
            self.error_presenter(
                err_info,
                blocking=False,
                allow_gui=self.allow_gui and self.error_window,
                work_dir=work_dir,
            )
            push_log(f"异常退出：{err_info['summary']}")
            save_state(status="failed", stage="failed", error_report=err_info)
        finally:
            if injected_env_name:
                if previous_env_val is None:
                    os.environ.pop(injected_env_name, None)
                else:
                    os.environ[injected_env_name] = previous_env_val


class Handler(BaseHTTPRequestHandler):
    server_version = "VERSEFORGE"

    def log_message(self, *_):
        pass

    @property
    def studio(self) -> Studio:
        return self.server.studio

    def send(self, code, payload, content_type="application/json; charset=utf-8", cookie=None):
        body = (
            payload.encode("utf-8")
            if isinstance(payload, str)
            else payload
            if isinstance(payload, bytes)
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'",
        )
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") in {
            f"localhost:{self.server.server_port}",
            f"127.0.0.1:{self.server.server_port}",
        }

    def session(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            value = cookie.get("verseforge")
            return value.value if value and value.value in self.studio.tokens else None
        except Exception:
            return None

    def _check_post_security(self) -> tuple[bool, bytes]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send(400, {"error": "请求格式无效。"})
            return False, b""
        if not 0 <= length <= 80000:
            self.send(400, {"error": "请求内容过长或无效。"})
            return False, b""
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        origin = self.headers.get("Origin")
        expected = {
            f"http://localhost:{self.server.server_port}",
            f"http://127.0.0.1:{self.server.server_port}",
        }
        session = self.session()
        if (
            not self.valid_host()
            or not session
            or (origin is not None and origin not in expected)
            or not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), self.studio.tokens.get(session, "invalid"))
        ):
            self.send(403, {"error": "请求未通过本机会话校验，请刷新网页。"})
            return False, b""
        return True, raw_body

    def do_GET(self):
        if not self.valid_host():
            return self.send(403, {"error": "仅允许本机访问。"})
        path = urlsplit(self.path).path
        if path == "/health":
            return self.send(
                200,
                {
                    "application": "VERSEFORGE",
                    "pid": os.getpid(),
                    "workflow_protocol": STUDIO_PROTOCOL,
                    "preview_url": self.studio.preview_url(),
                },
            )
        if path == "/api/session":
            identity = self.session() or secrets.token_urlsafe(32)
            with self.studio.lock:
                if len(self.studio.tokens) >= 128 and identity not in self.studio.tokens:
                    return self.send(429, {"error": "会话数量已满，请重启本地服务。"})
                self.studio.tokens.setdefault(identity, secrets.token_urlsafe(32))
            try:
                DeepSeekClient()
                configured = True
            except ValueError:
                configured = bool(self.studio.mock_mode)
            return self.send(
                200,
                {"csrf": self.studio.tokens[identity], "configured": configured, "mock_mode": self.studio.mock_mode},
                cookie=f"verseforge={identity}; HttpOnly; SameSite=Strict; Path=/",
            )
        if path.startswith("/api/"):
            if not self.session():
                return self.send(401, {"error": "请刷新页面后重试。"})
            if path == "/api/config":
                return self.send(
                    200,
                    {
                        "config": self.studio.config,
                        "mock_mode": self.studio.mock_mode,
                        "allow_gui": self.studio.allow_gui,
                        "preview_url": self.studio.preview_url(),
                        "studio_url": f"http://127.0.0.1:{self.server.server_port}/",
                    },
                )
            if path == "/api/programs":
                return self.send(200, {"programs": list_verified_programs(self.studio.programs_root)})
            if path == "/api/jobs":
                return self.send(200, self.studio.jobs())
            if path.startswith("/api/jobs/"):
                identity = path.removeprefix("/api/jobs/")
                if len(identity) == 32 and all(c in "0123456789abcdef" for c in identity):
                    row = self.studio.jobs(identity)
                    return self.send(200, row) if row else self.send(404, {"error": "未找到作品。"})
            if path.startswith("/api/workflows/"):
                wf_id = path.removeprefix("/api/workflows/")
                if wf_id.startswith("wf-") and len(wf_id) <= 32:
                    wf = self.studio.get_workflow(wf_id)
                    return self.send(200, wf) if wf else self.send(404, {"error": "未找到流程任务。"})
            return self.send(404, {"error": "不存在的接口。"})

        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
        }
        if path not in assets:
            return self.send(404, {"error": "页面不存在。"})
        filename, content_type = assets[path]
        self.send(200, (ASSETS / filename).read_bytes(), content_type)

    def do_POST(self):
        ok, raw_body = self._check_post_security()
        if not ok:
            return
        path = urlsplit(self.path).path

        if path == "/api/shutdown":
            self.send(200, {"status": "shutting_down"})
            if self.studio.server_ref:
                srv = self.studio.server_ref[0]
                threading.Thread(target=srv.shutdown, daemon=True).start()
            return

        try:
            data = json.loads(raw_body) if raw_body else {}
            if not isinstance(data, dict):
                raise ValueError("请求体须为 JSON 对象")
        except (ValueError, UnicodeError):
            return self.send(400, {"error": "JSON 请求格式无效。"})

        if path == "/api/jobs":
            try:
                prompt = data.get("prompt")
                genre = data.get("genre", "modern")
                preference = data.get("preference", "")
                style_mode = data.get("style_mode", "rpe_v6")
                expansion_mode = data.get("expansion_mode", "expand_v1")
                expansion_model = data.get("expansion_model", "deepseek-reasoner")
                auto_polish = data.get("auto_polish", "off")
                ga_matrix = bool(data.get("ga_matrix", True))
                ga_generations = int(data.get("ga_generations", self.studio.config.get("ga_generations", 3)))
                ga_population = int(data.get("ga_population", self.studio.config.get("ga_population", 3)))
                if not isinstance(prompt, str) or not 2 <= len(prompt.strip()) <= 10000 or not isinstance(preference, str) or len(preference) > 2000:
                    raise ValueError("请填写 2—10000 字的创作题目。")
                if genre not in ("auto", "modern", "gushi", "wujue", "qijue", "wulv", "qilv", "ci"):
                    raise ValueError("不支持的体裁。")
                if style_mode not in ("standard", "rpe_v4", "rpe_v6", "vfse_v2"):
                    raise ValueError("不支持的风格引擎。")
                if expansion_mode not in ("expand_v1", "native_studio", "none"):
                    raise ValueError("不支持的扩写模式。")
                if expansion_model not in ("default", "deepseek-flash", "deepseek-chat", "deepseek-reasoner"):
                    raise ValueError("不支持的扩写模型。")
                if auto_polish not in ("on", "off"):
                    raise ValueError("自动打磨参数无效。")
                if not 1 <= ga_generations <= 5 or not 2 <= ga_population <= 6:
                    raise ValueError("演化代数须为 1—5，每代种群须为 2—6。")
                previous = data.get("previous")
                if previous is not None:
                    from poetry_agent.core import Poem

                    parsed_prev = Poem.parse(json.dumps(previous), allow_stanza_breaks=True)
                    previous = {"title": parsed_prev.title, "lines": parsed_prev.lines}
                    if len(json.dumps(previous)) > 15000:
                        raise ValueError("上一稿内容过长。")
                identity = self.studio.add({
                    "prompt": prompt.strip(),
                    "genre": genre,
                    "style_mode": style_mode,
                    "expansion_mode": expansion_mode,
                    "expansion_model": expansion_model,
                    "auto_polish": auto_polish,
                    "preference": preference,
                    "previous": previous,
                    "ga_matrix": ga_matrix,
                    "ga_generations": ga_generations,
                    "ga_population": ga_population,
                    "mock": bool(data.get("mock", self.studio.mock_mode)),
                })
                return self.send(202, {"id": identity})
            except OverflowError as error:
                return self.send(429, {"error": str(error)})
            except (ValueError, TypeError, KeyError, UnicodeError) as error:
                return self.send(400, {"error": str(error) or "请填写完整样题，并检查输入长度。"})

        if path.startswith("/api/jobs/") and path.endswith("/produce"):
            job_id = path.removeprefix("/api/jobs/").removesuffix("/produce")
            job = self.studio.jobs(job_id) if (len(job_id) == 32 and all(c in "0123456789abcdef" for c in job_id)) else None
            if not job:
                return self.send(404, {"error": "未找到对应的创作任务。"})
            result = job.get("result") or {}
            cand_id = data.get("candidate_id")
            poem = data.get("poem")
            genre = data.get("genre") or result.get("genre") or (job.get("request") or {}).get("genre") or "modern"
            if cand_id:
                cand = (result.get("candidates_by_id") or {}).get(cand_id)
                if not cand:
                    return self.send(400, {"error": f"未找到候选诗稿 {cand_id}。"})
                poem = cand["poem"]
            elif not poem:
                poem = result.get("recommended_poem") or result.get("poem")
            if not isinstance(poem, dict) or not poem.get("title") or not poem.get("lines"):
                return self.send(400, {"error": "请先选择一首候选诗稿。"})
            wf_id = self.studio.start_production_workflow(
                job_id=job_id,
                poem=poem,
                candidate_id=cand_id,
                genre=genre,
                options=data,
                transient_password=data.get("password") or None,
            )
            return self.send(202, {"workflow_id": wf_id})

        if path == "/api/programs/dispatch":
            prog_id = data.get("program_id")
            prog_dir_raw = data.get("program_dir")
            target_dir = None
            if prog_dir_raw:
                p = Path(prog_dir_raw).resolve()
                if p.is_relative_to(self.studio.programs_root) and (p / "program_manifest.json").is_file():
                    target_dir = p
            elif prog_id:
                for row in list_verified_programs(self.studio.programs_root):
                    if row["id"] == prog_id:
                        target_dir = Path(row["directory"])
                        break
            if target_dir is None:
                return self.send(404, {"error": "未找到已校验的节目包，无法免编译下发。"})
            wf_id = self.studio.start_production_workflow(
                job_id="direct-reuse",
                poem=None,
                candidate_id=None,
                genre="modern",
                options=data,
                existing_program_dir=target_dir,
                transient_password=data.get("password") or None,
            )
            return self.send(202, {"workflow_id": wf_id, "reused_program": True})

        if path == "/api/preview/open":
            prog_id = data.get("program_id")
            mode = "robot" if data.get("mode") == "robot" else "local"
            opened = self.studio.open_display_stage(program_id=prog_id, mode=mode)
            return self.send(200, opened)

        if path == "/api/robot/check":
            host = (data.get("host") or self.studio.config.get("host") or "").strip()
            if not host:
                return self.send(400, {"error": "请填写机器人 IP 地址。"})
            password_runner = None
            try:
                cfg = RobotConnection(
                    host=host,
                    user=data.get("user") or self.studio.config.get("user", "robot"),
                    port=int(data.get("port") or self.studio.config.get("port", 22)),
                    identity=(data.get("identity") or self.studio.config.get("identity") or "").strip() or None,
                    remote_sdk=data.get("remote_sdk") or self.studio.config.get("remote_sdk", DEFAULT_REMOTE_SDK),
                    remote_root=data.get("remote_root") or self.studio.config.get("remote_root", DEFAULT_REMOTE_ROOT),
                    domain_id=int(data.get("domain_id") or self.studio.config.get("domain_id", 100)),
                    dds_profile=(data.get("dds_profile") or self.studio.config.get("dds_profile") or "").strip() or None,
                )
                secret = data.get("password") or ""
                if not secret and data.get("password_env"):
                    secret = os.environ.get(str(data["password_env"]), "")
                if secret:
                    password_runner = ParamikoRunner(cfg, secret)
                deployer = RobotDeployer(
                    cfg,
                    telemetry=self.studio.runtime_root / "telemetry.jsonl",
                    **({"run": password_runner, "popen": password_runner.popen} if password_runner else {}),
                )
                deployment = build_deployment(None)
                upload_res = deployer.upload(deployment, dry_run=False)
                check_res = deployer.check(deployment, program=False, dry_run=False, transport=data.get("transport") or "auto")
                return self.send(200, {"status": "ready", "host": host, "upload": upload_res, "check": check_res})
            except Exception as exc:
                return self.send(200, {"status": "failed", "host": host, "error": sanitize_error_text(str(exc))})
            finally:
                if password_runner:
                    password_runner.close()

        return self.send(404, {"error": "不存在的接口。"})


def make_server(
    port: int = 8765,
    database=None,
    runner=run_studio,
    *,
    config: dict | None = None,
    mock_mode: bool = False,
    allow_gui: bool = True,
    window_mode: str = "app",
    error_window: bool = True,
    preview_port: int = 8766,
    programs_root: Path | None = None,
    runtime_root: Path | None = None,
    work_root: Path | None = None,
    console: ConsoleProgressReporter | None = None,
    window_opener=open_app_window,
    error_presenter=show_error_exit_window,
):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server_ref = [server]
    server.studio = Studio(
        database or ROOT / "var/studio.sqlite3",
        runner,
        config=config,
        mock_mode=mock_mode,
        allow_gui=allow_gui,
        window_mode=window_mode,
        error_window=error_window,
        preview_port=preview_port,
        programs_root=programs_root,
        runtime_root=runtime_root,
        work_root=work_root,
        console=console,
        window_opener=window_opener,
        error_presenter=error_presenter,
        server_ref=server_ref,
    )
    return server


def main():
    parser = argparse.ArgumentParser(description="VERSEFORGE 本地创作与实机联调工作台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--preview-port", type=int, default=8766)
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    load_env(ROOT / ".env")
    server = make_server(args.port, mock_mode=args.mock, preview_port=args.preview_port)
    preview_url = server.studio.ensure_preview_server()
    studio_url = f"http://127.0.0.1:{server.server_port}/"
    print(f"VERSEFORGE {studio_url} (3D展示台: {preview_url})", flush=True)
    if not args.no_open:
        open_app_window(studio_url, title="VERSEFORGE · 创作工作台")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.studio.close_preview_server()
        server.server_close()
        server.studio.pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
