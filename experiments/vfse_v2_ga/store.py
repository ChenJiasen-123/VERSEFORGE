"""Run-directory state, artifacts, append-only event log, and real-time status sync."""
from __future__ import annotations

import json
import statistics
import tempfile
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


def _atomic_write_text(path: Path, content: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp_name = temp.name
    try:
        Path(tmp_name).write_text(content, encoding="utf-8")
        replace_with_retry(tmp_name, path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)
    return path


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
    detail = (state.get("stage_detail") or "").strip()
    status = state.get("status") or "unknown"

    if state.get("stage"):
        gen = state.get("generation", 0)
        max_gen = state.get("max_generations")
        base = f"{state['stage']}（第 {gen}/{max_gen} 代）" if max_gen else f"{state['stage']}（第 {gen} 代）"
        return f"{base}｜{detail}" if detail else base

    if detail and status == "running":
        return detail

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
        desc = f"运行失败（停止于第 {state.get('generation', 0)} 代）"
    elif status == "interrupted":
        desc = f"运行已中断（停止于第 {state.get('generation', 0)} 代，可 --resume 续跑）"
    elif status == "paused_after_gen":
        desc = f"已按 --stop-after-gen 暂停于第 {state.get('generation', 0)} 代（等待复核，可 --resume 续跑）"
    elif status == "budget_exhausted":
        desc = f"优化因预算耗尽停止（第 {state.get('generation', 0)} 代）"
    elif status == "benchmark_budget_exhausted":
        desc = f"Phase 7 留出集盲测因预算耗尽停止（已完成至第 {state.get('generation', 0)} 代）"
    elif isinstance(benchmark, dict) and benchmark.get("status") == "running" and not benchmark.get("completed"):
        desc = "Phase 7 留出集 A/B/C 盲测进行中"
    elif isinstance(confirmation, dict) and not confirmation.get("completed") and confirmation.get("shortlist"):
        done_rows = sum(1 for r in (confirmation.get("rows") or []) if r.get("completed"))
        desc = f"候选确认重评中（已完成 {done_rows}/{len(confirmation['shortlist'])}）"
    elif pending:
        gen = pending.get("generation")
        gen_label = f"{gen}/{max_gen}" if max_gen else str(gen)
        child_total = pop_size or len(state.get("population") or [])
        child_done = len(pending.get("children") or [])
        child_label = f"{child_done}/{child_total}" if child_total else str(child_done)
        desc = f"第 {gen_label} 代演化中（已完成子代 {child_label} 个）"
    elif status == "running" and not state.get("population"):
        desc = f"Phase 1 初始化与首轮评估中（已生成候选 {len(init_cands)}/{init_expected}，已评 {init_eval_done}/{init_expected}）"
    else:
        gen = state.get("generation", 0)
        gen_label = f"{gen}/{max_gen}" if max_gen else str(gen)
        desc = f"已完成至第 {gen_label} 代（状态：{status}）"

    return f"{desc}｜{detail}" if detail else desc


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


def _render_live_block(run_dir: Path, state: dict, config: dict | None = None) -> str:
    calls, tokens, hits = _read_ledger_totals(run_dir)
    stage = _describe_stage(state, _load_run_config(run_dir, config))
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
    run_dir = Path(run_dir)
    path = run_dir / "live_progress.md"
    title = f"# 实时进度：{run_dir.name}"
    content = f"{title}\n\n> 本文件只记录此运行目录的进度。\n\n{block}\n"
    return _atomic_write_text(path, content)


def _load_candidate_evaluation(run_dir: Path, candidate: dict | None) -> dict | None:
    if not isinstance(candidate, dict):
        return None
    ev = candidate.get("evaluation")
    if isinstance(ev, dict) and ev.get("evaluations") is not None:
        return ev
    cid = candidate.get("id")
    if not cid:
        return None
    eval_path = Path(run_dir) / "evaluations" / f"{cid}.json"
    if eval_path.exists():
        try:
            return json.loads(eval_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def _candidate_metric(cand: dict, evaluation: dict | None, key: str):
    if cand.get(key) is not None:
        return cand.get(key)
    if isinstance(evaluation, dict) and evaluation.get(key) is not None:
        return evaluation.get(key)
    if key == "emotional_warmth_mean" and isinstance(evaluation, dict):
        scores = [
            row["judge"]["dimensions"]["emotional_warmth"]["score"]
            for row in (evaluation.get("evaluations") or [])
            if row.get("ok")
            and isinstance(row.get("judge"), dict)
            and isinstance((row["judge"].get("dimensions") or {}).get("emotional_warmth"), dict)
            and row["judge"]["dimensions"]["emotional_warmth"].get("score") is not None
        ]
        if scores:
            return round(statistics.mean(scores), 4)
    return None


def _render_candidate_table(
    run_dir: Path, candidates: list[dict], *, include_rank: bool = True, reason_map: dict[str, str] | None = None
) -> list[str]:
    headers = (["排名"] if include_rank else []) + [
        "候选 ID", "代/来源(算子)", "生态位(QDAIF)", "父代", "合格率", "合格风格分",
        "确定性分", "LLM 评审", "推进感", "情感温度", "跨题罚分", "适应度", "字数",
    ]
    if reason_map is not None:
        headers.append("筛选去向")
    aligns = (["---:"] if include_rank else []) + [
        "---", "---", "---", "---", "---:", "---:", "---:", "---:", "---:", "---:", "---:", "---:", "---:",
    ]
    if reason_map is not None:
        aligns.append("---")
    rows = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(aligns) + "|",
    ]
    for idx, c in enumerate(candidates, 1):
        ev = _load_candidate_evaluation(run_dir, c)
        gen_tag = f"g{c.get('generation')}" if c.get("generation") is not None else "—"
        origin = c.get("origin") or "—"
        strategy = ((c.get("mutation") or {}).get("strategy") or "").strip()
        if strategy and origin not in ("initializer", "seed"):
            origin_label = f"{gen_tag}/{origin}({strategy.split(':')[0]})"
        else:
            origin_label = f"{gen_tag}/{origin}"
        if not c.get("valid", True):
            origin_label = f"{origin_label}[无效]"
        niche = _candidate_metric(c, ev, "behavioral_niche")
        niche_key = (niche or {}).get("niche_key") if isinstance(niche, dict) else None
        ct = _candidate_metric(c, ev, "cross_topic_diagnostics")
        ct_pen = _candidate_metric(c, ev, "cross_topic_penalty")
        ct_flags = (ct or {}).get("flags") if isinstance(ct, dict) else None
        ct_text = f"{_fmt(ct_pen)}" + (f"({','.join(str(x).split('(')[0] for x in ct_flags)})" if ct_flags else "")
        cells = ([str(idx)] if include_rank else []) + [
            f"`{c.get('id')}`",
            f"`{origin_label}`",
            f"`{niche_key or '—'}`",
            f"`{c.get('parent_id') or '—'}`",
            _fmt(_candidate_metric(c, ev, "eligible_rate")),
            _fmt(_candidate_metric(c, ev, "eligible_style")),
            _fmt(_candidate_metric(c, ev, "deterministic_style_score")),
            _fmt(_candidate_metric(c, ev, "judge_style_score")),
            _fmt(_candidate_metric(c, ev, "progression_mean")),
            _fmt(_candidate_metric(c, ev, "emotional_warmth_mean")),
            ct_text,
            _fmt(_candidate_metric(c, ev, "fitness")),
            str(len(c.get("prompt") or "")),
        ]
        if reason_map is not None:
            cells.append(f"`{reason_map.get(c.get('id'), '—')}`")
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def _render_candidate_poems(run_dir: Path, title_prefix: str, cand: dict) -> list[str]:
    ev = _load_candidate_evaluation(run_dir, cand)
    lines = [
        f"### {title_prefix}：`{cand.get('id')}`"
        f"（合格率 {_fmt(_candidate_metric(cand, ev, 'eligible_rate'))}，"
        f"合格风格分 {_fmt(_candidate_metric(cand, ev, 'eligible_style'))}，"
        f"适应度 {_fmt(_candidate_metric(cand, ev, 'fitness'))}）",
        "",
    ]
    eval_rows = (ev or {}).get("evaluations") or []
    if not eval_rows:
        lines.extend(["暂无逐首生成与评估明细。", ""])
        return lines

    for idx, row in enumerate(eval_rows, 1):
        topic = row.get("topic") or row.get("topic_id") or "—"
        rep = row.get("repetition", 0)
        gen = row.get("generation") or {}
        poem_title = gen.get("title") or topic
        lines.append(f"#### {idx}) 《{poem_title}》（题目：{topic}，rep {rep}）")
        if not row.get("ok") or not gen.get("ok"):
            lines.extend([f"- 状态：失败（{row.get('error') or '生成或评审失败'}）", ""])
            continue
        comp = row.get("components") or {}
        det_obj = row.get("deterministic") or {}
        dims = (row.get("judge") or {}).get("dimensions") or {}
        det = comp.get("deterministic_style_score")
        if det is None:
            det = det_obj.get("score")
        judge = comp.get("judge_style_score")
        prog = (dims.get("progression") or {}).get("score")
        warmth = (dims.get("emotional_warmth") or {}).get("score")
        macro = (dims.get("original_macro_insight") or {}).get("score")
        aud = (dims.get("audacious_vividness") or {}).get("score")
        clarity = (dims.get("anti_cliche_clarity") or {}).get("score")
        lit_raw = comp.get("literary_quality_raw")
        if lit_raw is None:
            lit_raw = (dims.get("literary_quality") or {}).get("score")
        lit_score = comp.get("literary_quality_score")
        lit_text = f"{_fmt(lit_raw)}/5" + (f" ({_fmt(lit_score)})" if lit_score is not None else "")
        flags = det_obj.get("anti_slop_flags") or []
        flags_text = "、".join(str(f) for f in flags) if flags else "无"
        elig_text = "合格" if comp.get("eligible") else "未达标"
        if macro is not None:
            mid_diag = (
                f"insight=`{_fmt(macro)}` ｜ vivid=`{_fmt(aud)}` ｜ anti_cliche=`{_fmt(clarity)}` ｜ "
                f"literary_quality=`{lit_text}`"
            )
        else:
            mid_diag = (
                f"progression=`{_fmt(prog)}` ｜ emotional_warmth=`{_fmt(warmth)}` ｜ literary_quality=`{lit_text}`"
            )
        lines.append(
            f"- 诊断（{elig_text}）：det=`{_fmt(det)}` ｜ judge=`{_fmt(judge)}` ｜ "
            f"{mid_diag} ｜ anti_slop_flags=`{flags_text}`"
        )
        poem_text = (gen.get("text") or "\n".join(gen.get("lines") or [])).strip()
        lines.extend(["```text", poem_text, "```", ""])
    return lines


def _render_live_review_markdown(run_dir: Path, state: dict, config: dict | None = None) -> str:
    run_dir = Path(run_dir)
    cfg = _load_run_config(run_dir, config)
    calls, tokens, hits = _read_ledger_totals(run_dir)
    now_utc = state.get("updated_at") or utc_now()
    stage = _describe_stage(state, cfg)

    mode = state.get("mode") or ("mock" if state.get("is_mock") else "live")
    status = state.get("status") or ("completed" if state.get("stage") == "completed" else "running")
    pop_cfg = cfg.get("population") or {}
    budget_cfg = cfg.get("budget") or state.get("budget") or {}
    ev_cfg = cfg.get("evaluation") or {}

    max_gen = state.get("max_generations") or pop_cfg.get("generations")
    max_calls = budget_cfg.get("max_api_calls")
    max_tokens = budget_cfg.get("max_total_tokens")
    calls_text = f"{calls} / {max_calls}" if max_calls else str(calls)
    tokens_text = f"{tokens:,} / {int(max_tokens):,}" if max_tokens else f"{tokens:,}"

    rubric_ver = ev_cfg.get("rubric_version") or "—"
    feature_schema = ev_cfg.get("feature_schema") or "—"
    weights = ev_cfg.get("style_dimension_weights") or {}
    weights_text = (
        ", ".join(f"{k}={_fmt(v)}" for k, v in weights.items())
        if isinstance(weights, dict) and weights else "—"
    )

    lines = [
        "# VFSE-V2 演化实时进度与人工检验文档",
        "",
    ]
    if state.get("is_mock") or mode == "mock":
        lines.extend([
            "> **MOCK 验证运行提示：** 以下生成诗与评分为规则模拟输出，仅用于验证流程与渲染，不作为真实模型结论。",
            "",
        ])

    lines.extend([
        "## 1. 运行元数据与当前指标配置",
        "",
        f"- **运行 ID (`run_id`)**：`{state.get('run_id') or run_dir.name}`",
        f"- **模式 (`mode`) / 状态 (`status`)**：`{mode}` / `{status}`",
        f"- **更新时间（本地）**：`{_format_local_time(now_utc)}`",
        f"- **更新时间（UTC）**：`{now_utc}`",
        f"- **当前阶段 (`stage`)**：{stage}",
        f"- **演化代数**：`{state.get('generation', 0)} / {max_gen if max_gen is not None else '—'}`",
        f"- **当前轮换活跃题目 (`active_topic_ids`)**：`{', '.join(state.get('active_topic_ids') or []) or '全部优化题'}`",
        f"- **模型配置**：生成 `{state.get('generation_model') or 'deepseek-flash'}` / 评审 `{state.get('judge_model') or 'deepseek-chat'}`（前置扩写：`{(cfg.get('generation') or {}).get('expansion_mode', 'none')}`）",
        f"- **API 调用**：`{calls_text}`（缓存命中 `{hits}` 次）",
        f"- **Token 消耗**：`{tokens_text}`",
        f"- **当前评审 Rubric / 特征 Schema**：`{rubric_ver}` / `{feature_schema}`",
        f"- **当前风格维度权重 (`style_dimension_weights`)**：`{weights_text}`",
        "",
    ])

    init_cands = (state.get("initialization") or {}).get("candidates", [])
    init_evaluated = [c for c in init_cands if c.get("evaluation") is not None]
    history = list(state.get("fitness_history") or [])
    if init_evaluated and not any(h.get("generation") == 0 for h in history):
        from .optimizer import Optimizer
        init_top = max(init_evaluated, key=Optimizer.rank_key)
        init_fits = [c["fitness"] for c in init_evaluated if c.get("fitness") is not None]
        history.insert(0, {
            "generation": 0,
            "leader_id": init_top.get("id"),
            "eligible_rate": init_top.get("eligible_rate"),
            "eligible_style": init_top.get("eligible_style"),
            "best": init_top.get("fitness"),
            "mean": round(statistics.mean(init_fits), 4) if init_fits else None,
            "stale_generations": 0,
        })

    lines.extend(["## 2. 逐代演化轨迹（Gen 0 / 1 / 2 ...）", ""])
    if history:
        lines.extend([
            "| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |",
            "|---:|---|---:|---:|---:|---:|---:|",
        ])
        for h in history:
            lines.append(
                f"| {h.get('generation')} | `{h.get('leader_id') or '—'}` | {_fmt(h.get('eligible_rate'))} | "
                f"{_fmt(h.get('eligible_style'))} | {_fmt(h.get('best'))} | {_fmt(h.get('mean'))} | "
                f"{h.get('stale_generations') if h.get('stale_generations') is not None else '—'} |"
            )
    else:
        lines.append("尚无已完成的代际轨迹记录。")
    lines.append("")

    pop = state.get("population") or init_evaluated
    ranked: list[dict] = []
    if pop:
        from .optimizer import Optimizer
        ranked = sorted(pop, key=Optimizer.rank_key, reverse=True)

    gen_summaries = state.get("generations") or []
    latest_reason_map: dict[str, str] | None = None
    if gen_summaries:
        latest_rows = (gen_summaries[-1] or {}).get("ranking") or []
        latest_reason_map = {
            row["candidate_id"]: row.get("reason", "—")
            for row in latest_rows
            if row.get("candidate_id") and row.get("selected")
        }

    lines.extend(["## 3. 实时种群与进行中子代排行榜", ""])
    if ranked:
        lines.extend(["### 当前父代 / 活跃种群", ""])
        lines.extend(_render_candidate_table(run_dir, ranked, include_rank=True, reason_map=latest_reason_map))
        lines.append("")
    else:
        lines.extend(["当前尚无已完成评估的种群候选。", ""])

    pending = state.get("pending_generation") or {}
    pending_children = pending.get("children") or []
    if pending_children:
        from .optimizer import Optimizer
        ranked_children = sorted(pending_children, key=Optimizer.rank_key, reverse=True)
        lines.extend([
            f"### 第 {pending.get('generation')} 代进行中子代（已完成 {len(pending_children)} 个）",
            "",
            *_render_candidate_table(run_dir, ranked_children, include_rank=True),
            "",
        ])

    top = ranked[0] if ranked else None
    lines.extend(["## 4. 当前领先 Style Prompt", ""])
    if top and top.get("prompt"):
        lines.extend([
            f"- 领先候选：`{top.get('id')}`（来源 `{top.get('origin')}`，第 `{top.get('generation')}` 代，{len(top['prompt'])} 字）",
            "",
            "```text",
            top["prompt"].strip(),
            "```",
            "",
        ])
    else:
        lines.extend(["尚无领先 Style Prompt。", ""])

    lines.extend(["## 5. 实时生成样诗与逐首诊断", ""])
    shown_samples = False
    if top is not None:
        lines.extend(_render_candidate_poems(run_dir, "当前领先候选", top))
        shown_samples = True

    if pending_children:
        new_evaluated = []
        for child in reversed(pending_children):
            if top is not None and child.get("id") == top.get("id"):
                continue
            if _load_candidate_evaluation(run_dir, child) is not None:
                new_evaluated.append(child)
            if len(new_evaluated) >= 2:
                break
        for child in new_evaluated:
            lines.extend(_render_candidate_poems(run_dir, "本代最新完成子代", child))
            shown_samples = True

    if not shown_samples:
        lines.extend(["尚无已完成评估的生成样诗。", ""])

    return "\n".join(lines).rstrip() + "\n"


def _render_status_text(run_dir: Path, state: dict, *, config: dict | None = None) -> str:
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

    gen_text = f"{state.get('generation', 0)} / {max_gen}" if max_gen is not None else str(state.get("generation", 0))
    if patience:
        gen_text += f" (stale: {stale if stale is not None else 0} / {patience})"
    calls_text = f"{calls} / {max_calls}" if max_calls else str(calls)
    calls_text += f" (cache_hits: {hits})"
    tokens_text = f"{tokens:,} / {int(max_tokens):,}" if max_tokens else f"{tokens:,}"

    gen_model = state.get("generation_model") or "deepseek-flash"
    judge_model = state.get("judge_model") or "deepseek-chat"
    models_text = f"gen={gen_model} | judge={judge_model}"

    ranked_rows: list[dict] = []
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
        "VFSE-V2 RPE-GA LIVE STATUS",
        "==========================",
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
    return _atomic_write_text(Path(run_dir) / "status.txt", content)


def refresh_run_status(run_dir: Path) -> Path:
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"run_id": run_dir.name}
    return _write_run_status(run_dir, _render_status_text(run_dir, state))


class ExperimentStore:
    def __init__(self, run_dir, *, config, selection, topics, mode, resume=False, live_review_path=None):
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
        self.live_review_path = Path(live_review_path) if live_review_path else None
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
                "method": "VFSE-V2 RPE-GA adapted to short modern Chinese poetry",
            }
            atomic_write(self.run_path, meta)
        self.meta = json.loads(self.run_path.read_text(encoding="utf-8"))

    # -- state ---------------------------------------------------------
    def new_state(self) -> dict:
        return {
            "schema_version": "vfse-v2-rpe-ga-v1",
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

    def update_meta_config(self, config: dict) -> None:
        self.config = config
        self.meta["config"] = public_config(config)
        self.meta["config_sha256"] = config_digest(config)
        self.meta["updated_at"] = utc_now()
        atomic_write(self.run_path, self.meta)

    def _sync_live_status(self, state: dict) -> None:
        try:
            _write_run_status(self.path, _render_status_text(self.path, state, config=self.config))
            if not self.is_mock:
                _write_run_progress(self.path, _render_live_block(self.path, state, config=self.config))
            if self.live_review_path is not None:
                _atomic_write_text(
                    self.live_review_path,
                    _render_live_review_markdown(self.path, state, config=self.config),
                )
        except OSError:
            pass

    def save_state(self, state: dict) -> None:
        state["updated_at"] = utc_now()
        atomic_write(self.state_path, state)
        self._sync_live_status(state)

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
        return _atomic_write_text(self.path / name, value)

    def append_event(self, event: dict) -> None:
        event = {"at": utc_now(), **event}
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
