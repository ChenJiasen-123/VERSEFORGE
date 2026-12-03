"""Phase 5: targeted prompt mutation + elite semantic crossover for VFSE-V2.

All optimization acts strictly on the natural-language Style Prompt, never by
editing generated poems directly.
"""
from __future__ import annotations

import json
from .source_poetics import choices_for, system_for
import statistics

from .validation import PANEL_V2_STYLE_DIMENSIONS, STYLE_DIMENSIONS, validate_crossover, validate_mutation, validate_prompt


MUTATION_STRATEGIES = (
    (
        "sharpen_epigram_and_leap",
        "强化双向审题跃迁（抽象落地 ＆ 具象见大）与纵向推进感：要求遇到宏大抽象题用日常微物瞬间落地，遇到窄具象物件把物件当作照见生命/孤独/爱/希望等大主题的手段（不老实描物也不写浅层段子）；后半段沿同一核心张力轴不可逆推进升级，砍掉‘像/如同’明喻拐杖与温吞文艺抒情，篇幅越短悍越好。",
    ),
    (
        "compress_light_syntax",
        "极致压缩短制与消除生硬凑韵打油感：是否押韵顺其自然（允许自然音韵，只禁为凑尾韵写顺口溜）；强化统一审美境界，严禁行末句号切分散文与行内空格断顿；大幅缩短单首行数与汉字节奏，砍掉环境交代与过渡连词，保持3—5条精炼Prompt原则。",
    ),
    (
        "warm_wit_and_closure",
        "校准轻盈阳气与去套路收束：坚持白昼敞亮、举重若轻与会心幽默，拒绝靠夜雨/裂缝/磨损/伤感硬拗深刻；严禁‘余温/练习平衡/未说完的话’等平庸文艺腔，也不写死‘光/亮/星/灯/暖色’等字面收尾套路。",
    ),
)

HYPER_MUTATION_LENSES = (
    (
        "minimalist_whitespace_reframe",
        "极简留白重构视角：锁死唯一核心焦点作单点变焦，剥离冗长文艺描写、杂物拼贴与固定收尾套路，保留超短警句跨度与大胆直接命名，是否押韵顺其自然。",
    ),
    (
        "sensory_reversal_reframe",
        "光学变焦与脑洞拆解视角：推翻父代温吞或散乱骨架，以统一审美境界内的物理或空间尺度变焦完成反常识翻转，是否押韵不作硬性要求。",
    ),
    (
        "colloquial_epigram_reframe",
        "犀利口语警句视角：重写为清澈顽皮的现代口语直觉，把规则压缩到3—4条极短原则，优先判断等式与极短问答翻转。",
    ),
    (
        "open_closure_reframe",
        "开放收束去模板视角：彻底取消‘暖色/亮色/光/星/灯’与文艺抒情结尾，鼓励戛然而止、俏皮反转或机智余震，是否押韵顺其自然（只忌凑尾韵打油）。",
    ),
)

MUTATOR_SYSTEM = """你是“风格 Prompt 演化变异器”。你会收到一份父代风格指令、差异分析诊断以及本轮指定的变异策略方向。
你的任务是优化“产生短诗的 Prompt”，绝不直接修改诗歌。

允许的变异操作：add、delete、replace、split、merge、adjust、conflict_fix。

硬性要求：
1. 必须产生实质改进（不得原样返回父代文本），同时保留已验证有效、自然的条款。
2. 优先用 replace / merge / delete 替代盲目堆砌 add；整体保持在 5—6 条编号原则、总字数 240—480 字为佳（绝不超过上限），提醒短制凝练、少铺陈、单节紧凑。
3. 主动多样化喻体与起跳句式：不要强迫无关题目一律套用“词语/句子/标点/逗号/句号/断行”元诗自指，也不要强制每首首行套用“X是Y”定义公式；鼓励自然/日常/感官奇想与动作、条件、场景、判断等多样起跳，同时提醒无句号短行（禁止行末句号切分散文）与行内逗号顿挫。
4. 追求统一审美境界下的单点定焦多层次变焦美感（抽象题用唯一清澈微物落地并逐层拉远，具象题锁死原物从微距到天地广角变焦）、纵向推进感与白昼轻盈阳气：让后半句沿同一核心焦距轴不可逆推进升级，坚决摆脱杂物拼贴、老实静态描物、无灵魂段子与暗黑苦情腔，是否押韵顺其自然（只忌为凑尾韵写顺口溜）；禁止海子式沉重墓碑苦情、廉价鸡汤口号与硬编码“光/亮/星/灯”固定收束。
5. 严禁硬编码全诗总行数或总节数（如禁止“全诗2—12行”“总节数1—3节”），篇幅完全服从具体题目要求。
6. 严禁在指令里写入参考语料的标志性具体名物或可被照搬的示范短语，防止生成模型在无关题目里串味照搬；一律改写为基于题目自身现场物象的转化机制。
7. 严禁写入机械填空句式配额或写后计数自检元指令（如“完成后自检”“数出明喻”“逐项统计”）；禁止出现任何诗人姓名，禁止引用参考原句，禁止出现“参考上面”“这些诗”等依赖语，禁止“意境深远”类套话。
8. 每条修改在 changes 中记录 op、target、reason。只输出 JSON，不要 markdown。

JSON 结构：
{"prompt": "完整子代 Prompt", "changes": [{"op": "replace|delete|merge|adjust|add|conflict_fix|split", "target": "被修改的条款", "reason": "基于哪条诊断观察"}], "preserved": ["保留了什么有效机制"], "summary": "一句话说明本次变异的核心改进"}"""


CROSSOVER_SYSTEM = """你是“风格 Prompt 语义重组器（Semantic Crossover）”。你会收到两份表现优秀但侧重点互补的父代风格指令（Parent A 与 Parent B），以及它们各自在评审维度上的优势剖析。
你的任务是吸收两者的互补长处，融合成一份统一、无冲突、精炼自然的短诗风格指令。

硬性要求：
1. 真正融合而非简单拼接：提取 Parent A 最擅长的警句诗核/日常奇想跃迁机制与 Parent B 最擅长的轻盈词域/无句号压缩分行/明朗回暖收束机制，消除两者之间的矛盾与重复。
2. 保持精炼高密度：合成后控制在 5—6 条编号原则（可含一句总纲），总字数 240—480 字左右，绝不超过字数上限。
3. 主动纠偏与去模板化：剔除强迫所有题目写成“标点/句子/断行”元诗自指或固定首行“X是Y”公式的僵化条款，剔除硬性“暖色/亮色/光/星/灯”收束模板，摆脱温吞文艺抒情腔与生硬凑尾韵打油；强化统一审美境界、单点定焦多层次变焦与白昼轻盈底色（绝不照抄沉重苦情、杂物拼贴或鸡汤口号），是否押韵顺其自然，确保无行末句号短行与轻盈余味。
4. 主动剔除任何父代中残留的：参考诗标志性具体名物/示范台词、机械数字配额、固定填空句式、全诗总行数/总节数限制以及写后自检清单。
5. 禁止诗人姓名、参考原句、依赖参考材料的表述与空泛套话。
6. 只输出 JSON，不要 markdown。

JSON 结构：
{"prompt": "融合后的完整子代 Prompt", "from_parent_a": ["继承自A的核心机制"], "from_parent_b": ["继承自B的核心机制"], "resolved_conflicts": ["消除了什么冗余或冲突"], "summary": "一句话说明重组子代如何兼得双亲优势"}"""


CLAUSE_DROPOUT_SYSTEM = """你是“风格 Prompt 减法裁剪器（Clause Dropout）”。
你会收到一份父代风格指令与诊断信息。你的任务是通过“删减、合并与松绑”做减法变异，消除父代里导致模板化、过拟合或束手束脚的冗长细则，而不是继续叠加规则。

硬性要求：
1. 必须执行实质减法：删除至少 1—2 条最死板、最易诱导套路化或自相矛盾的具体细则（尤其优先剔除“末行留暖色/亮色/光/亮/点亮”等字面收束规定，以及过度细碎的句法微操），合并重复表述。
2. 目标字数压缩到 220—420 字、保留 3—5 条高信噪比核心原则；若父代超过 320 字，子代总字数必须明显短于父代。
3. 保留核心风格骨力：统一审美境界下的单点定焦多层次变焦与轻盈一击（拒绝杂物拼贴与长篇慢吞叙事）、沿同一焦距轴不可逆纵向推进、大跨度脑洞与俏皮神气、是否押韵顺其自然（只忌凑尾韵打油）、少用“像……”明喻拐杖、无行末句号短行；若搭配场景扩写支点，轻盈化用其尺度与推进方向而不写回沉重苦情。
4. 严禁硬编码全诗总行数或总节数，严禁参考语料具体名物/原句，严禁写后自检计数清单、诗人姓名、依赖语与空泛套话。
5. 只输出 JSON，不要 markdown。

JSON 结构：
{"prompt": "裁剪精炼后的完整子代 Prompt", "changes": [{"op": "delete|merge|relax", "target": "被删减或松绑的条款", "reason": "为什么删减能降低模板化并提升泛化"}], "preserved": ["保留了什么不可替代的核心风格约束"], "summary": "一句话说明本次减法裁剪去掉了什么约束、松开了什么空间"}"""


DISRUPTIVE_REFRAME_SYSTEM = """你是“风格 Prompt 破坏性重构器（Disruptive Reframer）”。
你会收到一份当前父代 Prompt、可选的风格对照组 Prompt（contrast_prompt）以及本轮指定的超变异重构视角（hyper_lens）。
不要只做小修小补或保留父代原有编号模板——你要用全新的表达结构、教学隐喻与原则组织方式，为同一个诗学目标写出一条风格指令新分支。

硬性要求：
1. 真正跳出父代文字骨架：换用不同于父代和 contrast_prompt 的句式组织与切入视角（保持 3—5 条凝练原则，总字数 200—460 字），不得只是对父代做同义词微调。
2. 贯彻 hyper_lens 指定的重构视角，同时直击“缺统一境界、缺多层次变焦、偏暗黑或啰嗦”顽疾：明确是否押韵顺其自然（仅禁生硬凑尾韵）、拒绝杂物拼贴、拒绝暗黑苦情腔与连续“像……”明喻，追求统一意象宇宙内沿焦距逐层推开的纵深感，并轻盈化用前置场景扩写尺度；同时避免元诗标点模板、首行千篇一律“X是Y”、字面“光/亮/星/灯”结尾或鸡汤口号。
3. 提醒短制紧凑、日常可感词域、一次鲜活奇想跃迁与无行末句号短行呼吸。
4. 严禁硬编码全诗总行数或总节数，严禁参考语料具体名物/原句，严禁写后自检计数清单、诗人姓名、依赖语与空泛套话。
5. 只输出 JSON，不要 markdown。

JSON 结构：
{"prompt": "重构后的完整子代 Prompt", "changes": [{"op": "reframe|replace|delete", "target": "突破了父代的哪处结构惯性", "reason": "如何配合 hyper_lens 探索新风格生态位"}], "preserved": ["延续了什么核心诗学基因"], "summary": "一句话说明本次破坏性重构开启的新写法方向"}"""


def _rules(config):
    return {
        **config["prompt_rules"],
        "min_prompt_chars": config["population"]["min_prompt_chars"],
        "max_prompt_chars": config["population"]["max_prompt_chars"],
    }


def _free_length(config: dict) -> int:
    return int(
        config["evaluation"].get("prompt_length_free")
        or config["population"].get("prompt_length_free")
        or 520
    )


def _payload(config, parent, analysis, strategy, *, mutation_mode="guided", hyper_lens=None, contrast_prompt=None):
    payload = {
        "kind": "rpe_mutate_prompt",
        "mutation_mode": mutation_mode,
        "mutation_strategy": {"name": strategy[0], "guidance": strategy[1]},
        "parent_prompt": parent["prompt"],
        "parent_length_chars": len(parent.get("prompt", "")),
        "cross_topic_diagnostics": parent.get("cross_topic_diagnostics") or {},
        "behavioral_niche": parent.get("behavioral_niche") or {},
        "analysis": {
            "reproduced": analysis.get("reproduced", []),
            "missing": analysis.get("missing", []),
            "extraneous": analysis.get("extraneous", []),
            "prompt_issues": analysis.get("prompt_issues", []),
            "topic_overreliance": analysis.get("topic_overreliance"),
            "summary": analysis.get("summary", ""),
            "actionable_suggestions": analysis.get("actionable_suggestions", []),
        },
        "allowed_operations": ["replace", "delete", "merge", "adjust", "conflict_fix", "add", "split"],
        "constraints": {
            "prompt_chars": [config["population"]["min_prompt_chars"], config["population"]["max_prompt_chars"]],
            "ideal_chars": [240, _free_length(config)],
            "instruction_units_range": [
                config["prompt_rules"]["min_instruction_units"],
                config["prompt_rules"].get("max_instruction_units", 8),
            ],
            "no_poet_names": True,
            "no_reference_quotes": True,
            "no_hardcoded_poem_line_or_stanza_totals": True,
            "no_post_writing_counting_checklists": True,
            "must_differ_from_parent": True,
            "must_be_independently_usable": True,
        },
    }
    if hyper_lens is not None:
        payload["hyper_lens"] = {"name": hyper_lens[0], "guidance": hyper_lens[1]}
    if contrast_prompt:
        payload["contrast_prompt"] = contrast_prompt
    return payload


def _validate_child_vs_parent(prompt: str, parent_prompt: str, config: dict, selection: dict) -> dict:
    validation = validate_prompt(
        prompt, rules=_rules(config), references=selection["references"],
        target_name=selection["target_name"], target_aliases=selection.get("target_aliases"),
        min_chars=config["population"]["min_prompt_chars"],
        max_chars=config["population"]["max_prompt_chars"],
    )
    if prompt.strip() == parent_prompt.strip():
        errors = list(validation["errors"]) + ["子代 Prompt 与父代完全相同，未发生有效变异"]
        validation = {**validation, "ok": False, "errors": errors}
    return validation


def _run_mutation_with_repair(llm, config, selection, parent, payload, *, system, strategy_name, cache_tag_base, temperature):
    system = system_for(config, "mutate", system)
    attempts = []
    data, meta = llm.call_json(
        purpose="rpe_mutate_prompt",
        system=system,
        user=json.dumps(payload, ensure_ascii=False),
        max_tokens=config["population"]["mutation_max_tokens"],
        temperature=temperature,
        thinking=config["population"].get("thinking"),
        validator=validate_mutation,
        cache_variant=cache_tag_base,
    )
    prompt = data.get("prompt", "").strip()
    validation = _validate_child_vs_parent(prompt, parent.get("prompt", ""), config, selection)
    attempts.append({"attempt": 1, "validation": validation, "meta": meta})
    for repair in range(config["population"]["max_prompt_repair_attempts"]):
        if validation["ok"]:
            break
        retry_payload = dict(payload)
        retry_payload["_validation_feedback"] = (
            "上一次子代 Prompt 未通过校验：" + "；".join(validation["errors"]) +
            "。请输出完整重写后的子代 Prompt（3—6条，不写全诗总行数/总节数，不写自检计数，不写入参考诗具体名物，且必须与父代有实质差异）。"
        )
        data, meta = llm.call_json(
            purpose="rpe_mutate_prompt",
            system=system,
            user=json.dumps(retry_payload, ensure_ascii=False),
            max_tokens=config["population"]["mutation_max_tokens"],
            temperature=temperature,
            thinking=config["population"].get("thinking"),
            validator=validate_mutation,
            cache_variant=f"{cache_tag_base}:repair{repair + 1}",
        )
        prompt = data.get("prompt", "").strip()
        validation = _validate_child_vs_parent(prompt, parent.get("prompt", ""), config, selection)
        attempts.append({"attempt": repair + 2, "validation": validation, "meta": meta})
    return {
        "prompt": prompt,
        "valid": validation["ok"],
        "validation": validation,
        "strategy": strategy_name,
        "changes": data.get("changes", []),
        "preserved": data.get("preserved", []),
        "summary": data.get("summary", ""),
        "attempts": attempts,
        "model": meta.get("model"),
        "mock": bool(getattr(llm, "mock", False)),
    }


def mutate_candidate(llm, config, parent, analysis, selection, *, round_id=None, strategy_index=0, temperature_override=None):
    strategies = choices_for(config, "mutation_strategy", MUTATION_STRATEGIES)
    if len(parent.get("prompt", "")) > _free_length(config):
        strategy = strategies[1]
    else:
        strategy = strategies[int(strategy_index) % len(strategies)]
    payload = _payload(config, parent, analysis, strategy, mutation_mode="guided")
    tag_base = f"{parent['id']}:mut:{round_id or parent.get('generation', 0)}:{strategy[0]}:v5"
    temp = config["population"]["mutation_temperature"] if temperature_override is None else float(temperature_override)
    return _run_mutation_with_repair(
        llm, config, selection, parent, payload,
        system=MUTATOR_SYSTEM, strategy_name=strategy[0], cache_tag_base=tag_base, temperature=temp,
    )


def dropout_mutate_candidate(llm, config, parent, analysis, selection, *, round_id=None, temperature_override=None):
    """Subtractive clause-dropout mutation: prune rigid/bloated rules and overfitted closure templates."""
    strategy = (
        "clause_dropout",
        "通过删减与合并条款解除过度微操（尤其优先去掉字面光/亮/暖色收束规定），保留3—5条核心风格基因并将篇幅精简至220—420字。",
    )
    payload = _payload(config, parent, analysis, strategy, mutation_mode="clause_dropout")
    payload["constraints"]["ideal_chars"] = [220, 420]
    tag_base = f"{parent['id']}:dropout:{round_id or parent.get('generation', 0)}:v5"
    temp = config["population"]["mutation_temperature"] if temperature_override is None else float(temperature_override)
    return _run_mutation_with_repair(
        llm, config, selection, parent, payload,
        system=CLAUSE_DROPOUT_SYSTEM, strategy_name="clause_dropout", cache_tag_base=tag_base, temperature=temp,
    )


def disruptive_reframe_candidate(
    llm, config, parent, analysis, selection, *,
    round_id=None, lens_index=0, contrast_parent=None, temperature_override=None,
):
    """Hyper-mutated structural reframing at elevated temperature using rotating lenses and contrast prompt."""
    lenses = choices_for(config, "hyper_lens", HYPER_MUTATION_LENSES)
    lens = lenses[int(lens_index) % len(lenses)]
    contrast_prompt = (contrast_parent or {}).get("prompt")
    if contrast_prompt == parent.get("prompt"):
        contrast_prompt = None
    payload = _payload(
        config, parent, analysis, lens,
        mutation_mode="disruptive_reframe",
        hyper_lens=lens,
        contrast_prompt=contrast_prompt,
    )
    payload["constraints"]["ideal_chars"] = [200, 460]
    boost = float(config["population"].get("stagnation_temp_boost", 0.25))
    temp = (
        min(1.2, float(config["population"]["mutation_temperature"]) + boost)
        if temperature_override is None
        else float(temperature_override)
    )
    tag_base = f"{parent['id']}:reframe:{round_id or parent.get('generation', 0)}:{lens[0]}:v5"
    return _run_mutation_with_repair(
        llm, config, selection, parent, payload,
        system=DISRUPTIVE_REFRAME_SYSTEM,
        strategy_name=f"disruptive_reframe:{lens[0]}",
        cache_tag_base=tag_base,
        temperature=temp,
    )


def _parent_profile_digest(candidate: dict) -> dict:
    evaluation = candidate.get("evaluation") or {}
    ok_rows = [row for row in evaluation.get("evaluations", []) if row.get("ok")]
    dims = {}
    for dim in STYLE_DIMENSIONS + PANEL_V2_STYLE_DIMENSIONS:
        vals = [
            row["judge"]["dimensions"][dim]["score"]
            for row in ok_rows if "judge" in row and dim in row["judge"].get("dimensions", {})
        ]
        if vals:
            dims[dim] = round(statistics.mean(vals), 2)
    top_dims = sorted(dims.items(), key=lambda kv: kv[1], reverse=True)[:4]
    weak_dims = sorted(dims.items(), key=lambda kv: kv[1])[:3]
    return {
        "id": candidate["id"],
        "eligible_rate": candidate.get("eligible_rate"),
        "eligible_style": candidate.get("eligible_style"),
        "deterministic_style_score": candidate.get("deterministic_style_score"),
        "judge_style_score": candidate.get("judge_style_score"),
        "literary_quality_score": candidate.get("literary_quality_score"),
        "strongest_dimensions": top_dims,
        "weakest_dimensions": weak_dims,
        "prompt": candidate.get("prompt", ""),
    }


def crossover_candidates(llm, config, parent_a, parent_b, selection, *, round_id="g01", pair_index=0):
    """Recombine two complementary elite parents into one unified, compact child prompt."""
    payload = {
        "kind": "rpe_crossover_prompt",
        "parent_a": _parent_profile_digest(parent_a),
        "parent_b": _parent_profile_digest(parent_b),
        "constraints": {
            "prompt_chars": [config["population"]["min_prompt_chars"], config["population"]["max_prompt_chars"]],
            "ideal_chars": [240, _free_length(config)],
            "instruction_units_range": [
                config["prompt_rules"]["min_instruction_units"],
                config["prompt_rules"].get("max_instruction_units", 8),
            ],
            "no_poet_names": True,
            "no_reference_quotes": True,
            "no_hardcoded_poem_line_or_stanza_totals": True,
            "no_post_writing_counting_checklists": True,
            "must_be_independently_usable": True,
        },
    }
    attempts = []
    tag_base = f"{parent_a['id']}+{parent_b['id']}:xover:{round_id}:{pair_index}:v4"
    data, meta = llm.call_json(
        purpose="rpe_crossover_prompt",
        system=system_for(config, "crossover", CROSSOVER_SYSTEM),
        user=json.dumps(payload, ensure_ascii=False),
        max_tokens=config["population"]["mutation_max_tokens"],
        temperature=config["population"]["mutation_temperature"],
        thinking=config["population"].get("thinking"),
        validator=validate_crossover,
        cache_variant=tag_base,
    )
    prompt = data.get("prompt", "").strip()
    validation = validate_prompt(
        prompt, rules=_rules(config), references=selection["references"],
        target_name=selection["target_name"], target_aliases=selection.get("target_aliases"),
        min_chars=config["population"]["min_prompt_chars"],
        max_chars=config["population"]["max_prompt_chars"],
    )
    if prompt in (parent_a.get("prompt", "").strip(), parent_b.get("prompt", "").strip()):
        validation = {**validation, "ok": False, "errors": list(validation["errors"]) + ["重组子代与某一父代完全相同"]}
    attempts.append({"attempt": 1, "validation": validation, "meta": meta})
    for repair in range(config["population"]["max_prompt_repair_attempts"]):
        if validation["ok"]:
            break
        retry_payload = dict(payload)
        retry_payload["_validation_feedback"] = (
            "上一次重组子代未通过校验：" + "；".join(validation["errors"]) +
            "。请重新输出精炼统一的完整 Prompt（5—6条，不写全诗总行数/总节数，不写自检清单，不写入参考诗具体名物）。"
        )
        data, meta = llm.call_json(
            purpose="rpe_crossover_prompt",
            system=system_for(config, "crossover", CROSSOVER_SYSTEM),
            user=json.dumps(retry_payload, ensure_ascii=False),
            max_tokens=config["population"]["mutation_max_tokens"],
            temperature=config["population"]["mutation_temperature"],
            thinking=config["population"].get("thinking"),
            validator=validate_crossover,
            cache_variant=f"{tag_base}:repair{repair + 1}",
        )
        prompt = data.get("prompt", "").strip()
        validation = validate_prompt(
            prompt, rules=_rules(config), references=selection["references"],
            target_name=selection["target_name"], target_aliases=selection.get("target_aliases"),
            min_chars=config["population"]["min_prompt_chars"],
            max_chars=config["population"]["max_prompt_chars"],
        )
        if prompt in (parent_a.get("prompt", "").strip(), parent_b.get("prompt", "").strip()):
            validation = {**validation, "ok": False, "errors": list(validation["errors"]) + ["重组子代与某一父代完全相同"]}
        attempts.append({"attempt": repair + 2, "validation": validation, "meta": meta})
    changes = (
        [{"op": "crossover_a", "target": item, "reason": f"继承父代 {parent_a['id']}"} for item in data.get("from_parent_a", [])] +
        [{"op": "crossover_b", "target": item, "reason": f"继承父代 {parent_b['id']}"} for item in data.get("from_parent_b", [])]
    )
    return {
        "prompt": prompt,
        "valid": validation["ok"],
        "validation": validation,
        "strategy": "semantic_crossover",
        "changes": changes or [{"op": "crossover", "target": "双亲融合", "reason": data.get("summary", "")}],
        "preserved": list(data.get("from_parent_a", [])) + list(data.get("from_parent_b", [])),
        "resolved_conflicts": data.get("resolved_conflicts", []),
        "summary": data.get("summary", ""),
        "attempts": attempts,
        "model": meta.get("model"),
        "mock": bool(getattr(llm, "mock", False)),
    }
