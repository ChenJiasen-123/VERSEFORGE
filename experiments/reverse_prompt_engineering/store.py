"""Run-directory state, artifacts, append-only event log, and real-time EAReport sync."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from poetry_agent.style.corpus import replace_with_retry, write as atomic_write
from .config import config_digest, public_config


LIVE_START = "<!-- LIVE_STATUS_START -->"
LIVE_END = "<!-- LIVE_STATUS_END -->"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_run_id(config: dict, mode: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{config['experiment']['name']}-{mode}-{uuid4().hex[:6]}"


def _fmt(v, digits=2):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def _read_ledger_totals(run_dir: Path) -> tuple[int, int, int]:
    ledger = Path(run_dir) / "ledger.jsonl"
    calls = tokens = hits = 0
    if ledger.exists():
        for line in ledger.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("cache_hit"):
                hits += 1
            else:
                calls += 1
                tokens += int(row.get("total_tokens") or 0)
    return calls, tokens, hits


def _format_local_time(iso_utc: str | None = None) -> str:
    if iso_utc:
        try:
            dt = datetime.fromisoformat(iso_utc)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        except ValueError:
            pass
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def _describe_stage(state: dict, config: dict | None = None) -> str:
    if state.get("stage"):
        gen = state.get("generation", 0)
        max_gen = state.get("max_generations")
        if max_gen:
            return f"{state['stage']}（第 {gen}/{max_gen} 代）"
        return f"{state['stage']}（第 {gen} 代）"

    status = state.get("status") or "unknown"
    max_gen = (config or {}).get("population", {}).get("generations")
    pop_size = (config or {}).get("population", {}).get("size")
    pending = state.get("pending_generation")
    init_info = state.get("initialization") or {}
    init_cands = init_info.get("candidates") or []
    init_expected = init_info.get("expected") or pop_size or len(init_cands)
    init_eval_done = sum(1 for c in init_cands if c.get("evaluation") is not None)
    confirmation = state.get("confirmation")
    benchmark = state.get("benchmark")

    if status == "failed":
        return f"运行失败（停止于第 {state.get('generation', 0)} 代）"
    if status == "interrupted":
        return f"运行已中断（停止于第 {state.get('generation', 0)} 代，可 --resume 续跑）"
    if status == "budget_exhausted":
        return f"优化因预算耗尽停止（第 {state.get('generation', 0)} 代）"
    if status == "benchmark_budget_exhausted":
        return f"Phase 7 留出集盲测因预算耗尽停止（已完成至第 {state.get('generation', 0)} 代）"
    if isinstance(benchmark, dict) and benchmark.get("status") == "running" and not benchmark.get("completed"):
        return "Phase 7 留出集 A/B/C 盲测进行中"
    if isinstance(confirmation, dict) and not confirmation.get("completed") and confirmation.get("shortlist"):
        done_rows = sum(1 for r in (confirmation.get("rows") or []) if r.get("completed"))
        return f"候选确认重评中（已完成 {done_rows}/{len(confirmation['shortlist'])}）"
    if pending:
        gen = pending.get("generation")
        gen_label = f"{gen}/{max_gen}" if max_gen else str(gen)
        child_total = pop_size or len(state.get("population") or [])
        child_done = len(pending.get("children") or [])
        child_label = f"{child_done}/{child_total}" if child_total else str(child_done)
        return f"第 {gen_label} 代演化中（已完成子代 {child_label} 个）"
    if status == "running" and not state.get("population"):
        return f"Phase 1 初始化与首轮评估中（已生成候选 {len(init_cands)}/{init_expected}，已评 {init_eval_done}/{init_expected}）"
    gen = state.get("generation", 0)
    gen_label = f"{gen}/{max_gen}" if max_gen else str(gen)
    return f"已完成至第 {gen_label} 代（状态：{status}）"


def _load_run_config(run_dir: Path, config: dict | None = None) -> dict:
    if config:
        return config
    run_meta = Path(run_dir) / "run.json"
    if run_meta.exists():
        try:
            return json.loads(run_meta.read_text(encoding="utf-8")).get("config") or {}
        except (OSError, ValueError):
            return {}
    return {}


def _render_live_block(run_dir: Path, state: dict) -> str:
    calls, tokens, hits = _read_ledger_totals(run_dir)
    stage = _describe_stage(state, _load_run_config(run_dir))
    init_cands = (state.get("initialization") or {}).get("candidates", [])

    lines = [
        LIVE_START,
        f"- **更新时间（UTC）**：`{utc_now()}`",
        f"- **当前活跃运行**：`{state.get('run_id')}`（生成模型 `{state.get('generation_model') or 'deepseek-flash'}` / 评审模型 `{state.get('judge_model') or 'deepseek-chat'}`）",
        f"- **实时阶段**：{stage}",
        f"- **本轮实时累计调用**：`{calls}` 次真实调用 / `{tokens:,}` tokens（缓存命中 `{hits}` 次）",
        "",
    ]
    history = state.get("fitness_history") or []
    if history:
        lines.extend([
            "#### 实时逐代演化轨迹",
            "",
            "| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |",
            "|---:|---|---:|---:|---:|---:|---:|",
        ])
        for h in history:
            lines.append(
                f"| {h.get('generation')} | `{h.get('leader_id', '—')}` | {_fmt(h.get('eligible_rate'))} | "
                f"{_fmt(h.get('eligible_style'))} | {_fmt(h.get('best'))} | {_fmt(h.get('mean'))} | {h.get('stale_generations')} |"
            )
        lines.append("")

    pop = state.get("population") or [c for c in init_cands if c.get("evaluation") is not None]
    if pop:
        from .optimizer import Optimizer
        ranked = sorted(pop, key=Optimizer.rank_key, reverse=True)
        lines.extend([
            "#### 当前实时种群排行榜",
            "",
            "| 排名 | 候选 ID | 来源 | 合格率 | 合格风格分 | 适应度 | 评估篇数 | 字数 |",
            "|---:|---|---|---:|---:|---:|---:|---:|",
        ])
        for idx, c in enumerate(ranked[:6], 1):
            lines.append(
                f"| {idx} | `{c.get('id')}` | `{c.get('origin')}` | {_fmt(c.get('eligible_rate'))} | "
                f"{_fmt(c.get('eligible_style'))} | {_fmt(c.get('fitness'))} | "
                f"{c.get('evaluation_count') or 0} | {len(c.get('prompt') or '')} |"
            )
        lines.append("")
        top = ranked[0]
        if top.get("prompt"):
            lines.extend([
                f"#### 当前领先 Style Prompt（`{top.get('id')}`，{len(top['prompt'])} 字）",
                "",
                "```text",
                top["prompt"].strip(),
                "```",
                "",
            ])

    bench = state.get("benchmark")
    if isinstance(bench, dict) and bench.get("completed") and bench.get("qualified_comparison"):
        qc = bench["qualified_comparison"]
        ranks_str = " > ".join(" = ".join(tier) for tier in qc.get("ranks", []))
        pairs = qc.get("paired_C_minus_baseline", {})
        lines.extend([
            "#### 独立留出集 A/B/C 盲测结果摘要",
            "",
            f"- **合格率与合格风格分总序**：**{ranks_str}**",
            f"- **同题配对 C vs A**：`{pairs.get('A', {}).get('wins')}/{pairs.get('A', {}).get('ties')}/{pairs.get('A', {}).get('losses')}`（均差 `{_fmt(pairs.get('A', {}).get('mean_style_delta'))}`）",
            f"- **同题配对 C vs B**：`{pairs.get('B', {}).get('wins')}/{pairs.get('B', {}).get('ties')}/{pairs.get('B', {}).get('losses')}`（均差 `{_fmt(pairs.get('B', {}).get('mean_style_delta'))}`）",
            "",
        ])
    lines.append(LIVE_END)
    return "\n".join(lines)


def _write_run_progress(run_dir: Path, block: str) -> Path:
    """Persist one run's live report beside its state, without editing shared report content."""
    run_dir = Path(run_dir)
    path = run_dir / "live_progress.md"
    title = f"# 实时进度：{run_dir.name}"
    content = f"{title}\n\n> 本文件只记录此运行目录的进度。\n\n{block}\n"
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(content, encoding="utf-8")
    replace_with_retry(tmp, path)
    return path


def _render_status_text(run_dir: Path, state: dict, *, config: dict | None = None) -> str:
    """Render a compact, plain-text real-time status document for one run."""
    run_dir = Path(run_dir)
    cfg = _load_run_config(run_dir, config)
    calls, tokens, hits = _read_ledger_totals(run_dir)
    now_utc = state.get("updated_at") or utc_now()
    stage = _describe_stage(state, cfg)

    mode = state.get("mode") or ("mock" if state.get("is_mock") else "live")
    status = state.get("status")
    if not status:
        status = "completed" if state.get("stage") == "completed" else "running"

    pop_cfg = cfg.get("population") or {}
    budget_cfg = cfg.get("budget") or state.get("budget") or {}
    max_gen = state.get("max_generations") or pop_cfg.get("generations")
    patience = pop_cfg.get("patience")
    max_calls = budget_cfg.get("max_api_calls")
    max_tokens = budget_cfg.get("max_total_tokens")

    history = state.get("fitness_history") or state.get("history") or []
    stale = history[-1].get("stale_generations") if history else None

    gen_text = f"{state.get('generation', 0)} / {max_gen}" if max_gen else str(state.get("generation", 0))
    if patience:
        gen_text += f" (stale: {stale if stale is not None else 0} / {patience})"
    calls_text = f"{calls} / {max_calls}" if max_calls else str(calls)
    calls_text += f" (cache_hits: {hits})"
    tokens_text = f"{tokens:,} / {int(max_tokens):,}" if max_tokens else f"{tokens:,}"

    if state.get("population_summary") is not None:
        models_text = "Step-2 expansion GA (gen=deepseek-flash | judge=deepseek-chat)"
    else:
        gen_model = state.get("generation_model") or "deepseek-flash"
        judge_model = state.get("judge_model") or "deepseek-chat"
        models_text = f"gen={gen_model} | judge={judge_model}"

    ranked_rows: list[dict] = []
    if state.get("population_summary"):
        for c in state["population_summary"]:
            ranked_rows.append({
                "id": c.get("id"),
                "origin": c.get("origin"),
                "eligible_rate": c.get("eligible_rate"),
                "eligible_style": c.get("eligible_style"),
                "fitness": c.get("fitness"),
                "evals": c.get("evals") or 0,
                "chars": c.get("chars") or len(c.get("prompt") or ""),
            })
    else:
        init_cands = (state.get("initialization") or {}).get("candidates", [])
        pop = state.get("population") or [c for c in init_cands if c.get("evaluation") is not None]
        if pop:
            from .optimizer import Optimizer
            for c in sorted(pop, key=Optimizer.rank_key, reverse=True):
                ranked_rows.append({
                    "id": c.get("id"),
                    "origin": c.get("origin"),
                    "eligible_rate": c.get("eligible_rate"),
                    "eligible_style": c.get("eligible_style"),
                    "fitness": c.get("fitness"),
                    "evals": c.get("evaluation_count") or 0,
                    "chars": len(c.get("prompt") or ""),
                })

    lines = [
        "RPE-GA LIVE STATUS",
        "==================",
        f"run_id: {state.get('run_id') or run_dir.name}",
        f"mode: {mode}",
        f"status: {status}",
        f"stage: {stage}",
        f"updated_at_local: {_format_local_time(now_utc)}",
        f"updated_at_utc: {now_utc}",
    ]
    if state.get("created_at"):
        lines.append(f"created_at_utc: {state['created_at']}")
    lines.extend([
        f"models: {models_text}",
        f"generation: {gen_text}",
        f"api_calls: {calls_text}",
        f"tokens: {tokens_text}",
    ])

    if ranked_rows:
        top = ranked_rows[0]
        lines.append(
            f"best_candidate: {top['id']} | origin={top['origin']} | "
            f"eligible_rate={_fmt(top['eligible_rate'])} | eligible_style={_fmt(top['eligible_style'])} | "
            f"fitness={_fmt(top['fitness'])} | evals={top['evals']} | chars={top['chars']}"
        )
    else:
        lines.append("best_candidate: none")

    if ranked_rows:
        lines.extend(["", "[Leaderboard Top 5]"])
        for idx, c in enumerate(ranked_rows[:5], 1):
            lines.append(
                f"#{idx}  {c['id']}  origin={c['origin']}  elig={_fmt(c['eligible_rate'])}  "
                f"style={_fmt(c['eligible_style'])}  fit={_fmt(c['fitness'])}  "
                f"evals={c['evals']}  chars={c['chars']}"
            )

    if history:
        lines.extend(["", "[Recent Generations]"])
        for h in history[-10:]:
            leader = h.get("leader_id") or h.get("leader") or "—"
            best_fit = h.get("best") if "best" in h else h.get("fitness")
            stale_str = f"  stale={h.get('stale_generations')}" if "stale_generations" in h else ""
            lines.append(
                f"gen {h.get('generation')}: leader={leader}  elig={_fmt(h.get('eligible_rate'))}  "
                f"style={_fmt(h.get('eligible_style'))}  fit={_fmt(best_fit)}{stale_str}"
            )

    bench = state.get("benchmark")
    if isinstance(bench, dict):
        if bench.get("completed") and bench.get("qualified_comparison"):
            qc = bench["qualified_comparison"]
            ranks_str = " > ".join(" = ".join(tier) for tier in qc.get("ranks", []))
            pairs = qc.get("paired_C_minus_baseline", {})
            lines.extend([
                "",
                "[Benchmark A/B/C]",
                f"ranks: {ranks_str}",
                f"C_vs_A: {pairs.get('A', {}).get('wins')}/{pairs.get('A', {}).get('ties')}/{pairs.get('A', {}).get('losses')} (mean_delta={_fmt(pairs.get('A', {}).get('mean_style_delta'))})",
                f"C_vs_B: {pairs.get('B', {}).get('wins')}/{pairs.get('B', {}).get('ties')}/{pairs.get('B', {}).get('losses')} (mean_delta={_fmt(pairs.get('B', {}).get('mean_style_delta'))})",
            ])
        elif bench.get("status") == "running":
            lines.extend(["", "[Benchmark A/B/C]", "status: running"])
        elif bench.get("reason"):
            lines.extend(["", "[Benchmark A/B/C]", f"status: skipped ({bench['reason']})"])

    error_lines = []
    if state.get("last_error"):
        error_lines.append(str(state["last_error"]))
    if isinstance(state.get("budget_exhausted"), dict) and state["budget_exhausted"].get("message"):
        error_lines.append(str(state["budget_exhausted"]["message"]))
    if isinstance(bench, dict) and bench.get("error"):
        error_lines.append(f"benchmark: {bench['error']}")
    if error_lines:
        lines.extend(["", "[Last Error]", *error_lines])

    return "\n".join(lines) + "\n"


def _write_run_status(run_dir: Path, content: str) -> Path:
    """Atomically persist one run's plain-text real-time status file beside state.json."""
    run_dir = Path(run_dir)
    path = run_dir / "status.txt"
    tmp = path.with_suffix(".txt.tmp")
    tmp.write_text(content, encoding="utf-8")
    replace_with_retry(tmp, path)
    return path


def refresh_run_status(run_dir: Path) -> Path:
    """Re-render status.txt for an existing run directory from disk state.json + ledger.jsonl."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"run_id": run_dir.name}
    return _write_run_status(run_dir, _render_status_text(run_dir, state))


class ExperimentStore:
    def __init__(self, run_dir, *, config, selection, topics, mode, resume=False):
        self.path = Path(run_dir)
        self.path.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.mode = mode
        self.is_mock = mode == "mock"
        self.state_path = self.path / "state.json"
        self.run_path = self.path / "run.json"
        self.events_path = self.path / "events.jsonl"
        self.selection = selection
        self.topics = topics
        self.resumed = bool(resume and self.state_path.exists())
        if self.run_path.exists() and not self.resumed:
            raise FileExistsError(f"运行目录已存在：{self.path}；请使用 --resume 或换一个 --run-id")
        if not self.resumed:
            meta = {
                "run_id": self.path.name,
                "mode": mode,
                "is_mock": self.is_mock,
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "status": "initialized",
                "config": public_config(config),
                "config_sha256": config_digest(config),
                "corpus": selection,
                "topics": topics,
                "warning": (
                    "MOCK RUN：所有作品、评分、差异分析和适应度均为规则生成的模拟数据，"
                    "不得作为真实模型行为或研究结论引用。"
                    if self.is_mock else
                    "LIVE RUN：实际 API 调用。"
                ),
                "method": "RPE-GA v3 adapted to Chinese poetry; see EAReport.md",
            }
            atomic_write(self.run_path, meta)
        self.meta = json.loads(self.run_path.read_text(encoding="utf-8"))

    # -- state ---------------------------------------------------------
    def new_state(self) -> dict:
        return {
            "schema_version": "rpe-ga-zh-v2",
            "run_id": self.path.name,
            "mode": self.mode,
            "is_mock": self.is_mock,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "status": "initialized",
            "config_hash": config_digest(self.config),
            "generation": 0,
            "initialization": {"expected": self.config["population"]["size"], "candidates": []},
            "population": [],
            "pending_generation": None,
            "generations": [],
            "best_candidate_id": None,
            "confirmation": None,
            "benchmark": None,
            "llm_summary": None,
            "limitations": [],
        }

    def load_state(self) -> dict:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def has_state(self) -> bool:
        return self.state_path.exists()

    def _sync_ea_report(self, state: dict) -> None:
        try:
            _write_run_status(self.path, _render_status_text(self.path, state, config=self.config))
            if not self.is_mock:
                _write_run_progress(self.path, _render_live_block(self.path, state))
        except OSError:
            pass

    def save_state(self, state: dict) -> None:
        state["updated_at"] = utc_now()
        atomic_write(self.state_path, state)
        self._sync_ea_report(state)

    def update_status(self, state: dict, status: str, **extra) -> None:
        state["status"] = status
        state.update(extra)
        self.save_state(state)
        self.meta["status"] = status
        self.meta["updated_at"] = utc_now()
        atomic_write(self.run_path, self.meta)

    # -- artifacts -----------------------------------------------------
    def write_json(self, name: str, value) -> Path:
        path = self.path / name
        atomic_write(path, value)
        return path

    def write_text(self, name: str, value: str) -> Path:
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        return path

    def append_event(self, event: dict) -> None:
        event = {"at": utc_now(), **event}
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
