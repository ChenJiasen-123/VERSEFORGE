"""Phase 2: generate short modern poems from a candidate prompt and topic.

The generation call never receives reference poems, the poet's name, a
candidate id, generation number, or evaluation feedback.
"""
from __future__ import annotations

import json
import re

from experiments.reverse_prompt_engineering.llm import BudgetExhausted, LLMOutputError, is_output_truncation_error
from poetry_agent.core import Poem, Task, check
from .validation import validate_poem
from .source_poetics import system_for


GENERATOR_SYSTEM = """你是中文现代短诗写作者。你会收到一份风格指令、一个日常创作题目和体裁篇幅要求。
你完全看不到任何参考作品、作者姓名或评价结果。请独立完成一首短诗。

要求：
1. 严格按风格指令写作，但不要解释或引用风格指令。
2. 题目、体裁、总行数、分节和题目中的明确要求优先于风格指令；如果风格指令与题目要求冲突，以题目要求为准，并在不违反题目的前提下尽量执行风格指令。
3. 本实验要求极简短制（总上限通常为 2—12 行，理想篇幅偏向 2—6 行一击即中的浓缩短诗，除非风格指令另有需要，不必拉长成铺陈叙事）；是否押韵不作硬性规定，允许自然流露的音韵回响，但切勿为了生硬凑尾韵牺牲措辞鲜活度与奇想跳跃，也不要复述既有作品的成句、人物或现成比喻。
4. 只输出 JSON，不要 markdown。
5. 若输入中提供 scene_expansion_anchor（前置审题与变焦锚点提供的唯一焦点、尺度推进与禁忌），请锁死同一审美境界与核心物象宇宙展开多层次变焦（微距→中景→天地广角），严禁东拼西凑无关道具；宏大抽象题要靠单一清澈物象落地并逐层拉远，窄具象物件题要把焦点当作透视天地与生命秩序的光学镜口，保持轻盈明朗、白昼生机与纵深推进。
JSON 结构：{"title": "标题", "lines": ["第一行", "第二行", ...]}
每一行必须是一个独立的字符串元素，不要在一行里放多个换行。分节可以用空字符串 "" 表示；不要用含空格的行代替空行。"""


_RANGE = r"(\d+)\s*[—–―~～至到-]\s*(\d+)"


def stanza_shape(raw_lines: list[str]) -> list[int]:
    """每节的非空行数；空字符串表示分节。"""
    blocks: list[int] = []
    current = 0
    for line in raw_lines:
        if line.strip():
            current += 1
        elif current:
            blocks.append(current)
            current = 0
    if current:
        blocks.append(current)
    return blocks


def requirement_issues(raw_lines: list[str], topic: dict, config: dict | None = None) -> list[str]:
    """检查短诗总行数上下限（默认 2—12 行）、分节数（1—3 节）和每节行数。"""
    issues: list[str] = []
    requirements = topic.get("requirements") or ""
    gen_cfg = (config or {}).get("generation") or {}
    default_min = int(gen_cfg.get("min_lines", 2))
    default_max = int(topic.get("max_lines") or gen_cfg.get("max_lines", 12))
    allow_stanza_breaks = bool(gen_cfg.get("allow_stanza_breaks", True))

    total = sum(1 for line in raw_lines if line.strip())
    blocks = stanza_shape(raw_lines)

    match = re.search(r"(?<!每节)" + _RANGE + r"\s*行", requirements)
    if match:
        low, high = int(match.group(1)), int(match.group(2))
    else:
        low, high = default_min, default_max
    if total < low:
        issues.append(f"正文{total}行，少于{low}行")
    if total > high:
        issues.append(f"正文{total}行，超过{high}行")

    if not allow_stanza_breaks and len(blocks) > 1:
        issues.append(f"正文分{len(blocks)}节，但配置不允许分节")
    else:
        optional_match = re.search(r"(?:可?不分节或|不?分节或)\s*分?\s*" + _RANGE + r"\s*节", requirements)
        strict_match = re.search(r"分\s*" + _RANGE + r"\s*节", requirements)
        if optional_match:
            s_low, s_high = 1, int(optional_match.group(2))
        elif strict_match:
            s_low, s_high = int(strict_match.group(1)), int(strict_match.group(2))
        else:
            s_low, s_high = 1, 3
        if not s_low <= len(blocks) <= s_high:
            issues.append(f"正文{len(blocks)}节，要求{s_low}—{s_high}节")

    per_stanza = re.search(r"每节\s*" + _RANGE + r"\s*行", requirements)
    if per_stanza:
        p_low, p_high = int(per_stanza.group(1)), int(per_stanza.group(2))
        bad = [index for index, size in enumerate(blocks, 1) if not p_low <= size <= p_high]
        if bad:
            issues.append(f"第{'、'.join(map(str, bad))}节行数不在{p_low}—{p_high}行内")
    else:
        cap_match = re.search(r"每节不超过\s*(\d+)\s*行", requirements)
        if cap_match:
            cap = int(cap_match.group(1))
            bad = [index for index, size in enumerate(blocks, 1) if size > cap]
            if bad:
                issues.append(f"第{'、'.join(map(str, bad))}节行数超过{cap}行")
    return issues


def task_from_topic(topic: dict, config: dict) -> Task:
    genre = topic.get("genre") or config["generation"]["default_genre"]
    max_lines = int(topic.get("max_lines") or config["generation"].get("max_lines") or config["generation"]["default_max_lines"])
    kwargs = {
        "topic": topic["topic"],
        "genre": genre,
        "max_lines": max_lines,
        "extra_requirements": topic.get("requirements") or config["generation"].get("default_requirements", ""),
    }
    if genre == "qijue":
        kwargs["qijue_pattern"] = topic.get("pattern")
    elif genre == "wujue":
        kwargs["wujue_pattern"] = topic.get("pattern")
    elif genre in ("wulv", "qilv"):
        kwargs["lushi_pattern"] = topic.get("pattern")
    elif genre == "ci":
        kwargs["ci_profile"] = topic.get("ci_profile")
    return Task(**kwargs)


VFSE_V2_EXPANSION_RUNTIME_WRAPPER = """
请严格按照上述双向审题与正向生命力扩写原则，将用户输入的创作题目转化为极简、高张力的“诗学立意支点 JSON”（绝不直接写诗句，绝不规定行数、标点、修辞或押韵，绝不编造日常琐事流水账；严格尊重原题明示硬条件）。
只输出一个合法 JSON 对象，不要 markdown：
{
  "topic_route": "abstract_to_concrete|concrete_to_abstract",
  "entry_anchor": "起跳的一件清澈日常微物、感官或具体瞬间（不超过22字）",
  "world_scale": "从具体切口抓取出的语义张力与所照见的大主题/生活尺度（不超过42字）",
  "stance_and_relation": "发话位置、温和连接或俏皮共情朝向（不超过28字）",
  "arc_turn": "从切口向核心认知/正向情感跃迁的纵向推进方向（不超过34字）",
  "avoid": "本题须避开的浅层描物流水账、沉重苦情或鸡汤口号（不超过30字）"
}
"""


def _validate_expansion_anchor(data) -> list[str]:
    issues: list[str] = []
    if not isinstance(data, dict):
        return ["扩写输出必须是 JSON 对象"]
    for key in ("entry_anchor", "world_scale", "stance_and_relation", "arc_turn", "avoid"):
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            issues.append(f"缺少或无效字段：{key}")
    return issues


def _format_expansion_anchor(anchor: dict) -> str:
    route = (anchor.get("topic_route") or "").strip()
    prefix = f"审题路径：{route}｜" if route else ""
    scale_label = "语义张力与大主题" if route else "尺度关系"
    return (
        f"{prefix}"
        f"起跳切口：{anchor.get('entry_anchor', '')}｜"
        f"{scale_label}：{anchor.get('world_scale', '')}｜"
        f"发话姿态：{anchor.get('stance_and_relation', '')}｜"
        f"推进转折：{anchor.get('arc_turn', '')}｜"
        f"避俗：{anchor.get('avoid', '')}"
    )


def expand_topic_scene(llm, config, topic: dict, *, cache_variant: str) -> dict | None:
    """Call Step-2 scene expansion engine (expand_v1 or vfse_v2_expand) when enabled."""
    gen_cfg = config.get("generation") or {}
    exp_mode = gen_cfg.get("expansion_mode", "none")
    if exp_mode not in ("expand_v1", "vfse_v2_expand"):
        return None
    if exp_mode == "vfse_v2_expand":
        from poetry_agent.core import load_vfse_v2_expansion_prompt
        exp_prompt = load_vfse_v2_expansion_prompt()
        wrapper = VFSE_V2_EXPANSION_RUNTIME_WRAPPER
    else:
        from poetry_agent.core import load_optimal_expansion_prompt
        from experiments.reverse_prompt_engineering.expansion_ga import EXPANSION_RUNTIME_WRAPPER
        exp_prompt = load_optimal_expansion_prompt()
        wrapper = EXPANSION_RUNTIME_WRAPPER

    reqs = topic.get("requirements") or gen_cfg.get("default_requirements", "")
    payload = {
        "kind": "vfse_v2_expand_scene",
        "expansion_mode": exp_mode,
        "topic": topic["topic"],
        "requirements": reqs,
    }
    try:
        data, meta = llm.call_json(
            purpose="vfse_v2_expand_scene",
            system=exp_prompt + "\n" + wrapper,
            user=json.dumps(payload, ensure_ascii=False),
            max_tokens=int(gen_cfg.get("expansion_max_tokens", 4096)),
            temperature=float(gen_cfg.get("expansion_temperature", 0.7)),
            thinking=gen_cfg.get("thinking"),
            validator=_validate_expansion_anchor,
            cache_variant=cache_variant,
        )
    except BudgetExhausted:
        raise
    except (LLMOutputError, RuntimeError, ValueError, TypeError) as exc:
        if isinstance(exc, RuntimeError) and not is_output_truncation_error(exc):
            raise
        return None
    return {
        "anchor": data,
        "formatted": _format_expansion_anchor(data),
        "meta": meta,
    }


def generation_payload(style_prompt: str, topic: dict, config: dict, *, expansion_anchor: dict | None = None) -> dict:
    gen_cfg = config["generation"]
    payload = {
        "kind": "rpe_generate_poem",
        "style_prompt": style_prompt,
        "topic": topic["topic"],
        "genre": topic.get("genre") or gen_cfg["default_genre"],
        "min_lines": int(topic.get("min_lines") or gen_cfg.get("min_lines", 2)),
        "max_lines": int(topic.get("max_lines") or gen_cfg.get("max_lines") or gen_cfg["default_max_lines"]),
        "allow_stanza_breaks": bool(gen_cfg.get("allow_stanza_breaks", True)),
        "requirements": topic.get("requirements") or gen_cfg.get("default_requirements", ""),
        "output_schema": {"title": "string", "lines": "array[string]"},
    }
    if expansion_anchor and expansion_anchor.get("formatted"):
        payload["scene_expansion_anchor"] = expansion_anchor["formatted"]
    return payload


def generate_poem(
    llm,
    config,
    style_prompt: str,
    topic: dict,
    *,
    cache_variant: str,
    expansion_cache_variant: str | None = None,
) -> dict:
    task = task_from_topic(topic, config)
    exp_mode = (config.get("generation") or {}).get("expansion_mode", "none")
    expansion = expand_topic_scene(
        llm, config, topic,
        cache_variant=expansion_cache_variant or f"{exp_mode}:{topic['id']}",
    )
    payload = generation_payload(style_prompt, topic, config, expansion_anchor=expansion)
    repair_attempts = int(config["generation"].get("max_form_repair_attempts", 0))
    last_result = None
    try:
        for attempt in range(repair_attempts + 1):
            current_payload = dict(payload)
            if attempt:
                current_payload["_previous_draft"] = last_result["raw_lines"]
                current_payload["_form_feedback"] = (
                    "上一稿（见 _previous_draft）未通过题目格式检查：" + "；".join(last_result["form_issues"]) +
                    "。请完整保留原诗的声口、警句诗核与奇趣，仅针对违规处精简/微调行数或分节空行，确保总行数、总节数和每节行数全部严格符合 requirements；分节用空字符串 \"\" 表示。"
                )
            try:
                data, meta = llm.call_json(
                    purpose="rpe_generate_poem",
                    system=system_for(config, "generate", GENERATOR_SYSTEM),
                    user=json.dumps(current_payload, ensure_ascii=False),
                    max_tokens=config["generation"]["max_tokens"],
                    temperature=config["generation"]["temperature"],
                    thinking=config["generation"]["thinking"],
                    validator=validate_poem,
                    cache_variant=(cache_variant if attempt == 0 else f"{cache_variant}:formrepair{attempt}"),
                )
            except LLMOutputError:
                if last_result is not None:
                    return last_result
                raise
            raw_lines = [line.strip() for line in data["lines"]]
            body_lines = [line for line in raw_lines if line]
            if not body_lines:
                raise ValueError("lines 没有非空正文")
            poem = Poem(str(data["title"]).strip(), body_lines)
            form_issues = check(poem, task) + requirement_issues(raw_lines, topic, config=config)
            text = "\n".join(raw_lines).strip("\n")
            result = {
                "ok": True,
                "topic_id": topic["id"],
                "title": poem.title,
                "lines": poem.lines,
                "raw_lines": raw_lines,
                "text": text,
                "form_ok": not form_issues,
                "form_issues": form_issues,
                "form_repair_attempts": attempt,
                "expansion_mode": exp_mode,
                "expansion_anchor": expansion.get("anchor") if expansion else None,
                "meta": meta,
                "mock": bool(getattr(llm, "mock", False)),
            }
            if not form_issues or attempt >= repair_attempts:
                return result
            last_result = result
        return last_result
    except BudgetExhausted:
        raise
    except LLMOutputError as exc:
        return {
            "ok": False,
            "topic_id": topic.get("id"),
            "title": None,
            "lines": [],
            "text": "",
            "form_ok": False,
            "form_issues": [f"生成失败：{type(exc).__name__}: {exc}"],
            "meta": {},
            "mock": bool(getattr(llm, "mock", False)),
        }
    except RuntimeError as exc:
        if not is_output_truncation_error(exc):
            raise
        return {
            "ok": False,
            "topic_id": topic.get("id"),
            "title": None,
            "lines": [],
            "text": "",
            "form_ok": False,
            "form_issues": [f"生成输出被截断：{exc}"],
            "meta": {},
            "mock": bool(getattr(llm, "mock", False)),
        }
    except (ValueError, TypeError) as exc:
        return {
            "ok": False,
            "topic_id": topic.get("id"),
            "title": None,
            "lines": [],
            "text": "",
            "form_ok": False,
            "form_issues": [f"生成失败：{type(exc).__name__}: {exc}"],
            "meta": {},
            "mock": bool(getattr(llm, "mock", False)),
        }
