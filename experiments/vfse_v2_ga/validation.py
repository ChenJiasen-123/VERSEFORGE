"""Prompt-safety rules and JSON schema validators for VFSE-V2 RPE-GA."""
from __future__ import annotations

import re

from .metrics import longest_common_substring_length


def _han_normalize(text: str) -> str:
    return re.sub(r"[^\u3400-\u9fff]", "", text)


def _instruction_units(prompt: str) -> list[str]:
    line_units = []
    for line in prompt.splitlines():
        body = re.sub(r"^\s*(?:[-*•·]|\d+[.、)]|[一二三四五六七八九十]+[、.)])\s*", "", line).strip()
        if len(body) >= 8:
            line_units.append(body)
    sentence_units = [part.strip() for part in re.split(r"[。；;]\s*", prompt) if len(part.strip()) >= 8]
    return line_units if len(line_units) >= len(sentence_units) else sentence_units


_HARDCODED_POEM_QUOTA_RE = re.compile(
    r"(?:全诗|整首诗?|总行数|总节数|全文)(?:控制在|限定在|保持在|共|分|约|为)?\s*\d+\s*(?:[—–―~～至到-]\s*\d+\s*)?[行节]"
)

_CONTEXT_DEPENDENT_PHRASES = ("前文", "上文", "上述")
_EXTERNAL_MATERIAL_MARKERS = (
    "参考", "作品", "诗", "示例", "例文", "材料", "素材", "原文", "原作",
    "上面", "以上", "所给", "给出", "阅读", "语料",
)
_CONTEXT_WINDOW_CHARS = 12


def _dependency_context_hit(prompt: str, phrase: str) -> str | None:
    """Return the external-material marker that makes `phrase` a dependency, if any."""
    start = prompt.find(phrase)
    while start != -1:
        left = max(0, start - _CONTEXT_WINDOW_CHARS)
        right = min(len(prompt), start + len(phrase) + _CONTEXT_WINDOW_CHARS)
        window = prompt[left:right]
        for marker in _EXTERNAL_MATERIAL_MARKERS:
            if marker in window.replace(phrase, ""):
                return marker
        start = prompt.find(phrase, start + 1)
    return None


def validate_prompt(prompt, *, rules, references, target_name, target_aliases=None,
                    min_chars=None, max_chars=None) -> dict:
    errors, warnings = [], []
    aliases = [target_name] + list(target_aliases or [])
    min_chars = rules.get("min_prompt_chars", 120) if min_chars is None else min_chars
    max_chars = rules.get("max_prompt_chars", 650) if max_chars is None else max_chars
    if not isinstance(prompt, str) or not prompt.strip():
        return {"ok": False, "errors": ["Prompt 为空或不是字符串"], "warnings": [],
                "metrics": {"char_count": 0, "instruction_units": 0}}
    prompt = prompt.strip()
    char_count = len(prompt)
    if char_count < min_chars:
        errors.append(f"Prompt 太短（{char_count} 字），低于 {min_chars} 字")
    if char_count > max_chars:
        errors.append(f"Prompt 太长（{char_count} 字），超过 {max_chars} 字")

    for name in aliases:
        if name and name in prompt:
            errors.append(f"Prompt 出现目标诗人姓名或别名“{name}”；风格指令不得依赖姓名触发模仿")

    for phrase in rules.get("forbidden_dependency_phrases") or []:
        if phrase in _CONTEXT_DEPENDENT_PHRASES:
            marker = _dependency_context_hit(prompt, phrase)
            if marker is not None:
                errors.append(
                    f"Prompt 含有依赖参考材料的说法“{phrase}”（与“{marker}”同现），无法独立使用"
                )
            continue
        if phrase in prompt:
            errors.append(f"Prompt 含有依赖参考材料的说法“{phrase}”，无法独立使用")

    for phrase in rules.get("forbidden_meta_phrases") or []:
        if phrase in prompt:
            errors.append(f"Prompt 含有机械计数/写后自检元指令“{phrase}”，请直接写成自然的创作原则")

    for prop in rules.get("forbidden_signature_props") or []:
        if prop in prompt:
            errors.append(f"Prompt 含有参考语料标志性题材名物或可被照搬的示范短语“{prop}”，会污染无关题目；请改写为抽象类别或关系描述")

    if rules.get("forbid_hardcoded_poem_counts", False):
        match = _HARDCODED_POEM_QUOTA_RE.search(prompt)
        if match:
            errors.append(
                f"Prompt 硬编码了全诗总行数或总节数“{match.group(0)}”，会与不同题目的体裁篇幅要求冲突；篇幅应交由题目要求决定"
            )

    found_vague = [phrase for phrase in rules.get("vague_phrases") or [] if phrase in prompt]
    if len(found_vague) > rules.get("max_vague_phrases", 2):
        errors.append("含糊套话过多：" + "、".join(found_vague))
    elif found_vague:
        warnings.append("含有含糊套话，建议替换为可执行指令：" + "、".join(found_vague))

    numbered_lines = [
        line for line in prompt.splitlines()
        if re.match(r"^\s*(?:[-*•·]|\d+[.、)]|[一二三四五六七八九十]+[、.)]|【[^】]+】)", line)
    ]
    units = _instruction_units(prompt)
    if len(units) < rules.get("min_instruction_units", 3):
        errors.append(f"可执行指令单元不足（{len(units)} < {rules.get('min_instruction_units', 3)}）")
    max_units = rules.get("max_instruction_units")
    if max_units and len(numbered_lines) > int(max_units):
        errors.append(f"编号规则条目过多（{len(numbered_lines)} > {max_units}），容易导致机械清单化；请合并精简")

    normalized_prompt = _han_normalize(prompt)
    longest = 0
    for index, ref in enumerate(references, 1):
        length = longest_common_substring_length(prompt, ref["text"])
        if length > longest:
            longest = length
        ref_lines = [line for line in ref["text"].splitlines() if len(_han_normalize(line)) >= 8]
        for line in ref_lines:
            body = _han_normalize(line)
            if body and body in normalized_prompt:
                errors.append(f"Prompt 复制了参考作品{index}的完整诗句：“{line.strip()}”")
                break
    if longest >= rules.get("max_reference_ngram", 12):
        errors.append(
            f"Prompt 与参考作品存在 {longest} 字连续重合，超过上限 {rules.get('max_reference_ngram', 12)}"
        )
    elif longest >= rules.get("warn_reference_ngram", 8):
        warnings.append(f"Prompt 与参考作品有 {longest} 字连续重合，建议改为概括性表述")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "char_count": char_count,
            "instruction_units": len(units),
            "numbered_items": len(numbered_lines),
            "vague_phrases": found_vague,
            "longest_reference_common_substring": longest,
        },
    }


def validate_poem(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    title = data.get("title")
    lines = data.get("lines")
    if not isinstance(title, str) or not title.strip() or "\n" in title:
        issues.append("title 须为非空单行字符串")
    if not isinstance(lines, list) or not lines:
        issues.append("lines 须为非空数组")
    else:
        if any(not isinstance(line, str) or "\n" in line or "\r" in line for line in lines):
            issues.append("lines 每项须为单行字符串")
        elif not any(line.strip() for line in lines):
            issues.append("lines 至少需要一行非空正文")
    return issues


validate_generation = validate_poem


def validate_init(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    if not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        issues.append("prompt 须为非空字符串")
    if "design_notes" in data and not isinstance(data["design_notes"], str):
        issues.append("design_notes 须为字符串")
    if "covered_dimensions" in data and not isinstance(data["covered_dimensions"], list):
        issues.append("covered_dimensions 须为数组")
    return issues


validate_initializer = validate_init


def validate_mutation(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    if not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        issues.append("prompt 须为非空字符串")
    changes = data.get("changes")
    if not isinstance(changes, list) or not changes:
        issues.append("changes 须为非空数组")
    else:
        for item in changes:
            if not isinstance(item, dict):
                issues.append("changes 每项须为对象")
                break
            if not isinstance(item.get("op"), str) or not item["op"].strip():
                issues.append("每条 change 须有 op")
                break
            if not isinstance(item.get("reason"), str) or not item["reason"].strip():
                issues.append("每条 change 须有 reason")
                break
    if not isinstance(data.get("summary"), str) or not data["summary"].strip():
        issues.append("summary 须为非空字符串")
    return issues


def validate_crossover(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    if not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        issues.append("prompt 须为非空字符串")
    if not isinstance(data.get("from_parent_a"), list) or not data["from_parent_a"]:
        issues.append("from_parent_a 须为非空数组")
    if not isinstance(data.get("from_parent_b"), list) or not data["from_parent_b"]:
        issues.append("from_parent_b 须为非空数组")
    if not isinstance(data.get("summary"), str) or not data["summary"].strip():
        issues.append("summary 须为非空字符串")
    return issues


ANALYSIS_LISTS = ("reproduced", "missing", "extraneous", "prompt_issues", "actionable_suggestions")


def validate_analysis(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    for key in ANALYSIS_LISTS:
        if not isinstance(data.get(key), list):
            issues.append(f"{key} 须为数组")
    if not isinstance(data.get("summary"), str) or not data["summary"].strip():
        issues.append("summary 须为非空字符串")
    if isinstance(data.get("actionable_suggestions"), list) and not data["actionable_suggestions"]:
        issues.append("actionable_suggestions 不能为空")
    topic = data.get("topic_overreliance")
    if topic is not None and not isinstance(topic, dict):
        issues.append("topic_overreliance 须为对象")
    return issues


STYLE_DIMENSIONS = (
    "epigrammatic_core",
    "everyday_leap",
    "whimsical_twist",
    "progression",
    "compression_lineation",
    "metapoetic_imagery",
    "lexical_lightness",
    "syntax_equation",
    "closure_resonance",
    "emotional_warmth",
)

JUDGE_DIMENSIONS = STYLE_DIMENSIONS + (
    "literary_quality",
    "topic_adherence",
    "originality",
)

PANEL_V2_STYLE_DIMENSIONS = (
    "original_macro_insight",
    "audacious_vividness",
    "anti_cliche_clarity",
)

PANEL_V2_JUDGE_DIMENSIONS = PANEL_V2_STYLE_DIMENSIONS + (
    "literary_quality",
    "topic_adherence",
    "originality",
)

PANEL_V2_SUBSTANCE_DIMS = ("original_macro_insight", "topic_adherence", "originality")
PANEL_V2_CRAFT_DIMS = ("audacious_vividness", "anti_cliche_clarity", "literary_quality")


def style_dimensions_for_config(config: dict | None) -> tuple[str, ...]:
    mode = ((config or {}).get("evaluation") or {}).get("judge_mode", "legacy")
    if mode == "discovery_v1":
        from .discovery_judge import STYLE_DIMS
        return STYLE_DIMS
    return PANEL_V2_STYLE_DIMENSIONS if mode in ("panel_v2", "calibrated_v2") else STYLE_DIMENSIONS


def judge_dimensions_for_config(config: dict | None) -> tuple[str, ...]:
    mode = ((config or {}).get("evaluation") or {}).get("judge_mode", "legacy")
    if mode == "discovery_v1":
        from .discovery_judge import JUDGE_DIMS
        return JUDGE_DIMS
    return PANEL_V2_JUDGE_DIMENSIONS if mode in ("panel_v2", "calibrated_v2") else JUDGE_DIMENSIONS


def _validate_dim_subset(data, required_dims: tuple[str, ...], require_evidence: bool = True) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    dimensions = data.get("dimensions")
    if not isinstance(dimensions, dict):
        return ["dimensions 须为对象"]
    for key in required_dims:
        item = dimensions.get(key)
        if not isinstance(item, dict):
            issues.append(f"缺少维度 {key}")
            continue
        score = item.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 5:
            issues.append(f"{key}.score 须为0—5的数值")
        rationale = item.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            issues.append(f"{key}.rationale 须为非空字符串")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or (require_evidence and not evidence):
            issues.append(f"{key}.evidence 须为非空数组")
        uncertainty = item.get("uncertainty")
        if uncertainty is not None and not isinstance(uncertainty, str):
            issues.append(f"{key}.uncertainty 须为字符串")
    if not isinstance(data.get("overall_notes"), str):
        issues.append("overall_notes 须为字符串")
    return issues


def validate_panel_v2_substance(data, require_evidence=True) -> list[str]:
    issues = _validate_dim_subset(data, PANEL_V2_SUBSTANCE_DIMS, require_evidence=require_evidence)
    if isinstance(data, dict) and not isinstance(data.get("clarity_depth_gap_flag"), bool):
        issues.append("clarity_depth_gap_flag 须为布尔值")
    return issues


def validate_panel_v2_craft(data, require_evidence=True) -> list[str]:
    return _validate_dim_subset(data, PANEL_V2_CRAFT_DIMS, require_evidence=require_evidence)


def validate_judge(data, require_evidence=True) -> list[str]:
    issues = _validate_dim_subset(data, JUDGE_DIMENSIONS, require_evidence=require_evidence)
    if isinstance(data, dict) and isinstance(data.get("dimensions"), dict):
        dimensions = data["dimensions"]
        for key in (k for k in dimensions if k not in JUDGE_DIMENSIONS):
            item = dimensions[key]
            if not isinstance(item, dict) or not isinstance(item.get("score"), (int, float)):
                issues.append(f"未定义维度 {key} 缺少数值 score")
    return issues


def validate_pairwise_judge(data) -> list[str]:
    issues = []
    if not isinstance(data, dict):
        return ["输出必须是 JSON 对象"]
    winner = str(data.get("winner", "")).strip().lower()
    if winner not in ("1", "2", "tie"):
        issues.append("winner 须为 '1'、'2' 或 'tie'")
    rationale = data.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        issues.append("rationale 须为非空字符串")
    conf = data.get("confidence")
    if conf is not None and not isinstance(conf, str):
        issues.append("confidence 须为字符串")
    return issues
