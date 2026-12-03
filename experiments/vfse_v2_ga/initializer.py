"""Phase 1: generate the initial population of style prompts for VFSE-V2."""
from __future__ import annotations

import json
import random

from experiments.reverse_prompt_engineering.llm import LLMOutputError, is_output_truncation_error
from .corpus import anonymous_references
from .metrics import corpus_stylometry_summary
from .validation import validate_init, validate_prompt
from .source_poetics import choices_for, enabled, system_for


INIT_SYSTEM = """你是一位中文现代短诗比较诗学与创作指导专家。你会看到若干来自同一诗人的匿名参考短诗，以及这批作品的客观表面分布统计（行长、短制压缩度、无标点断行率、词汇质地等）。
你的任务不是写文学评论，也不是猜测作者，而是归纳这批参考诗最核心、可迁移的“警句诗核、日常起跳与奇趣跃迁、轻盈词域与短制呼吸”规律，写成一份精炼、高密度的“风格指令”，使另一个完全看不到参考诗的写作者，在面对任何全新现代日常题目时，也能写出神似而非照搬名物或机械拼装的短诗。

硬性要求：
1. 精炼高密度：输出 5—6 条编号原则（可加一句简短总纲），总字数控制在 240—480 字左右（不超过 650 字，理想在 520 字以内）。
2. 严禁硬编码全诗总行数或总节数（如禁止写“全诗控制在2—12行”“总节数1—3节”），篇幅与分节交由具体题目要求决定；但应强调短制凝练、少铺陈、单节紧凑的呼吸方式。
3. 严禁写入参考语料的具体示范名物或可被直接照搬的诗意短语（不得把具体食物、器物、城市名或现成比喻写进指令词表），只描述“从题目自身的日常微物或生活细节起跳，瞬间跃入奇趣想象、元诗意识或温和生命自省”的转化机制与句法功能。
4. 严禁机械填空模板与写后计数自检：不要规定固定句首克隆或模板填空，禁止写“完成后自检”“数出明喻处数”“逐项统计”。
5. 抓住“小巧警句感 + 奇趣轻盈 + 温热余韵”的统一：词域清澈鲜活、不过度堆砌苦大仇深大词或甜腻网文熟词；善用凝练的诗性判断/拟人变形与简省连词；结尾轻巧点睛或留出回甘余韵，不做生硬说教。
6. 禁止出现任何诗人姓名，禁止引用参考原句，禁止出现“参考上面”“这些诗”等依赖语，禁止使用“富有诗意”“意境深远”等空泛套话。
7. 只输出 JSON，不要 markdown，不要额外解释。

JSON 结构：
{"prompt": "完整风格指令", "design_notes": "归纳依据简述（不引用长句）", "covered_dimensions": ["epigrammatic_core", "everyday_leap", "whimsical_twist", "progression", "compression_lineation", "metapoetic_imagery", "lexical_lightness", "syntax_equation", "closure_resonance", "emotional_warmth"]}"""


def _rules(config):
    return {
        **config["prompt_rules"],
        "min_prompt_chars": config["population"]["min_prompt_chars"],
        "max_prompt_chars": config["population"]["max_prompt_chars"],
    }


def _payload(config, selection, *, focus, index, total, mode):
    ref_texts = [p["text"] for p in selection["references"]]
    return {
        "kind": "rpe_initialize" if mode == "population" else "rpe_reverse_once",
        "task": "从匿名参考短诗及客观分布统计反推可迁移的中文现代短诗风格指令",
        "mode": mode,
        "candidate_index": index,
        "candidate_total": total,
        "focus": focus,
        "reference_stylometry_summary": corpus_stylometry_summary(ref_texts),
        "reference_poems": anonymous_references(selection["references"], include_title=enabled(config)),
        "constraints": {
            "prompt_chars": [config["population"]["min_prompt_chars"], config["population"]["max_prompt_chars"]],
            "target_chars_ideal": [240, int(config["evaluation"].get("prompt_length_free", 520))],
            "instruction_units_range": [
                config["prompt_rules"]["min_instruction_units"],
                config["prompt_rules"].get("max_instruction_units", 8),
            ],
            "no_poet_names": True,
            "no_reference_quotes": True,
            "no_hardcoded_poem_line_or_stanza_totals": True,
            "no_post_writing_counting_checklists": True,
            "must_be_independently_usable": True,
            "do_not_send_or_infer_author_identity": True,
        },
        "output_schema": {
            "prompt": "string",
            "design_notes": "string",
            "covered_dimensions": "array[string]",
        },
    }


def _one_call(llm, config, selection, *, focus, index, total, mode, cache_tag,
              payload_extra=None, temperature_override=None, validation_selection=None):
    payload = _payload(config, selection, focus=focus, index=index, total=total, mode=mode)
    if payload_extra:
        payload.update(payload_extra)
    temp = (
        temperature_override
        if temperature_override is not None
        else (config["population"]["init_temperature"] if mode == "population" else 0.7)
    )
    data, meta = llm.call_json(
        purpose="rpe_initialize" if mode == "population" else "rpe_reverse_once",
        system=system_for(config, "initialize", INIT_SYSTEM),
        user=json.dumps(payload, ensure_ascii=False),
        max_tokens=config["population"]["init_max_tokens"],
        temperature=temp,
        thinking=config["population"].get("thinking"),
        validator=validate_init,
        cache_variant=cache_tag,
    )
    prompt = data.get("prompt", "").strip()
    val_sel = validation_selection or selection
    validation = validate_prompt(
        prompt, rules=_rules(config), references=val_sel["references"],
        target_name=val_sel["target_name"], target_aliases=val_sel.get("target_aliases"),
        min_chars=config["population"]["min_prompt_chars"],
        max_chars=config["population"]["max_prompt_chars"],
    )
    return data, meta, prompt, validation


def make_prompt_candidate(llm, config, selection, *, focus, index, total, mode="population",
                          cache_tag="init-0", temperature_override=None, validation_selection=None):
    """Generate one prompt and repair deterministic rule violations a bounded number of times."""
    attempts = []
    data, meta, prompt, validation = _one_call(
        llm, config, selection, focus=focus, index=index, total=total, mode=mode, cache_tag=cache_tag,
        temperature_override=temperature_override, validation_selection=validation_selection,
    )
    attempts.append({"attempt": 1, "validation": validation, "meta": meta})
    repairs = config["population"]["max_prompt_repair_attempts"]
    for repair in range(repairs):
        if validation["ok"]:
            break
        feedback = (
            "上一次生成的指令违反了以下硬性规则：" + "；".join(validation["errors"]) +
            "。请完整重写更精炼的 prompt（5—6条，不写全诗总行数/总节数，不写自检计数清单，不写入参考诗具体名物，不引用原句）。"
        )
        data, meta, prompt, validation = _one_call(
            llm, config, selection, focus=focus, index=index, total=total, mode=mode,
            cache_tag=f"{cache_tag}-repair{repair + 1}",
            payload_extra={"_validation_feedback": feedback},
            temperature_override=temperature_override,
            validation_selection=validation_selection,
        )
        attempts.append({"attempt": repair + 2, "validation": validation, "meta": meta})
    return {
        "origin": "initializer" if mode == "population" else "one_shot_reverse",
        "focus": focus,
        "source_index": index,
        "prompt": prompt,
        "design_notes": data.get("design_notes", "") if data else "",
        "covered_dimensions": data.get("covered_dimensions", []) if data else [],
        "valid": validation["ok"],
        "validation": validation,
        "attempts": attempts,
        "model": meta.get("model") if meta else None,
        "mock": bool(getattr(llm, "mock", False)),
    }


def initialize_population(llm, config, selection):
    size = config["population"]["size"]
    focuses = [
        "整体警句诗核与日常跃迁：聚焦如何从题目自身微小的日常经验起跳，凝成一句刺中要点又轻盈翻转的短诗诗核。",
        "短制压缩与分行节奏：聚焦极简篇幅下的信息密度、利落断行、长短反差与留白呼吸，剪除一切散文解释废话。",
        "轻盈词域与诗性等式句法：聚焦清澈鲜活的现代日常用词、奇崛的判断/定义式句法（化无形感受为可触动作）与拟人变形。",
        "奇趣反转与元诗互喻：聚焦如何在日常表象里翻出反常识童趣、幽默自嘲或“写诗/语言/梦境”与现实物件的巧妙互喻。",
        "温热底色与点睛余韵收束：聚焦机锋之下保有的真诚微暖人情，以及末行如何轻巧落定、点睛回甘而不作道理总结。",
    ]
    focuses = choices_for(config, "initial_focus", focuses)
    candidates = []
    for index in range(size):
        focus = focuses[index % len(focuses)]
        try:
            candidates.append(make_prompt_candidate(
                llm, config, selection, focus=focus, index=index, total=size,
                mode="population", cache_tag=f"vfse-v2-init-{index}",
            ))
        except (LLMOutputError, RuntimeError) as exc:
            if isinstance(exc, RuntimeError) and not is_output_truncation_error(exc):
                raise
            candidates.append(_invalid_record(
                origin="initializer", focus=focus, index=index, error=str(exc), mock=getattr(llm, "mock", False),
            ))
    return candidates


def _invalid_record(*, origin, focus, index, error, mock):
    return {
        "origin": origin,
        "focus": focus,
        "source_index": index,
        "prompt": "",
        "design_notes": "",
        "covered_dimensions": [],
        "valid": False,
        "validation": {"ok": False, "errors": [error], "warnings": [], "metrics": {}},
        "attempts": [],
        "model": None,
        "mock": mock,
    }


def reverse_once(llm, config, selection):
    try:
        return make_prompt_candidate(
            llm, config, selection,
            focus="整体归纳最显著、可跨日常题材独立复用的现代短诗警句诗核、奇趣跃迁、轻盈词域与短制收束规律。",
            index=0, total=1, mode="one_shot_reverse", cache_tag="vfse-v2-benchmark-b-reverse",
        )
    except (LLMOutputError, RuntimeError) as exc:
        if isinstance(exc, RuntimeError) and not is_output_truncation_error(exc):
            raise
        return _invalid_record(
            origin="one_shot_reverse", focus="one_shot_reverse", index=0,
            error=str(exc), mock=getattr(llm, "mock", False),
        )


IMMIGRANT_FOCUSES = (
    "零阶重抽全新视角（统一审美境界与单点变焦）：全诗锁死唯一核心焦点与同一意象宇宙，通过微距到天地全景的多层次变焦推进升级；是否押韵顺其自然（只拒生硬凑韵打油），极简短制、一击即中。",
    "零阶重抽全新视角（白昼生机与焦点跃迁）：站在明朗白昼与蓬勃生机里，咬死单一焦点向外逐级放大尺度，远离暗黑苦情、杂物拼贴与鸡汤口号；是否押韵顺其自然。",
    "零阶重抽全新视角（天真神气与逐层拉远）：是否押韵不作硬性要求，拒绝散乱切换场景与沉重文艺腔，从唯一切口完成表里翻转或逐层变焦到天地尺度，行末不用句号。",
)


def generate_random_immigrant(llm, config, selection, *, generation=1, immigrant_index=0, seed=0):
    """Zero-order fresh prompt generation from a deterministic subsample of reference poems."""
    refs = list(selection["references"])
    sample_size = min(6, len(refs))
    rng = random.Random(f"{seed}:imm:{generation}:{immigrant_index}")
    sampled_refs = rng.sample(refs, sample_size) if sample_size < len(refs) else refs
    sub_selection = {**selection, "references": sampled_refs}
    focuses = choices_for(config, "immigrant_focus", IMMIGRANT_FOCUSES)
    focus = focuses[(generation + immigrant_index) % len(focuses)]
    temp = min(1.15, float(config["population"]["init_temperature"]) + 0.10)
    try:
        record = make_prompt_candidate(
            llm, config, sub_selection,
            focus=focus,
            index=immigrant_index,
            total=max(1, int(config["population"].get("immigrant_count", 1))),
            mode="population",
            cache_tag=f"vfse-v2-immigrant-g{generation:02d}-{immigrant_index}",
            temperature_override=temp,
            validation_selection=selection,
        )
    except (LLMOutputError, RuntimeError) as exc:
        if isinstance(exc, RuntimeError) and not is_output_truncation_error(exc):
            raise
        record = _invalid_record(
            origin="immigrant", focus=focus, index=immigrant_index,
            error=str(exc), mock=getattr(llm, "mock", False),
        )
    record["origin"] = "immigrant"
    record["strategy"] = "zero_order_immigrant"
    record["sampled_reference_ids"] = [p["poem_id"] for p in sampled_refs]
    return record
