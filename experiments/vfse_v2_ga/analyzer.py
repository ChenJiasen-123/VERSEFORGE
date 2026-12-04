"""Phase 4: evidence-based, evaluation-grounded style difference analysis for VFSE-V2."""
from __future__ import annotations

import json
import statistics

from experiments.reverse_prompt_engineering.llm import BudgetExhausted, LLMOutputError, is_output_truncation_error
from .corpus import anonymous_references
from .metrics import corpus_stylometry_summary, diagnose_poem_vs_corpus
from .validation import PANEL_V2_STYLE_DIMENSIONS, STYLE_DIMENSIONS, style_dimensions_for_config, validate_analysis
from .source_poetics import system_for


ANALYZER_SYSTEM = """你是中文现代短诗比较诗学细读者与提示词诊断专家。你会看到：
1. 一组来自同一诗人的匿名参考短诗及其客观表面分布统计；
2. 当前候选风格指令（Prompt）；
3. 按该指令在若干现代日常题目上生成的短诗；
4. 匿名评审与确定性风格指标给出的瓶颈诊断摘要（最低分维度、表面分布偏离、反套路警告、格式违规）。

你的任务是结合文本细读与定量诊断，精准定位“为什么当前生成诗还不够神似参考诗，或哪里写成了平庸的日常分行列句”，并审查 Prompt 本身的病因。不要猜测作者身份。

请重点检查：
1. 已经自然复现的风格特征（如短制凝练度、轻盈词域、奇趣视角等）。
2. 核心短板，尤其排查以下常见病灶：
   - 诗核平庸（epigrammatic_core / everyday_leap）：只是老实描写日常物件（电梯、微波炉、积水等），缺少一针见血的警句感或瞬间跃入奇想/心理尺度的翻转；
   - **双向跃迁与审题张力（everyday_leap / whimsical_twist）**：遇到抽象大命题是否迅速用清澈微物落地；遇到窄具象物件/场景时，是否仅仅停在老实描物或编浅层小段子，而没有抓住其语义张力照见爱、生命、孤独、时间或希望等大主题？
   - **纵向推进感缺席（progression）与场景扩写转化不当**：后半句/后半段是否沿着同一核心奇想或语义张力轴完成了不可逆的“加码、升级或尺度跃迁”（而不是原地平行描摹同一物件或虎头蛇尾）；若开启了前置场景扩写（`expand_v1` / `vfse_v2_expand`），检查 Prompt 是否善用了其中的尺度张力与推进转折，且意象是否保持正向生命力而非沉重苦情或拉成长篇叙事；
   - 奇趣与元诗缺席（whimsical_twist / metapoetic_imagery）：比喻呆板常规，缺少轻巧反常识的拟人变形，或缺少与想象/梦境/语言灵气的自然互喻；
   - **情感弧线与明朗落点（emotional_warmth）**：严格区分“前半段暗色/冷清铺垫 → 中后段奇想点亮/回暖/自由突围”的欲扬先抑写法，与“整首诗落点停在冷漠、被退回、无人回应或灰败闭环”的消极收尾；同时排查混入苦大仇深陈词、油腻熟词或喊口号式廉价鸡汤；
   - **跨题母题与句式模板单一化**：排查是否把所有日常题目都强行写成“词语/句子/标点/逗号/句号/断行”元诗套路，或每首第一行机械套用“A 是 B”定义句式；
   - **行末句号切分散文化（syntax_equation / compression_lineation）**：排查行末出现 `。` 导致的散文切分感，以及散文式因果连词、长句铺陈和留白不足；
   - 收尾平塌或说教（closure_resonance）：末行只是普通动作收场或点破道理，没有轻巧回甘的一震；
   - 串味抄袭风险：Prompt 或生成稿漏入参考诗标志性具体名物与短语。
3. Prompt 病因审查：哪些条款太笼统、哪些条款诱发冗长铺陈或说教、哪些条款强迫无关题目套用标点/句子元诗或首行“A是B”模板、哪些关键维度在 Prompt 里缺失或相互冲突。
4. 给出 3—5 条高优先级、可直接转化为“替换/删减/精炼 Prompt”的修改建议（严禁建议写后自检计数、硬编码全诗总行数/总节数，或写入具体参考名物）。

证据规则：
- 给出短引文或具体指标证据；明确区分 observation 与 interpretation；confidence 用 low / medium / high。

只输出 JSON，不要 markdown。JSON 结构：
{
  "reproduced": [{"feature": "...", "generated_evidence": "...", "reference_evidence": "...", "claim_type": "observation|interpretation", "confidence": "low|medium|high"}],
  "missing": [{"feature": "...", "generated_evidence": "...", "reference_evidence": "...", "claim_type": "...", "confidence": "..."}],
  "extraneous": [{"feature": "...", "generated_evidence": "...", "claim_type": "...", "confidence": "..."}],
  "prompt_issues": [{"quote": "...", "issue_type": "ineffective|vague|redundant|conflicting|over_specific|template_inducing", "explanation": "...", "claim_type": "...", "confidence": "..."}],
  "topic_overreliance": {"assessment": "...", "evidence": "...", "claim_type": "...", "confidence": "..."},
  "summary": "一段直击核心瓶颈的总结",
  "actionable_suggestions": ["...", "..."]
}"""


def _generated_poems(evaluation, ref_texts, limit=6):
    rows = []
    for item in evaluation.get("evaluations", []):
        if not item.get("ok"):
            continue
        gen = item.get("generation") or {}
        text = gen.get("text") or ""
        diag = diagnose_poem_vs_corpus(text, ref_texts) if text and ref_texts else {}
        rows.append({
            "topic_id": item.get("topic_id"),
            "topic": item.get("topic"),
            "repetition": item.get("repetition"),
            "title": gen.get("title"),
            "lines": gen.get("raw_lines") or gen.get("lines") or [],
            "text": text,
            "form_ok": gen.get("form_ok", True),
            "form_issues": gen.get("form_issues") or [],
            "surface_deviations": diag.get("deviations", []),
            "anti_slop_flags": diag.get("anti_slop_flags", []),
        })
        if len(rows) >= limit:
            break
    return rows


def _evaluation_digest(evaluation: dict) -> dict:
    ok_rows = [item for item in evaluation.get("evaluations", []) if item.get("ok")]
    if not ok_rows:
        return {}
    dim_means = {}
    weak_notes = {}
    from .discovery_judge import STYLE_DIMS as DISCOVERY_STYLE_DIMS
    all_style_dims = STYLE_DIMENSIONS + PANEL_V2_STYLE_DIMENSIONS + DISCOVERY_STYLE_DIMS
    for dim in all_style_dims:
        scores = [
            item["judge"]["dimensions"][dim]["score"]
            for item in ok_rows if "judge" in item and dim in item["judge"].get("dimensions", {})
        ]
        if scores:
            dim_means[dim] = round(statistics.mean(scores), 2)
    ordered_weak = sorted(dim_means.items(), key=lambda kv: kv[1])
    for dim, _ in ordered_weak[:4]:
        rationales = []
        for item in ok_rows:
            r = item.get("judge", {}).get("dimensions", {}).get(dim, {}).get("rationale")
            if r and r not in rationales:
                rationales.append(r)
        weak_notes[dim] = rationales[:2]
    form_failures = [
        {"topic_id": item.get("topic_id"), "issues": (item.get("generation") or {}).get("form_issues", [])}
        for item in evaluation.get("evaluations", [])
        if (item.get("generation") or {}).get("form_issues")
    ]
    return {
        "eligible_rate": evaluation.get("eligible_rate"),
        "style_score": evaluation.get("style_score"),
        "deterministic_style_score": evaluation.get("deterministic_style_score"),
        "judge_style_score": evaluation.get("judge_style_score"),
        "literary_quality_score": evaluation.get("literary_quality_score"),
        "emotional_warmth_mean": evaluation.get("emotional_warmth_mean"),
        "cross_topic_penalty": evaluation.get("cross_topic_penalty", 0.0),
        "cross_topic_diagnostics": evaluation.get("cross_topic_diagnostics"),
        "dimension_means_sorted_weakest_first": ordered_weak,
        "weakest_dimension_rationales": weak_notes,
        "form_failures": form_failures,
    }


def _fallback(candidate, reason):
    return {
        "reproduced": [],
        "missing": [],
        "extraneous": [],
        "prompt_issues": [{
            "quote": "",
            "issue_type": "ineffective",
            "explanation": reason,
            "claim_type": "observation",
            "confidence": "high",
        }],
        "topic_overreliance": {
            "assessment": "无法判断：没有可用的生成作品。",
            "evidence": "",
            "claim_type": "observation",
            "confidence": "high",
        },
        "summary": reason,
        "actionable_suggestions": [
            "保留父代中已自然有效的轻盈词域与短制压缩原则。",
            "强化从日常细节跃向奇趣或元诗翻转的警句诗核指引。",
            "删去冗余或与题目篇幅冲突的硬配额表述。",
        ],
        "fallback": True,
        "mock": bool(candidate.get("mock")),
    }


def analyze_candidate(llm, config, candidate, evaluation, selection):
    ref_texts = [p["text"] for p in selection["references"]]
    generated = _generated_poems(evaluation, ref_texts)
    if not generated:
        return _fallback(candidate, "父代没有产生可用作品，无法做真实差异分析；使用保守的本地回退建议。")
    payload = {
        "kind": "rpe_analyze_candidate",
        "reference_stylometry_summary": corpus_stylometry_summary(ref_texts),
        "reference_poems": anonymous_references(selection["references"]),
        "candidate_prompt": candidate["prompt"],
        "evaluation_digest": _evaluation_digest(evaluation),
        "generated_poems": generated,
        "analysis_dimensions": list(STYLE_DIMENSIONS) + ["prompt_instruction_quality", "topic_overreliance"],
        "output_schema": "见系统消息",
    }
    try:
        data, meta = llm.call_json(
            purpose="rpe_analyze_candidate",
            system=system_for(config, "analyze", ANALYZER_SYSTEM),
            user=json.dumps(payload, ensure_ascii=False),
            max_tokens=config["population"]["analysis_max_tokens"],
            temperature=config["population"]["analysis_temperature"],
            thinking=config["population"].get("thinking"),
            validator=validate_analysis,
            cache_variant=f"{candidate['id']}:analysis:vfse-v2-v4",
        )
        data["analysis_model"] = meta.get("model")
        data["analysis_meta"] = meta
        data["fallback"] = False
        data["mock"] = bool(getattr(llm, "mock", False))
        return data
    except BudgetExhausted:
        raise
    except LLMOutputError as exc:
        fallback = _fallback(candidate, f"LLM 差异分析失败：{type(exc).__name__}: {exc}")
        fallback["analysis_error"] = str(exc)
        return fallback
    except RuntimeError as exc:
        if not is_output_truncation_error(exc):
            raise
        fallback = _fallback(candidate, f"LLM 差异分析输出被截断：{exc}")
        fallback["analysis_error"] = str(exc)
        return fallback
    except (ValueError, TypeError) as exc:
        fallback = _fallback(candidate, f"LLM 差异分析失败：{type(exc).__name__}: {exc}")
        fallback["analysis_error"] = str(exc)
        return fallback
