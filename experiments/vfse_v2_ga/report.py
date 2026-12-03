"""Markdown reports for VFSE-V2 RPE-GA. Reports label mock runs explicitly."""
from __future__ import annotations

import difflib
import json
import statistics
from datetime import datetime, timezone

from .validation import judge_dimensions_for_config


DIMENSION_LABELS = {
    "epigrammatic_core": "警句诗核与凝聚力",
    "everyday_leap": "日常起跳与尺度跃迁",
    "whimsical_twist": "奇趣想象与轻盈反转",
    "progression": "纵向推进与脑洞升级",
    "compression_lineation": "短制压缩与分行节奏",
    "metapoetic_imagery": "元诗意识与物我互喻",
    "lexical_lightness": "轻盈清澈词域",
    "syntax_equation": "诗性等式与简省句法",
    "closure_resonance": "点睛收束与余韵",
    "emotional_warmth": "情感弧线与明朗落点",
    "original_macro_insight": "1秒可读大格局洞见",
    "audacious_vividness": "胆气鲜活画面",
    "anti_cliche_clarity": "反鸡汤反谜语透彻度",
    "literary_quality": "文学质量",
    "topic_adherence": "题意符合程度",
    "originality": "原创性",
}


def _fmt(value, digits=2):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _candidate_metric(candidate, key):
    if not candidate:
        return None
    val = candidate.get(key)
    if val is not None:
        return val
    return (candidate.get("evaluation") or {}).get(key)


def _table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell).replace("\n", " ") for cell in row) + " |")
    return "\n".join(lines)


def _qualified_summary(benchmark):
    comparison = benchmark.get("qualified_comparison")
    if comparison is None:
        return []
    rows = []
    for key, group in benchmark["groups"].items():
        agg = group["aggregate"]
        n = agg["evaluation_count"]
        rows.append([key, f"{agg['eligible_count']}/{n}" if n else "缺测",
                     _fmt(agg["eligible_rate"]) if n else "—", _fmt(agg["eligible_style"])])
    ranks = " > ".join(" = ".join(tier) for tier in comparison["ranks"])
    lines = [_table(["组", "合格数/评估数", "合格率", "合格作品平均风格分"], rows), "",
             f"按合格率、合格作品风格分排序：{ranks or '无可评组'}", ""]
    pairs = comparison["paired_C_minus_baseline"]
    lines.append(_table(["同题双方均合格", "题数", "配对样本", "C 胜/平/负（按题）", "C 风格分平均差", "逐题剔除后差值范围"],
                        [[f"C vs {key}", p["matched_topics"], p["matched_samples"],
                          f"{p['wins']}/{p['ties']}/{p['losses']}", _fmt(p["mean_style_delta"]), p.get("leave_one_topic_out_range") or "—"]
                         for key, p in pairs.items()]))
    return lines + [""]


def _initial_best(state):
    candidates = state.get("initialization", {}).get("candidates", [])
    evaluated = [c for c in candidates if c.get("fitness") is not None]
    from .optimizer import Optimizer
    return max(evaluated, key=Optimizer.rank_key) if evaluated else (candidates[0] if candidates else None)


def _best_candidate(state):
    best_id = state.get("best_candidate_id")
    for candidate in state.get("population", []):
        if candidate.get("id") == best_id:
            return candidate
    pop = state.get("population") or []
    evaluated = [c for c in pop if c.get("fitness") is not None]
    if evaluated:
        from .optimizer import Optimizer
        return max(evaluated, key=Optimizer.rank_key)
    return None


def _dimension_means(candidate, config=None):
    if not candidate or not candidate.get("evaluation"):
        return {}
    rows = [e for e in candidate["evaluation"].get("evaluations", []) if e.get("ok")]
    active_dims = list(judge_dimensions_for_config(config))
    if rows:
        present = list((rows[0].get("judge") or {}).get("dimensions", {}).keys())
        if present and not all(k in present for k in active_dims):
            active_dims = present
    result = {}
    for key in active_dims:
        values = [e["judge"]["dimensions"][key]["score"] for e in rows if key in (e.get("judge") or {}).get("dimensions", {})]
        evidence = []
        for e in rows:
            evidence.extend(((e.get("judge") or {}).get("dimensions", {}).get(key) or {}).get("evidence", []))
        uncertainty = [((e.get("judge") or {}).get("dimensions", {}).get(key) or {}).get("uncertainty") for e in rows]
        result[key] = {
            "mean": round(statistics.mean(values), 3) if values else None,
            "evidence": evidence[:3],
            "uncertainty_counts": {u: uncertainty.count(u) for u in set(uncertainty) if u is not None},
        }
    return result


def render_markdown(state, config, selection, benchmark=None):
    now = datetime.now(timezone.utc).isoformat()
    mock = state.get("is_mock")
    crossover_n = config["population"].get("crossover_count", 0)
    lines = []
    lines.append("# VFSE-V2 RPE-GA 中文现代短诗逆向提示词实验报告")
    lines.append("")
    lines.append(f"- 运行 ID：`{state.get('run_id')}`")
    lines.append(f"- 模式：`{state.get('mode')}`")
    lines.append(f"- 状态：`{state.get('status')}`")
    lines.append(f"- 生成时间：{now}")
    lines.append(f"- 实验名称：{config['experiment']['name']}")
    lines.append("")
    if mock:
        lines.append("> **MOCK / DRY-RUN 警告：** 本报告中的诗歌、评分、差异分析、适应度和对照结果均由固定规则模拟生成。"
                     "它们只用于验证代码流程，**不是真实模型输出，不能作为研究数据或结论引用**。")
        lines.append("")
    if state.get("status") == "paused_after_gen":
        lines.append(f"> **阶段暂停提示：** 本次运行已按 `--stop-after-gen` 在第 `{state.get('generation')}` 代后暂停，"
                     "供人工复核指标与生成效果；可通过 `--resume --run-id` 继续后续代数。")
        lines.append("")
    lines.append("## 1. 运行设置")
    lines.append("")
    lines.append(_table(
        ["项目", "值"],
        [
            ["参考诗数量", len(selection["references"])],
            ["留出诗数量", len(selection["held_out"])],
            ["种群规模 m", config["population"]["size"]],
            ["最大演化轮数 k", config["population"]["generations"]],
            ["每代算子", f"变异 {config['population']['size']} 个 + 语义重组 {crossover_n} 个"],
            ["优化题目数", len(config["topics"]["optimization"])],
            ["独立测试题目数", len(config["topics"]["test"])],
            ["每题基础生成次数", config["generation"]["repetitions"]],
            ["盲测每题重复次数", config["benchmark"]["repetitions"]],
            ["评审 rubric", config["evaluation"]["rubric_version"]],
            ["特征 schema", config["evaluation"].get("feature_schema", "—")],
            ["前置场景扩写", config["generation"].get("expansion_mode", "none")],
            ["生成模型", state.get("generation_model") or "见 ledger"],
            ["评审模型", state.get("judge_model") or "见 ledger"],
            ["API 调用上限", config["budget"]["max_api_calls"]],
            ["Token 上限", config["budget"]["max_total_tokens"]],
        ],
    ))
    lines.append("")
    lines.append("## 2. 参考语料与留出语料")
    lines.append("")
    lines.append(f"语料文件：`{selection['source_path']}`；SHA-256：`{selection['corpus_sha256']}`")
    lines.append("")
    rows = [[p["poem_id"], p.get("title") or "", p["han_length"], p.get("period") or "", p["text_sha256"][:12]]
            for p in selection["references"]]
    lines.append("### 参考集（仅用于搜索 Prompt）")
    lines.append("")
    lines.append(_table(["poem_id", "标题", "汉字数", "时期", "文本哈希"], rows))
    lines.append("")
    rows = [[p["poem_id"], p.get("title") or "", p["han_length"], p.get("period") or "", p["text_sha256"][:12]]
            for p in selection["held_out"]]
    lines.append("### 留出集（仅用于最终独立测试）")
    lines.append("")
    lines.append(_table(["poem_id", "标题", "汉字数", "时期", "文本哈希"], rows))
    lines.append("")
    lines.append(f"参考集内部平均风格相似度（确定性指标，仅作诊断）：{_fmt(selection['reference_diversity'].get('mean_style_similarity'))}")
    lines.append("")
    lines.append("## 3. 题目")
    lines.append("")
    lines.append("### 优化题目")
    lines.append("")
    lines.append(_table(["id", "题目", "体裁", "行数上限", "要求"],
                        [[t["id"], t["topic"], t.get("genre", "modern"), t.get("max_lines", ""), t.get("requirements", "")]
                         for t in config["topics"]["optimization"]]))
    lines.append("")
    lines.append("### 独立测试题目")
    lines.append("")
    lines.append(_table(["id", "题目", "体裁", "行数上限", "要求"],
                        [[t["id"], t["topic"], t.get("genre", "modern"), t.get("max_lines", ""), t.get("requirements", "")]
                         for t in config["topics"]["test"]]))
    lines.append("")
    lines.append("## 4. 每代适应度变化")
    lines.append("")
    history = state.get("fitness_history", [])
    if history:
        hist_has_warmth = any(h.get("emotional_warmth_mean") is not None for h in history)
        hist_has_cross = any(h.get("cross_topic_penalty") is not None for h in history)
        hist_headers = ["代", "领先候选", "合格率", "合格作品风格分", "综合适应度", "候选池均值", "连续未提升"]
        if hist_has_warmth:
            hist_headers.append("情感弧线均值")
        if hist_has_cross:
            hist_headers.append("跨题罚分")
        hist_rows = []
        for h in history:
            item = [
                h["generation"], h.get("leader_id", "—"), _fmt(h.get("eligible_rate")),
                _fmt(h.get("eligible_style")), _fmt(h["best"]), _fmt(h["mean"]), h["stale_generations"],
            ]
            if hist_has_warmth:
                item.append(_fmt(h.get("emotional_warmth_mean")))
            if hist_has_cross:
                item.append(_fmt(h.get("cross_topic_penalty")))
            hist_rows.append(item)
        lines.append(_table(hist_headers, hist_rows))
    else:
        lines.append("尚未产生完整的演化代记录。")
    lines.append("")
    if state.get("early_stopped"):
        lines.append(f"提前停止：{state['early_stopped']}")
        lines.append("")
    lines.append("## 5. 当前种群与淘汰记录")
    lines.append("")
    generations = state.get("generations", [])
    if generations:
        last = generations[-1]
        cand_by_id = {
            c["id"]: c
            for c in (
                state.get("initialization", {}).get("candidates", [])
                + state.get("population", [])
                + state.get("all_children", [])
            )
            if c.get("id")
        }
        ranking_rows = last.get("ranking", [])
        row_warmths = [
            row.get("emotional_warmth_mean")
            if row.get("emotional_warmth_mean") is not None
            else _candidate_metric(cand_by_id.get(row.get("candidate_id")), "emotional_warmth_mean")
            for row in ranking_rows
        ]
        row_cross = [
            row.get("cross_topic_penalty")
            if row.get("cross_topic_penalty") is not None
            else _candidate_metric(cand_by_id.get(row.get("candidate_id")), "cross_topic_penalty")
            for row in ranking_rows
        ]
        show_warmth = any(v is not None for v in row_warmths)
        show_cross = any(v is not None for v in row_cross)
        headers = ["排名", "候选", "父代", "来源", "合格率", "合格风格分", "适应度", "文学质量"]
        if show_warmth:
            headers.append("情感弧线均值")
        if show_cross:
            headers.append("跨题罚分")
        headers.extend(["入选", "淘汰/入选原因"])
        rows = []
        for idx, row in enumerate(ranking_rows):
            cells = [
                row["rank"], row["candidate_id"], row.get("parent_id") or "—", row.get("origin"),
                _fmt(row.get("eligible_rate")), _fmt(row.get("eligible_style")),
                _fmt(row.get("fitness")), _fmt(row.get("literary_quality_score")),
            ]
            if show_warmth:
                cells.append(_fmt(row_warmths[idx]))
            if show_cross:
                cells.append(_fmt(row_cross[idx]))
            cells.extend(["是" if row.get("selected") else "否", row["reason"]])
            rows.append(cells)
        lines.append(_table(headers, rows))
    else:
        lines.append("尚未产生世代选择记录。")
    lines.append("")
    best = _best_candidate(state)
    if best:
        lines.append("## 6. 当前/最优 Style Prompt")
        lines.append("")
        lines.append("```text")
        lines.append(best["prompt"])
        lines.append("```")
        lines.append("")
        best_rows = [
            ["候选 ID", best["id"]],
            ["合格率", _fmt(best.get("eligible_rate"))],
            ["合格作品风格分", _fmt(best.get("eligible_style"))],
            ["适应度", _fmt(best.get("fitness"))],
            ["满足全部约束", best.get("eligible")],
            ["风格相似度（全样本）", _fmt(best.get("style_score"))],
            ["其中确定性指标", _fmt(best.get("deterministic_style_score"))],
            ["其中 LLM 评审", _fmt(best.get("judge_style_score"))],
            ["文学质量", _fmt(best.get("literary_quality_score"))],
            ["题意符合", _fmt(best.get("topic_adherence"))],
            ["原创性", _fmt(best.get("originality"))],
        ]
        warmth_mean = _candidate_metric(best, "emotional_warmth_mean")
        if warmth_mean is not None:
            best_rows.append(["情感弧线均值（emotional_warmth）", _fmt(warmth_mean)])
        cross_penalty = _candidate_metric(best, "cross_topic_penalty")
        if cross_penalty is not None:
            best_rows.append(["跨题模板罚分（cross_topic_penalty）", _fmt(cross_penalty)])
        best_rows.extend([
            ["评价样本数", best.get("evaluation_count")],
            ["逐首适应度标准差", _fmt(best.get("score_std"))],
            ["Prompt 字数", best.get("prompt_length_chars")],
            ["长度惩罚", _fmt(best.get("prompt_length_penalty"))],
            ["来源", best.get("origin")],
            ["代", best.get("generation")],
            ["父代", best.get("parent_id") or "—"],
        ])
        lines.append(_table(["指标", "值"], best_rows))
        lines.append("")
        cross_diag = _candidate_metric(best, "cross_topic_diagnostics")
        if cross_diag:
            lines.append(f"> 跨题模板诊断：{json.dumps(cross_diag, ensure_ascii=False)}")
            lines.append("")
        initial = _initial_best(state)
        if initial:
            lines.append("### 初始最优 Prompt 与当前最优 Prompt 的差异")
            lines.append("")
            diff = list(difflib.unified_diff(
                initial["prompt"].splitlines(), best["prompt"].splitlines(),
                fromfile=f"initial:{initial['id']}", tofile=f"best:{best['id']}", lineterm="",
            ))
            if diff:
                lines.append("```diff")
                lines.extend(diff)
                lines.append("```")
            else:
                lines.append("初始最优与当前最优文本相同。")
            lines.append("")
            lines.append(
                f"初始最优候选：`{initial['id']}`（合格率 {_fmt(initial.get('eligible_rate'))}，"
                f"合格风格分 {_fmt(initial.get('eligible_style'))}，适应度 {_fmt(initial.get('fitness'))}）；"
                f"当前最优候选：`{best['id']}`（合格率 {_fmt(best.get('eligible_rate'))}，"
                f"合格风格分 {_fmt(best.get('eligible_style'))}，适应度 {_fmt(best.get('fitness'))}）。"
            )
            lines.append("")
        dims = _dimension_means(best, config)
        if dims:
            lines.append("### 最优候选的评审维度")
            lines.append("")
            rows = []
            for key, item in dims.items():
                rows.append([
                    DIMENSION_LABELS.get(key, key),
                    f"{_fmt(item.get('mean'))}/5",
                    str(item.get("uncertainty_counts", {})),
                    "；".join(str(x) for x in item.get("evidence", [])[:2]) or "—",
                ])
            lines.append(_table(["维度", "均分", "不确定性计数", "证据摘录"], rows))
            lines.append("")
    lines.append("## 7. 演化子代记录（变异与语义重组）")
    lines.append("")
    mutation_rows = []
    for child in state.get("all_children", []):
        changes = child.get("changes", [])
        mutation_rows.append([
            child.get("generation"), child.get("id"), child.get("origin") or "mutation",
            child.get("parent_id"),
            "、".join(sorted({c.get("op", "?") for c in changes})) or "—",
            _fmt(child.get("eligible_rate")),
            _fmt(child.get("eligible_style")),
            _fmt(child.get("fitness")),
            child.get("summary", ""),
        ])
    if mutation_rows:
        lines.append(_table(["代", "子代", "算子", "父代", "操作", "合格率", "合格风格", "适应度", "摘要"], mutation_rows))
    else:
        lines.append("尚无演化子代记录。")
    lines.append("")
    lines.append("> 注意：被淘汰的子代不在最终 `state.population` 中；完整父子代与变更记录见 `population/gen_*.json`、`mutations/*.json`。")
    lines.append("")
    lines.append("## 8. 对照实验")
    lines.append("")
    if benchmark and benchmark.get("groups"):
        rows = []
        for key in ("A", "B", "C"):
            group = benchmark["groups"].get(key, {})
            agg = group.get("aggregate", {})
            rows.append([
                key, group.get("label", ""), _fmt(agg.get("eligible_rate")),
                _fmt(agg.get("eligible_style")), _fmt(agg.get("style_score")),
                _fmt(agg.get("literary_quality_score")), _fmt(agg.get("topic_adherence")),
                _fmt(agg.get("originality")), _fmt(agg.get("form_ok_rate")),
                _fmt(agg.get("copy_rate")), group.get("usage", {}).get("calls"),
                group.get("usage", {}).get("total_tokens"),
            ])
        lines.append(_table(
            ["组", "说明", "合格率", "合格风格分", "全样本风格分", "文学质量", "题意", "原创性", "格式通过率", "复制率", "API 调用", "Token"],
            rows,
        ))
        lines.append("")
        lines.extend(_qualified_summary(benchmark))
        lines.append(f"全部已评分作品风格分（诊断）：{', '.join(benchmark.get('ranking_by_style_score', []))}")
        lines.append("")
        lines.append("C 组相对基线差值：")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(benchmark.get("comparison", {}), ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("")
        lines.append("公平性记录：")
        lines.append("")
        for key, value in benchmark.get("fairness", {}).items():
            lines.append(f"- {key}: {value}")
        lines.append("")
        lines.append("局限：")
        lines.append("")
        for item in benchmark.get("limitations", []):
            lines.append(f"- {item}")
    elif benchmark:
        lines.append(f"对照实验未完成：{benchmark}")
    else:
        lines.append("本次运行尚未执行对照实验（阶段暂停、`benchmark.enabled=false` 或因预算/错误中止）。")
    lines.append("")
    lines.append("## 9. API 使用与成本")
    lines.append("")
    usage = state.get("llm_summary") or {}
    if usage:
        lines.append(_table(
            ["项目", "值"],
            [[k, _fmt(v)] for k, v in usage.items()],
        ))
    else:
        lines.append("没有可用的调用汇总。")
    lines.append("")
    lines.append("## 10. 事实边界与方法说明")
    lines.append("")
    if mock:
        lines.append("**运行性质：** 本次为离线 Mock 验证运行，全部作品与评分为规则模拟数据，仅验证流程完整性。")
    else:
        lines.append(
            f"**运行性质：** 本次为真实 DeepSeek API 运行（生成模型 `{state.get('generation_model')}`，"
            f"匿名评审模型 `{state.get('judge_model')}`），全部记录可由 `ledger.jsonl` 与 `cache.jsonl` 审计。"
        )
    lines.append("")
    lines.append("本实验寻找的是“在新题目下具有稳定可迁移风格控制效果的精炼 Prompt”，**不是**恢复诗人的真实创作指令。"
                 "高 ROUGE-1 只说明字面重合，不参与风格主分；审美判断仍建议结合人工盲读核查。")
    lines.append("")
    if state.get("limitations"):
        lines.append("### 本次运行特定限制")
        lines.append("")
        for item in state["limitations"]:
            lines.append(f"- {item}")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_reports(state, config, selection, store, benchmark=None):
    report = render_markdown(state, config, selection, benchmark)
    store.write_text("report.md", report)
    if benchmark:
        store.write_json("benchmark/benchmark.json", benchmark)
        store.write_text("benchmark/benchmark.md", render_benchmark_markdown(benchmark))
    return report


def render_benchmark_markdown(benchmark):
    lines = ["# VFSE-V2 对照实验报告", ""]
    if benchmark.get("is_mock"):
        lines.append("> **MOCK 警告：** 以下数字为固定规则模拟，不是真实 API 结果。")
        lines.append("")
    rows = []
    for key in ("A", "B", "C"):
        group = benchmark["groups"].get(key, {})
        agg = group.get("aggregate", {})
        rows.append([
            key, group.get("label", ""), _fmt(agg.get("eligible_rate")),
            _fmt(agg.get("eligible_style")), _fmt(agg.get("style_score")),
            _fmt(agg.get("literary_quality_score")), _fmt(agg.get("topic_adherence")),
            _fmt(agg.get("originality")), _fmt(agg.get("form_ok_rate")),
            _fmt(agg.get("copy_rate")), group.get("usage", {}).get("calls"),
            group.get("usage", {}).get("total_tokens"),
        ])
    lines.append(_table(
        ["组", "说明", "合格率", "合格风格分", "全样本风格分", "文学质量", "题意", "原创性", "格式通过率", "复制率", "API 调用", "Token"],
        rows,
    ))
    lines.append("")
    lines.extend(_qualified_summary(benchmark))
    lines.append("全部已评分作品风格分（诊断）：" + ", ".join(benchmark.get("ranking_by_style_score", [])))
    lines.append("")
    lines.append("## 组间差值")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(benchmark.get("comparison", {}), ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")
    lines.append("## 公平性与独立测试")
    lines.append("")
    for key, value in benchmark.get("fairness", {}).items():
        lines.append(f"- {key}: {value}")
    lines.append("")
    lines.append("## 局限")
    lines.append("")
    for item in benchmark.get("limitations", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 测试题目")
    lines.append("")
    lines.append(_table(["id", "题目", "体裁", "要求"],
                        [[t["id"], t["topic"], t.get("genre"), t.get("requirements", "")]
                         for t in benchmark.get("test_topics", [])]))
    lines.append("")
    return "\n".join(lines) + "\n"
