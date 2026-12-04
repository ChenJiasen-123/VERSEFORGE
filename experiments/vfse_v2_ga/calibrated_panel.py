"""Restore the best human-calibrated aesthetic, with titles and grounded quotes.

The frozen prompts precede the Gen8 daylight/zoom edits. Scores retain their
original meanings; general literary polish cannot substitute for core insight.
"""
import json
from pathlib import Path

from .corpus import anonymous_references
from .discovery_judge import quote_in_source
from .validation import validate_panel_v2_craft, validate_panel_v2_substance
from .calibrated_panel_id_evidence import (
    EVIDENCE_CONTRACT, attach_candidate_evidence, bind_id_evidence, validate_id_evidence,
)
from .judge_preference_examples import (
    PREFERENCE_CONTEXT, PREFERENCE_CONTRACT, select_examples, validate_comparison,
)

PROMPTS = json.loads((Path(__file__).with_name("calibrated_panel_prompts.json")).read_text(encoding="utf-8"))
PAIRWISE_SYSTEM = PROMPTS["PAIRWISE_JUDGE_SYSTEM_V7"]


def preference_examples(config, selection, poem, additional_exclusions=()):
    if not config["evaluation"].get("use_preference_examples", False):
        return []
    anchors = json.loads((Path(__file__).parent / "judge_v3_lab/calibration_anchors.json").read_text(encoding="utf-8"))
    return select_examples(anchors, poem,
        [*selection.get("excluded_anchor_texts", []), *additional_exclusions])


def prepare_pairwise(config, selection, payload):
    examples = preference_examples(config, selection, payload["poem_1"], [payload["poem_2"]["text"]])
    if examples:
        return {**payload, "user_preference_examples": examples}, (config.get("classical_panel_prompts") or {}).get("PAIRWISE_JUDGE_SYSTEM_V7", PAIRWISE_SYSTEM) + "\n" + PREFERENCE_CONTEXT
    return payload, (config.get("classical_panel_prompts") or {}).get("PAIRWISE_JUDGE_SYSTEM_V7", PAIRWISE_SYSTEM)


def validate_grounded(value, validator, poem):
    issues = validator(value)
    if not isinstance(value, dict) or not isinstance(value.get("dimensions"), dict):
        return issues
    source = (poem.get("title") or "") + "\n" + poem.get("text", "")
    for name, item in value["dimensions"].items():
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence")
        if isinstance(evidence, list) and any(not quote_in_source(q, source) for q in evidence):
            issues.append(f"{name}引文不在待评诗中")
    return issues


def judge_calibrated(llm, config, selection, topic, poem, kind="references", cache_variant=None, *, extra_validator=None):
    ev = config["evaluation"]
    references = [r for r in selection[kind] if r["text"].strip() != poem.get("text", "").strip()]
    payload = dict(reference_poems=anonymous_references(references, include_title=True),
                   task={"topic": topic["topic"], "requirements": topic.get("requirements", "")},
                   generated_poem={"title": poem.get("title"), "text": poem.get("text", ""),
                                   "lines": poem.get("text", "").splitlines()})
    if config.get("classical_context") is not None:
        payload["tool_observations"] = config["classical_context"]
    use_ids = ev.get("evidence_format", "quotes") == "line_ids"
    if use_ids:
        payload = attach_candidate_evidence(payload, poem.get("title") or "", poem.get("text", ""))
    examples = preference_examples(config, selection, poem)
    if examples:
        payload["user_preference_examples"] = examples
    results, meta = {}, {}
    for label, key, validator in (("substance", "PANEL_V2_SUBSTANCE_SYSTEM", validate_panel_v2_substance),
                                   ("craft", "PANEL_V2_CRAFT_SYSTEM", validate_panel_v2_craft)):
        data = {**payload, "kind": f"vfse_v2_judge_{label}"}
        def validate(value, v=validator):
            issues = (validate_id_evidence(value, v, payload["candidate_evidence_spans"])
                      if use_ids else validate_grounded(value, v, poem))
            if examples:
                issues += validate_comparison(value, examples)
            if extra_validator is not None:
                issues += extra_validator(value, poem)
            return issues
        system = (config.get("classical_panel_prompts") or PROMPTS)[key]
        if examples:
            system += "\n" + PREFERENCE_CONTRACT
        if use_ids:
            system += "\n" + EVIDENCE_CONTRACT
        result, meta[label] = llm.call_json(
            purpose=f"calibrated_panel_{label}", system=system,
            user=json.dumps(data, ensure_ascii=False), max_tokens=ev["judge_max_tokens"],
            temperature=ev["judge_temperature"], thinking=ev.get("judge_thinking"),
            validator=validate,
            cache_variant=f"{cache_variant}:{ev['rubric_version']}:{label}",
        )
        results[label] = bind_id_evidence(result, validator, payload["candidate_evidence_spans"]) if use_ids else result
    return {"dimensions": {**results["substance"]["dimensions"], **results["craft"]["dimensions"]},
            "clarity_depth_gap_flag": results["substance"]["clarity_depth_gap_flag"],
            "overall_notes": " | ".join(f"[{k}] {r['overall_notes']}" for k, r in results.items()),
            "confidence": results["substance"].get("confidence", "medium"),
            "reading": {k: {"判断": r["overall_notes"],
                             **({"偏好对照": r["preference_comparison"]} if examples else {})}
                        for k, r in results.items()},
            "split_raw": results}, meta
