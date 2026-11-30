"""Non-blocking end-to-end robot performance pipeline with real-time status.txt.

Runs: poem -> audio/timeline -> API face+body choreography (with bounded retry)
-> verified program package + HTML preview -> simulate or live robot playback.
Zero interactive prompts and zero mid-pipeline agent handoff stalls.
"""
from __future__ import annotations

from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys

from .program import build_program, load_program, plan_project, read_json, write_json, write_preview
from .robot_connection import (
    DEFAULT_LOCAL_SDK,
    DEFAULT_REMOTE_ROOT,
    DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
    ParamikoRunner,
    RobotConnection,
    RobotDeployer,
    build_deployment,
    inspect_local_sdk,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BODY_PROFILE = REPO_ROOT / "examples" / "body-profile-sdk.json"
DEFAULT_ENV_FILE = REPO_ROOT / ".env"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def render_pipeline_status(state: dict) -> str:
    completed = ", ".join(state.get("completed_stages") or []) or "none"
    mode_label = state.get("mode", "simulate")
    if state.get("host"):
        mode_label = f"{mode_label} (host={state['host']})"
    lines = [
        "VERSEFORGE ROBOT LIVE PIPELINE STATUS",
        "=====================================",
        f"run_id: {state.get('run_id', '')}",
        f"mode: {mode_label}",
        f"status: {state.get('status', 'unknown')}",
        f"current_stage: {state.get('current_stage', '')}",
        f"completed_stages: {completed}",
        f"updated_at_local: {state.get('updated_at_local', _local_now())}",
        f"updated_at_utc: {state.get('updated_at_utc', _utc_now())}",
        f"started_at_utc: {state.get('started_at_utc', '')}",
        f"poem_title: {state.get('poem_title') or 'pending'}",
        f"poem_path: {state.get('poem_path') or 'pending'}",
        f"audio_path: {state.get('audio_path') or 'pending'}",
        f"duration_s: {state.get('duration_s') if state.get('duration_s') is not None else 'pending'}",
        f"program_dir: {state.get('program_dir') or 'pending'}",
        f"preview_html: {state.get('preview_html') or 'pending'}",
        f"hardware_review_mode: {state.get('hardware_review_mode') or 'unreviewed_safe_bounds'}",
        f"execution_status: {state.get('execution_status') or 'pending'}",
        f"last_error: {state.get('last_error') or 'none'}",
    ]
    history = state.get("stage_history") or []
    if history:
        lines.extend(["", "[Stage History]"])
        for row in history[-12:]:
            detail = f" ({row['detail']})" if row.get("detail") else ""
            lines.append(f"- {row['at_local']}  [{row['stage']}] {row['state']}{detail}")
    return "\n".join(lines) + "\n"


def write_pipeline_status(work_dir: Path, state: dict) -> Path:
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    state["updated_at_utc"] = _utc_now()
    state["updated_at_local"] = _local_now()
    status_path = work_dir / "status.txt"
    tmp = status_path.with_suffix(".txt.tmp")
    tmp.write_text(render_pipeline_status(state), encoding="utf-8")
    tmp.replace(status_path)
    state_json = work_dir / "pipeline_state.json"
    tmp_json = state_json.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_json.replace(state_json)
    return status_path


def _ensure_audio(poem_path: Path, audio_dir: Path, *, genre: str = "gushi") -> tuple[Path, Path]:
    wav_path = audio_dir / "robot_16k.wav"
    timeline_path = audio_dir / "face_timeline.json"
    if wav_path.is_file() and timeline_path.is_file():
        return wav_path, timeline_path
    script = REPO_ROOT / "recitation" / "scripts" / "produce_sapi_program.py"
    if not script.is_file():
        raise FileNotFoundError(f"Missing audio producer script: {script}")
    subprocess.run(
        [sys.executable, str(script), "--poem", str(poem_path), "--out", str(audio_dir), "--genre", genre],
        cwd=REPO_ROOT,
        check=True,
    )
    if not wav_path.is_file() or not timeline_path.is_file():
        raise RuntimeError("Audio synthesis completed without producing robot_16k.wav and face_timeline.json")
    return wav_path, timeline_path


def _build_project_file(
    work_dir: Path,
    *,
    title: str,
    poem_path: Path,
    audio_path: Path,
    timeline_path: Path,
    sdk_root: Path,
    body_profile_path: Path,
    reviewed_for_hardware: bool = False,
) -> Path:
    project_path = work_dir / "program-project.json"
    payload = {
        "schema": "vf-program-project-1",
        "title": f"{title} · 音频、表情与上肢节目",
        "poem": str(poem_path.resolve()),
        "audio": str(audio_path.resolve()),
        "face_timeline": str(timeline_path.resolve()),
        "sdk_root": str(sdk_root.resolve()),
        "body_profile": str(body_profile_path.resolve()),
        "gaze": {"yaw": 0.0, "pitch": 0.0},
        "hardware": {
            "reviewed_for_hardware": bool(reviewed_for_hardware),
            "note": (
                "已标注硬件复核。" if reviewed_for_hardware
                else "未手工标注硬件复核；实机播放时受 ±0.05 中性安全包络约束。"
            ),
        },
    }
    write_json(project_path, payload)
    return project_path


def run_live_pipeline(
    *,
    work_dir: Path,
    poem_path: Path | None = None,
    audio_dir: Path | None = None,
    program_out: Path | None = None,
    sdk_root: Path = DEFAULT_LOCAL_SDK,
    body_profile: Path = DEFAULT_BODY_PROFILE,
    genre: str = "gushi",
    env_file: Path = DEFAULT_ENV_FILE,
    model: str | None = None,
    plan_retries: int = 2,
    overwrite: bool = False,
    mode: str = "simulate",
    host: str | None = None,
    user: str = "robot",
    port: int = 22,
    identity: Path | None = None,
    password_env: str | None = None,
    password_stdin: bool = False,
    remote_sdk: str = DEFAULT_REMOTE_SDK,
    remote_root: str = DEFAULT_REMOTE_ROOT,
    domain_id: int = 100,
    dds_profile: str | None = None,
    telemetry: Path = DEFAULT_TELEMETRY,
    allow_unreviewed_safe: bool = True,
    fast_simulate: bool = False,
    dry_run_live: bool = False,
    client_factory=None,
) -> dict:
    """Execute the full non-blocking robot performance pipeline and update status.txt."""
    if mode not in ("build-only", "simulate", "live"):
        raise ValueError("mode must be one of build-only, simulate, live")
    if mode == "live" and not host:
        raise ValueError("live 模式必须显式传入 --host（不进入交互等待）")

    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    program_out = Path(program_out).resolve() if program_out else (REPO_ROOT / "var" / "programs" / work_dir.name).resolve()
    audio_dir = Path(audio_dir).resolve() if audio_dir else (work_dir / "audio").resolve()
    resolved_poem = Path(poem_path).resolve() if poem_path else (work_dir / "creation" / "poem.json").resolve()

    state = {
        "run_id": work_dir.name,
        "mode": mode,
        "host": host,
        "status": "running",
        "current_stage": "initializing",
        "completed_stages": [],
        "started_at_utc": _utc_now(),
        "updated_at_utc": _utc_now(),
        "updated_at_local": _local_now(),
        "poem_title": None,
        "poem_path": str(resolved_poem),
        "audio_path": None,
        "duration_s": None,
        "program_dir": str(program_out),
        "preview_html": None,
        "hardware_review_mode": "unreviewed_safe_bounds" if allow_unreviewed_safe else "strict_reviewed_only",
        "execution_status": "pending",
        "last_error": None,
        "stage_history": [],
    }

    def mark(stage: str, stage_state: str, detail: str = "") -> None:
        state["current_stage"] = f"{stage}: {stage_state}" + (f" ({detail})" if detail else "")
        state["stage_history"].append({
            "at_local": _local_now(),
            "stage": stage,
            "state": stage_state,
            "detail": detail,
        })
        if stage_state == "done" and stage not in state["completed_stages"]:
            state["completed_stages"].append(stage)
        write_pipeline_status(work_dir, state)

    write_pipeline_status(work_dir, state)
    password_runner = None
    try:
        # 1. Poem verification
        mark("poem", "running")
        if not resolved_poem.is_file():
            raise FileNotFoundError(f"Poem JSON not found: {resolved_poem}")
        raw_poem = read_json(resolved_poem)
        poem_obj = raw_poem.get("poem", raw_poem)
        title = poem_obj.get("title")
        lines = poem_obj.get("lines")
        if not isinstance(title, str) or not title.strip() or not isinstance(lines, list) or not lines:
            raise ValueError("Poem JSON must contain non-empty title and lines")
        state["poem_title"] = title
        mark("poem", "done", f"{title} ({len(lines)} lines)")

        # 2. Audio & face_timeline
        mark("audio", "running")
        wav_path, timeline_path = _ensure_audio(resolved_poem, audio_dir, genre=genre)
        timeline = read_json(timeline_path)
        state["audio_path"] = str(wav_path)
        state["duration_s"] = timeline.get("duration")
        mark("audio", "done", f"duration={state['duration_s']}s")

        # 3 & 4. Plan + Build + Verify (reuse existing verified package unless overwrite=True)
        program = None
        if not overwrite and (program_out / "program_manifest.json").is_file():
            mark("plan", "skipped", "reusing verified program")
            mark("build", "running", "verifying existing program")
            program = load_program(program_out)
            mark("build", "done", f"reused {len(program['body']['events'])} body events")
        else:
            mark("plan", "running", f"max_attempts={1 + max(0, plan_retries)}")
            project_path = _build_project_file(
                work_dir,
                title=title,
                poem_path=resolved_poem,
                audio_path=wav_path,
                timeline_path=timeline_path,
                sdk_root=Path(sdk_root),
                body_profile_path=Path(body_profile),
                reviewed_for_hardware=False,
            )
            if client_factory is not None:
                client = client_factory()
            else:
                from poetry_agent.client import DeepSeekClient, load_env
                load_env(Path(env_file))
                client = DeepSeekClient(model=model)
            plan_out = program_out.with_name(program_out.name + "-plan")
            planned_project = plan_project(
                project_path,
                client,
                plan_out,
                max_attempts=1 + max(0, plan_retries),
                overwrite=True,
            )
            mark("plan", "done", str(plan_out.name))

            mark("build", "running")
            program = build_program(planned_project, program_out, overwrite=True)
            program = load_program(program_out)
            mark("build", "done", f"face_frames={len(program['face']['frames'])}, body_events={len(program['body']['events'])}")

        # 5. Preview HTML
        mark("preview", "running")
        preview_path = program_out.with_name(program_out.name + "-preview.html")
        write_preview(program, preview_path)
        state["preview_html"] = str(preview_path)
        mark("preview", "done", preview_path.name)

        # 6. Execute (build-only / simulate / live)
        execution_report = None
        if mode == "build-only":
            state["execution_status"] = "skipped (build-only)"
            mark("execute", "skipped", "build-only")
        elif mode == "simulate":
            mark("execute", "running", "simulate (dry-run)")
            from .robot_runtime import DryRunTransport, TelemetryJournal, play_program
            journal = TelemetryJournal(telemetry) if telemetry else None
            execution_report = play_program(
                program,
                DryRunTransport(),
                realtime=not fast_simulate,
                emit=journal.append if journal else (lambda _: None),
            )
            report_path = work_dir / "simulate-report.json"
            write_json(report_path, execution_report)
            state["execution_status"] = execution_report.get("status", "unknown")
            mark("execute", "done", f"simulate={state['execution_status']}")
        else:
            mark("execute", "running", f"live host={host}")
            config = RobotConnection(
                host=host,
                user=user,
                port=port,
                identity=str(identity) if identity else None,
                remote_sdk=remote_sdk,
                remote_root=remote_root,
                domain_id=domain_id,
                dds_profile=dds_profile,
            )
            if not dry_run_live and (password_env or password_stdin):
                if password_env:
                    secret = os.environ.get(password_env, "")
                    if not secret:
                        raise ValueError(f"环境变量 {password_env} 未设置或为空")
                else:
                    secret = getpass.getpass("SSH password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")
                password_runner = ParamikoRunner(config, secret)
                del secret
            deployer = RobotDeployer(
                config,
                telemetry=telemetry,
                **({"run": password_runner, "popen": password_runner.popen} if password_runner else {}),
            )
            sdk = inspect_local_sdk(Path(sdk_root))
            deployment = build_deployment(program_out)
            steps = [{"local_sdk": sdk}]
            mark("upload", "running", f"release={deployment['release']}")
            steps.append(deployer.upload(deployment, dry_run=dry_run_live))
            mark("upload", "done", deployment["release"])
            mark("check", "running")
            steps.append(deployer.check(deployment, program=True, dry_run=dry_run_live))
            mark("check", "done")
            mark("play", "running", "allow_unreviewed_safe" if allow_unreviewed_safe else "strict")
            play_res = deployer.play(
                deployment,
                dry_run=dry_run_live,
                allow_unreviewed_safe=allow_unreviewed_safe,
            )
            steps.append(play_res)
            execution_report = {"operation": "live_play", "host": host, "dry_run": dry_run_live, "steps": steps}
            write_json(work_dir / "live-execution-report.json", execution_report)
            state["execution_status"] = play_res.get("status", "unknown")
            mark("play", "done", f"status={state['execution_status']}")
            mark("execute", "done", f"live={state['execution_status']}")

        state["status"] = "completed"
        state["current_stage"] = "completed"
        write_pipeline_status(work_dir, state)
        return {
            "status": "completed",
            "status_file": str(work_dir / "status.txt"),
            "program_dir": str(program_out),
            "preview_html": state["preview_html"],
            "execution": execution_report,
            "state": state,
        }
    except KeyboardInterrupt:
        state["status"] = "interrupted"
        state["last_error"] = "KeyboardInterrupt"
        write_pipeline_status(work_dir, state)
        raise
    except Exception as exc:
        state["status"] = "failed"
        state["last_error"] = f"{type(exc).__name__}: {exc}"
        write_pipeline_status(work_dir, state)
        raise
    finally:
        if password_runner:
            password_runner.close()
