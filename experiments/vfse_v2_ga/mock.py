"""Deterministic offline mock for VFSE-V2 dry-runs and tests.

Mock outputs are synthetic.  They are clearly marked in the run state and may
not be reported as real model behaviour, scores, or research findings.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

from experiments.reverse_prompt_engineering.llm import Budget, JsonlLedger, LLM, LLMCache
from .validation import (
    JUDGE_DIMENSIONS,
    PANEL_V2_CRAFT_DIMS,
    PANEL_V2_SUBSTANCE_DIMS,
    STYLE_DIMENSIONS,
)


def _h(*parts) -> int:
    body = "\x1f".join(str(p) for p in parts)
    return int(hashlib.sha256(body.encode("utf-8")).hexdigest(), 16)


def _pick(seq, seed, offset=0):
    return seq[(seed + offset) % len(seq)]


PROMPT_ANGLES = [
    "从题目自身的日常微小器物起跳，凝成一句反常识又微暖的警句诗核。",
    "篇幅保持短制压缩，少用铺陈解释，让每一行都直接推进奇趣视角切换。",
    "用清澈鲜活的现代日常词汇取代沉重套话，善用‘X是Y’的诗性等式定义。",
    "把日常物理现象轻轻转成写诗、梦境或时间的小小隐喻，保有轻盈灵气。",
    "末行用轻巧点睛或带一点幽默余温的回响收束，不做生硬道理总结。",
]

# Short modern lines free of any forbidden signature props.
POEM_LINES = [
    "按钮替楼层记住所有短促的心跳",
    "旧纸片在页码之间偷偷测量季节",
    "玻璃门转了一圈把夜色加热成白昼",
    "水洼把整片云端缩成鞋尖的镜子",
    "黑暗突然把黑板擦成一张空白信笺",
    "光亮重新接通时我们假装刚刚醒来",
    "每一盏灯都在等一个轻巧的理由",
    "风把未说完的半句话折成纸船",
    "时间偶尔也在口袋里打个盹",
    "所有沉默都只是尚未押韵的动词",
    "人们把疲惫放进热气腾腾的夜晚",
    "而梦悄悄在门缝底下交换钥匙",
]


class MockVFSEV2LLM:
    """A deterministic rule-based stand-in for the DeepSeek client."""

    mock = True
    model = "vfse-v2-mock-not-a-language-model"

    def __init__(self, seed=0):
        self.seed = int(seed)
        self.calls = 0
        self.requests = []

    def complete(self, system, user, timeout=90, max_tokens=1200, thinking=None, temperature=None):
        self.calls += 1
        try:
            payload = json.loads(user)
        except (TypeError, ValueError):
            payload = {"kind": "unknown", "raw": user}
        self.requests.append({"kind": payload.get("kind"), "system": system, "user": user, "payload": payload})
        kind = payload.get("kind")
        seed = _h(self.seed, kind, user)
        if kind in ("rpe_initialize", "rpe_reverse_once"):
            data = self._prompt_payload(payload, seed)
        elif kind == "vfse_v2_expand_scene":
            topic = str(payload.get("topic") or "日常物件")
            is_abstract = any(k in topic for k in ("爱", "孤独", "生命", "时间", "希望", "思念", "告别", "成长"))
            data = {
                "topic_route": "abstract_to_concrete" if is_abstract else "concrete_to_abstract",
                "entry_anchor": f"{topic}微小的日常动作或清澈实物切口",
                "world_scale": f"抓住{topic}内里的张力，照见生活生机、陪伴与时间辽阔",
                "stance_and_relation": "温和清澈的轻声呼告与会心共情",
                "arc_turn": "从切口张力纵向推向更深的情感顿悟或轻盈释怀",
                "avoid": "切忌只停在静态描物、写成琐事流水账或沉重苦情大词",
                "mock": True,
            }
        elif kind == "rpe_generate_poem":
            data = self._poem_payload(payload, seed)
        elif str(payload.get("rubric_version", "")).startswith("vfse-discovery-judge"):
            from .discovery_judge import SUBSTANCE_DIMS, CRAFT_DIMS
            poem = payload.get("poem") or {}
            quote = next((x for x in poem.get("text", "").splitlines() if x.strip()), poem.get("title", ""))
            holistic = "discovery_validity、expression_necessity" in system
            if '"risk_level"' in system and not holistic:
                data = dict(risk_level="none", risk_type="none", evidence=[quote],
                            rationale="Mock独立反例审查，不作为真实判断", valid_part="Mock流程测试")
            else:
                dims = SUBSTANCE_DIMS + CRAFT_DIMS if holistic else (SUBSTANCE_DIMS if '"discovery_validity"' in system else CRAFT_DIMS)
                data = dict(dimensions={k: dict(score=3.5, evidence=[quote], rationale="Mock测试，不是研究数据", uncertainty="high") for k in dims},
                            overall_notes="Mock评委流程测试", confidence="high")
                if dims == SUBSTANCE_DIMS:
                    data["reading"] = dict(discovery="Mock", grounding=["Mock"], topic_relation="Mock", substitution_test="Mock")
                else:
                    data["reading"] = dict(strongest_line=quote, deletion_test="Mock", ending_function="Mock", style_relation="Mock")
                if holistic:
                    data["reading"].update(discovery="Mock", grounding=["Mock"], topic_relation="Mock", substitution_test="Mock")
        elif kind in ("rpe_judge_poem", "vfse_v2_judge_poem"):
            data = self._judge_payload(payload, seed, JUDGE_DIMENSIONS)
        elif kind == "vfse_v2_judge_substance":
            data = self._judge_payload(payload, seed, PANEL_V2_SUBSTANCE_DIMS)
            data["clarity_depth_gap_flag"] = False
        elif kind == "vfse_v2_judge_craft":
            data = self._judge_payload(payload, seed, PANEL_V2_CRAFT_DIMS)
        elif kind == "rpe_analyze_candidate":
            data = self._analysis_payload(payload, seed)
        elif kind == "rpe_mutate_prompt":
            data = self._mutation_payload(payload, seed)
        elif kind == "rpe_crossover_prompt":
            data = self._crossover_payload(payload, seed)
        elif kind in ("rpe_pairwise_poem", "vfse_v2_pairwise_poem"):
            p1 = (payload.get("poem_1") or {}).get("text", "")
            p2 = (payload.get("poem_2") or {}).get("text", "")
            h1, h2 = _h("pw", p1), _h("pw", p2)
            winner = "tie" if h1 == h2 else ("1" if h1 > h2 else "2")
            data = {
                "winner": winner,
                "confidence": "medium",
                "evidence_1": p1.splitlines()[0] if p1.splitlines() else "",
                "evidence_2": p2.splitlines()[0] if p2.splitlines() else "",
                "rationale": "Mock 双盲成对比较：基于文本稳定哈希裁定，保证交换顺序完全对称。",
                "mock": True,
            }
        else:
            data = {"error": f"mock 未支持 kind={kind}"}
        content = json.dumps(data, ensure_ascii=False)
        usage = {
            "prompt_tokens": max(1, math.ceil(len(system + user) / 1.2)),
            "completion_tokens": max(1, math.ceil(len(content) / 1.2)),
        }
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return {
            "content": content,
            "usage": usage,
            "request_settings": {
                "max_tokens": max_tokens, "response_format": "json_object",
                "thinking": thinking or "service_default",
                "temperature": temperature if temperature is not None else "service_default",
                "mock": True,
            },
        }

    def _prompt_payload(self, payload, seed):
        angle = payload.get("focus") or _pick(PROMPT_ANGLES, seed)
        index = int(payload.get("candidate_index") or 0)
        variants = [
            "每一行都围绕单一警句核心推进，写完核心震动即收，绝不横生枝节。",
            "用‘X是Y’的诗性定义与轻巧拟人替换平实说明，让日常物件突然开口说话。",
            "保持短诗紧凑呼吸，少用解释性连词，以利落断行托出轻微的幽默反转。",
            "允许将眼前景物与书写、阅读或白日梦轻轻互喻，点到为止而不卖弄术语。",
            "末尾留一记轻巧回甘的余韵落点，在温热诚挚的底色里悄然收住。",
        ]
        chosen = variants[(seed + index) % len(variants)]
        prompt = (
            "现代短诗风格指令（篇幅与分节服从题目要求）：\n"
            f"1. {angle}\n"
            "2. 从题目日常微物直接起跳，在中段完成一次轻盈反常识的尺度跃迁或视角翻转。\n"
            "3. 词域清澈透明，避开沉重苦大仇深词与甜腻套话，保留温柔诚挚的生活温度。\n"
            "4. 多用凝练判断句与动词拟物，删去因为、所以等散文过渡，断行干脆利落。\n"
            f"5. {chosen}\n"
            "6. 不复述既有作品的专有名物或成句，只迁移警句机锋与轻盈奇想机制。\n"
        )
        return {
            "prompt": prompt,
            "design_notes": "Mock 候选：由固定规则拼装，仅用于流程测试，不代表真实模型分析。",
            "covered_dimensions": list(STYLE_DIMENSIONS[:6]),
            "mock": True,
        }

    def _poem_payload(self, payload, seed):
        topic = str(payload.get("topic") or "无题")
        min_lines = int(payload.get("min_lines") or 2)
        max_lines = int(payload.get("max_lines") or 12)
        line_count = max(min_lines, min(max_lines, 6 + (seed % 5)))
        chosen = [f"{topic}是一枚还没寄出的短句"]
        for i in range(1, line_count):
            line = _pick(POEM_LINES, seed, i * 3)
            if line in chosen:
                line = _pick(POEM_LINES, seed, i * 3 + 1)
            chosen.append(line)
        # Keep 1 or 2 compact stanzas strictly within [2, 12] lines and <=3 stanzas.
        if line_count >= 6 and (seed % 2 == 0):
            split_at = line_count // 2
            lines = chosen[:split_at] + [""] + chosen[split_at:]
        else:
            lines = chosen
        title = f"{topic}（模拟短诗）"
        return {"title": title, "lines": lines, "mock": True}

    def _judge_payload(self, payload, seed, dims_list=JUDGE_DIMENSIONS):
        poem = payload.get("generated_poem") or {}
        lines = [line for line in (poem.get("lines") or []) if line.strip()]
        evidence = lines[:2] or ["（无正文）"]
        dims = {}
        base = 3.2 + (seed % 12) / 10.0
        for i, name in enumerate(dims_list):
            offset = ((seed >> (i * 3)) % 7) / 10.0 - 0.3
            floor = 3.0 if name in ("topic_adherence", "originality", "literary_quality") else 1.5
            score = max(floor, min(5.0, round(base + offset, 1)))
            dims[name] = {
                "score": score,
                "evidence": evidence[:1] + ([_pick(lines, seed, i + 2)] if lines else []),
                "rationale": f"Mock 评审：依据给定短诗对 {name} 做固定规则打分，不能作为真实评价。",
                "uncertainty": "high",
            }
        return {
            "dimensions": dims,
            "overall_notes": "Mock 评审输出，仅用于验证评价、选择和报告流程；不是研究数据。",
            "confidence": "high_uncertainty_mock",
            "mock": True,
        }

    def _analysis_payload(self, payload, seed):
        refs = payload.get("reference_poems") or []
        generated = payload.get("generated_poems") or []
        gen_line = ""
        if generated:
            lines = [x for x in (generated[0].get("lines") or generated[0].get("text", "").splitlines()) if x.strip()]
            gen_line = lines[0] if lines else ""
        ref_line = (refs[0].get("text") or "").splitlines()[0] if refs else ""
        return {
            "reproduced": [{
                "feature": "短制凝练与日常物象起跳",
                "generated_evidence": gen_line,
                "reference_evidence": ref_line,
                "claim_type": "observation",
                "confidence": "medium",
            }],
            "missing": [{
                "feature": "警句反转与轻盈元诗跃迁仍可更锐利",
                "generated_evidence": gen_line,
                "reference_evidence": ref_line,
                "claim_type": "interpretation",
                "confidence": "low",
            }],
            "extraneous": [{
                "feature": "局部收束略显常规",
                "generated_evidence": gen_line,
                "claim_type": "observation",
                "confidence": "medium",
            }],
            "prompt_issues": [{
                "quote": "保留温柔诚挚的生活温度",
                "issue_type": "vague",
                "explanation": "Mock 分析：可进一步说明如何通过日常细节的轻巧反差托出温度。",
                "claim_type": "interpretation",
            }],
            "topic_overreliance": {
                "assessment": "Mock 分析无法判断真实题材依赖。",
                "evidence": gen_line,
                "claim_type": "interpretation",
            },
            "summary": "Mock 差异分析：仅验证字段与流程，不是对真实短诗的判断。",
            "actionable_suggestions": [
                "强化日常细节向奇趣或元诗概念的瞬间跃迁。",
                "把末行收束打磨成轻巧点睛而不说教的余韵。",
            ],
            "mock": True,
        }

    def _mutation_payload(self, payload, seed):
        parent = str(payload.get("parent_prompt") or "").strip()
        mode = payload.get("mutation_mode") or "guided"
        if mode == "clause_dropout":
            lines = [ln for ln in parent.splitlines() if ln.strip()]
            # Drop the last numbered item or collapse to a compact 4-clause variant (< parent len when long).
            kept = []
            dropped = None
            for ln in lines:
                if re.match(r"^(?:5|6)\.", ln.strip()) and dropped is None:
                    dropped = ln.strip()
                    continue
                kept.append(ln)
            prompt = "\n".join(kept).strip()
            if prompt == parent or len(prompt) < 130:
                prompt = (
                    "极简现代短诗指令（篇幅服从题目要求）：\n"
                    "1. 从题目日常物象或小动作起跳，不铺陈背景，不套固定首行公式。\n"
                    "2. 只用一次清澈而反常识的奇想完成跃迁，删去解释连词。\n"
                    "3. 短行紧凑、行末不用句号，行内可凭逗号轻顿。\n"
                    f"4. 结尾以机智自嘲或轻盈留白自然收住（裁剪变体 {seed % 9 + 1}），不固定套用单一暖光意象。"
                )
            return {
                "prompt": prompt,
                "changes": [{
                    "op": "delete",
                    "target": dropped or "冗余收尾与微操条款",
                    "reason": "Mock 减法裁剪：删去易诱导模板化的尾部限制，腾出开放表达空间。",
                }],
                "preserved": ["短制凝练与日常奇想跃迁核心"],
                "summary": "Mock 减法变异：精简条款以降低跨题套路化。",
                "mock": True,
            }
        if mode == "disruptive_reframe":
            lens_name = ((payload.get("hyper_lens") or {}).get("name") or "reframe").strip()
            tag = (seed % 97) + 1
            prompt = (
                f"短诗探索重构指令（{lens_name} #{tag}，篇幅服从题目）：\n"
                "1. 直接把读者拉进日常细部与感官瞬间，不用说教铺垫，也不固定句首模板。\n"
                "2. 让一个轻巧的物理错位或反常识判断贯穿全诗，少用明喻连缀。\n"
                "3. 句法简省透明、断行利落且行末无句号，把因果交还给意象间的跳接。\n"
                "4. 收束可悬停、机智反转或留出淡淡生活余味，不写死任何固定结尾意象。"
            )
            return {
                "prompt": prompt,
                "changes": [{
                    "op": "reframe",
                    "target": "父代整体表达骨架",
                    "reason": f"Mock 超变异重构（{lens_name}）：以高温度开启非同质写作生态位。",
                }],
                "preserved": ["现代日常短制与轻盈奇想基因"],
                "summary": f"Mock 破坏性重构：切换为 {lens_name} 新骨架。",
                "mock": True,
            }
        replacements = [
            "5. 末行用轻巧反讽或带余温的奇想点睛收束，绝不写道理总结。",
            "5. 在短诗后半拍完成一次日常物件与生活细节的轻盈错位反转。",
            "5. 删掉直白形容词，改用清澈而略带童心的拟人动作或留白收尾。",
            "5. 保持单一警句诗核贯通到底，让最轻的一笔落在最出奇的收束点。",
        ]
        chosen = replacements[seed % len(replacements)]
        if re.search(r"^5\..*$", parent, flags=re.MULTILINE):
            prompt = re.sub(r"^5\..*$", chosen, parent, count=1, flags=re.MULTILINE)
            if prompt == parent:
                prompt = parent + "\n7. 保持短制精炼，绝不以散文解释句拖长篇幅。"
        else:
            prompt = parent + "\n" + chosen
        return {
            "prompt": prompt,
            "changes": [{
                "op": "replace",
                "target": "第5条警句反转与收束原则",
                "reason": "Mock 变异依据差异分析优化奇趣跃迁与点睛收尾。",
            }],
            "preserved": ["保留短制凝练与轻盈词域要求"],
            "summary": "Mock 变异：替换第5条规则以验证演化流程。",
            "mock": True,
        }

    def _crossover_payload(self, payload, seed):
        prompt = (
            "现代短诗融合风格指令（篇幅与分节服从题目要求）：\n"
            "1. 紧扣日常微物起跳，全诗围绕唯一警句诗核凝练展开，不做平铺描写。\n"
            "2. 善用反常识奇趣拟人或元诗互喻，在中后段制造轻盈灵动的视角翻转。\n"
            "3. 词域清澈鲜活、少用解释性连词，优先用‘X是Y’诗性等式建构张力。\n"
            "4. 断行干脆紧凑，以短制留白承载呼吸，剔除散文式铺陈。\n"
            f"5. 末行在真诚微暖底色中轻巧点睛收住（变体 {seed % 7 + 1}），不作说教总结。\n"
        )
        return {
            "prompt": prompt,
            "from_parent_a": ["警句诗核与日常奇想跃迁"],
            "from_parent_b": ["轻盈词域与短制点睛收束"],
            "resolved_conflicts": ["合并了重复的短诗压缩条款"],
            "summary": "Mock 重组：融合双亲警句跃迁与轻盈收束优势。",
            "mock": True,
        }


def make_mock_llm(config, run_dir, seed=None):
    seed = config["experiment"]["seed"] if seed is None else seed
    client = MockVFSEV2LLM(seed)
    budget = Budget(
        config["budget"]["max_api_calls"],
        config["budget"]["max_total_tokens"],
        config["budget"].get("price_per_million_input"),
        config["budget"].get("price_per_million_output"),
    )
    cache = LLMCache(run_dir / "cache.jsonl")
    ledger = JsonlLedger(run_dir / "ledger.jsonl")
    llm = LLM(
        client,
        budget,
        cache,
        ledger,
        max_parse_retries=config["budget"]["max_parse_retries"],
        request_timeout=config["budget"]["request_timeout"],
    )
    llm.same_model_as_generator = True
    return llm
