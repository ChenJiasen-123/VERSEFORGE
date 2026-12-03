"""Reproducible judge-only calibration; never generates poems or starts evolution."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import statistics

from .config import load_config
from .corpus import load_selection
from .discovery_judge import VERSION, rubric_hash
from .evaluator import _per_poem_fitness, judge_poem
from .panel_lab.calibrate_with_human import spearman
from experiments.reverse_prompt_engineering.llm import make_live_llms, restore_budget_from_ledger

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).resolve().parent
LAB = BASE / "judge_v3_lab"
CONFIG = BASE / "config_judge_v3.yaml"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def judge_signature(config):
    corpus = config.get("corpus") or {}
    path = Path(corpus.get("path", ""))
    if not path.is_absolute():
        path = ROOT / path
    return digest({
        "evaluation": {k: v for k, v in config["evaluation"].items() if k != "acceptance_path"},
        "corpus": corpus,
        "corpus_sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
    })


def build():
    """Freeze the diagnostic cases and success criteria BEFORE live judging."""
    path = LAB / "dataset.json"
    if path.exists():
        return read(path)
    labels = read(BASE / "panel_lab/human_labels.json")
    pack = read(BASE / "panel_lab/blind_pack.json")
    corpus = [json.loads(s) for s in (BASE / "data/corpus.jsonl").read_text(encoding="utf-8").splitlines() if s]
    cases, by_text = [], {}

    def add(title, text, topic, group, **extra):
        h = digest(text.strip())
        if h in by_text:
            by_text[h].update(extra)
            return by_text[h]["id"]
        case = dict(id=f"J{len(cases)+1:03d}", title=title, text=text, topic=topic, group=group, **extra)
        cases.append(case)
        by_text[h] = case
        return case["id"]

    for p in pack["poems"]:
        rating = labels["poem_ratings"][p["blind_id"]]
        add(p["title"], p["text"], p["topic"], "human_calibration",
            old_blind_id=p["blind_id"], human_score=rating.get("overall_score"),
            human_note=rating.get("note", ""))
    originals = {}
    for p in corpus:
        case_id = add(p["title"], p["text"], p["title"], "original_diagnostic", poem_id=p["poem_id"])
        originals[p["poem_id"]] = case_id
    for filename in ("gen8_luminous_preview.json", "gen8_zoom_preview.json"):
        for row in read(BASE / "panel_lab" / filename)["evaluations"]:
            g = row["generation"]
            add(g["title"], g["text"], row["topic"], "gen8_diagnostic", source_file=filename,
                old_style=row["components"]["style_score"])

    # Authored interventions: diagnostic expectations, NOT new human ground truth.
    mutations = {
        "vfse2-p073": ("实际上是，麦田\n包裹着草原", "实际上是，星空\n包裹着回声", "破坏来源对应"),
        "vfse2-p071": ("也窥视你", "也祝福你", "削弱双义张力"),
        "vfse2-p039": (None, "\n所以要珍惜缘分\n勇敢去爱\n让每一个明天都充满阳光", "追加通用说教"),
        "vfse2-p045": (None, "\n于是整个世界都亮了\n每一个明天都有希望", "追加可替换升华"),
        "vfse2-p107": ("我是摇摇欲坠的岛屿", "整个世界充满了希望", "替换具体情感后果"),
        "vfse2-p130": ("一条河流\n便站立起来\n开始抖落\n所有的鱼", "整个世界\n便明亮起来\n开始拥抱\n所有的希望", "破坏连续动作关系"),
    }
    pairs = []
    lookup = {p["poem_id"]: p for p in corpus}
    for pid, (old, new, intervention) in mutations.items():
        p = lookup[pid]
        if old is not None and old not in p["text"]:
            raise ValueError(f"Intervention target missing: {pid}")
        text = p["text"] + new if old is None else p["text"].replace(old, new)
        changed = add(p["title"], text, p["title"], "controlled_intervention", family=pid)
        pairs.append(dict(original=originals[pid], changed=changed, intervention=intervention))
    spec = dict(version=VERSION, cases=cases, controlled_pairs=pairs,
                source_hashes={n: digest(read(BASE / "panel_lab" / n)) for n in
                               ("human_labels.json", "blind_pack.json", "gen8_luminous_preview.json", "gen8_zoom_preview.json")},
                criteria={"human_spearman_min": 0.50, "human_high_low_auc_min": 0.90,
                          "controlled_pair_success_min": 5, "max_gen8_quality_ge4": 3,
                          "max_human_low_quality_ge4": 2, "order_consistency_min": 0.80,
                          "fresh_human_pair_agreement_min": 0.80},
                limitations=["旧人工标注用于校准，相关性是样本内诊断。", "原诗和Gen8比较不是同题创作比赛。",
                             "受控破坏的预期由方案作者指定，不冒充用户偏好；其中双义改写允许争议。",
                             "这些材料已被开发者读过；最终验收依赖用户新的盲检。"])
    spec["dataset_hash"] = digest(spec)
    write(path, spec)
    return spec


def score(limit=None, workers=4, labelled_only=False):
    data = build()
    config = load_config(CONFIG)
    selection = load_selection(config, ROOT)
    _, llm, _ = make_live_llms(config, LAB / "live", project_root=ROOT)
    restore_budget_from_ledger(llm.budget, LAB / "live/ledger.jsonl")
    candidates = data["cases"]
    if labelled_only:
        candidates = [c for c in candidates if isinstance(c.get("human_score"), (int, float))]
    if limit:
        # Include both positive/negative human labels and Gen8 in the first pilot.
        candidates = [x for x in candidates if x.get("human_score") in (1, 5)][:4] + [x for x in candidates if x["group"] == "gen8_diagnostic"][:4]
        candidates = candidates[:limit]
    current_hash = rubric_hash()

    def one(case):
        out = LAB / "scores" / f"{case['id']}.json"
        if out.exists():
            previous = read(out)
            if previous.get("rubric_hash") == current_hash and previous.get("judge_signature") == judge_signature(config):
                return case["id"], "existing"
        # Target labels/provenance stay hidden. Other human-rated examples, when enabled,
        # are development anchors, not independent validation labels.
        local_selection = {**selection, "references": [r for r in selection["references"]
            if r["poem_id"] != case.get("family") and r["text"].strip() != case["text"].strip()],
            "excluded_anchor_texts": [c["text"] for c in data["cases"]
                                      if case.get("family") and c.get("poem_id") == case["family"]]}
        poem = {"title": case["title"], "text": case["text"], "lines": case["text"].splitlines()}
        topic = {"topic": case["topic"], "requirements": "现代短诗。评估标题与正文组成的完整作品。"}
        judge, meta = judge_poem(llm, config, local_selection, topic, poem, cache_variant=case["id"])
        components = _per_poem_fitness(config, {"score": 0}, judge, True, {"copy_flag": False})
        result = {"case_id": case["id"], "rubric_hash": current_hash, "judge_signature": judge_signature(config),
                  "judge": judge, "meta": meta, "components": components,
                  "quality": components["judge_style_score"]/20 if config["evaluation"]["judge_mode"] == "calibrated_v2" else judge["dimensions"]["literary_quality"]["score"],
                  "literary_quality_raw": judge["dimensions"]["literary_quality"]["score"],
                  "score_kind": "user_preference_composite" if config["evaluation"]["judge_mode"] == "calibrated_v2" else "literary_quality",
                  "discovery": judge["dimensions"].get("discovery_validity", judge["dimensions"].get("original_macro_insight"))["score"]}
        write(out, result)
        return case["id"], result["quality"]

    errors = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, c): c["id"] for c in candidates}
        for f in as_completed(futures):
            try:
                print("SCORED", *f.result(), flush=True)
            except Exception as exc:
                errors.append({"id": futures[f], "error": str(exc)})
                print("ERROR", futures[f], type(exc).__name__, str(exc)[:150], flush=True)
    write(LAB / "live/budget.json", llm.budget.summary())
    write(LAB / "live/errors.json", errors)
    print("BUDGET", json.dumps(llm.budget.summary()), flush=True)
    return not errors


def auc(high, low):
    return round(sum((a > b) + .5 * (a == b) for a in high for b in low) / (len(high) * len(low)), 4) if high and low else None


def pairwise(workers=4):
    """Check a frozen, hidden review pack in both orders without exposing source labels."""
    from .discovery_judge import PAIRWISE_SYSTEM
    from .corpus import anonymous_references
    from .judge_v3_review import build_review
    from .validation import validate_pairwise_judge
    key = build_review()
    config = load_config(CONFIG)
    if config["evaluation"]["judge_mode"] == "calibrated_v2":
        from .calibrated_panel import PAIRWISE_SYSTEM
    selection = load_selection(config, ROOT)
    _, llm, _ = make_live_llms(config, LAB / "live", project_root=ROOT)
    restore_budget_from_ledger(llm.budget, LAB / "live/ledger.jsonl")
    samples = {p["id"]: p for p in key["public"]["samples"]}
    from .codex_critic import critic_transport
    if config["evaluation"]["judge_mode"] != "calibrated_v2":
        llm = critic_transport(llm, config)
    cases = {c["id"]: c for c in build()["cases"]}
    rh = rubric_hash()

    def one(pair):
        output = LAB / "pairwise" / f"{pair['id']}.json"
        if output.exists():
            previous = read(output)
            if previous.get("rubric_hash") == rh and previous.get("judge_signature") == judge_signature(config):
                return previous
        a, b = samples[pair["left"]], samples[pair["right"]]
        families = {cases[key["aliases"][s["id"]]].get("family") for s in (a, b)}
        families.discard(None)
        refs = [r for r in selection["references"] if r["text"].strip() not in (a["text"].strip(), b["text"].strip()) and r["poem_id"] not in families]
        votes, reasons = [], []
        for direction, first, second in (("AB", a, b), ("BA", b, a)):
            payload = {"reference_poems": anonymous_references(refs, include_title=True),
                       "poem_1": {k: first[k] for k in ("title", "text", "topic")},
                       "poem_2": {k: second[k] for k in ("title", "text", "topic")}}
            system = PAIRWISE_SYSTEM
            anchor_path = LAB / "calibration_anchors.json"
            if config["evaluation"]["judge_mode"] == "calibrated_v2":
                from .calibrated_panel import prepare_pairwise
                excluded = [c["text"] for c in cases.values() if c.get("poem_id") in families]
                payload, system = prepare_pairwise(config, {"excluded_anchor_texts": excluded}, payload)
            elif anchor_path.exists():
                payload["preference_anchors"] = [a for a in read(anchor_path) if a["title"] not in (first["title"], second["title"]) and a["text"].strip() not in (first["text"].strip(), second["text"].strip())]
            def validate_pair(data):
                issues = validate_pairwise_judge(data)
                if not isinstance(data, dict):
                    return issues
                for n, sample in ((1, first), (2, second)):
                    quote = data.get(f"evidence_{n}")
                    normalized = quote.replace("\\n", "\n") if isinstance(quote, str) else ""
                    if not normalized or normalized not in sample["title"] + "\n" + sample["text"]:
                        issues.append(f"evidence_{n}不在该首诗中")
                return issues
            data, _ = llm.call_json(purpose="discovery_pairwise", system=system,
                user=json.dumps(payload, ensure_ascii=False), max_tokens=config["evaluation"]["judge_max_tokens"], temperature=0,
                thinking=config["evaluation"].get("judge_thinking"), validator=validate_pair,
                cache_variant=f"{key['review_hash']}:{pair['id']}:{direction}:{VERSION}")
            winner = data["winner"]
            mapped = "tie" if winner == "tie" else ("left" if (winner == "1") == (direction == "AB") else "right")
            votes.append(mapped)
            reasons.append(data["rationale"])
        row = dict(id=pair["id"], rubric_hash=rh, judge_signature=judge_signature(config),
                   ab= votes[0], ba=votes[1], consistent=votes[0] == votes[1],
                   winner=votes[0] if votes[0] == votes[1] else "tie", rationale=" / ".join(reasons))
        write(output, row)
        print("PAIR", row["id"], row["winner"], "consistent", row["consistent"], flush=True)
        return row
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(one, key["public"]["pairs"]))
    output = dict(rubric_hash=rh, judge_signature=judge_signature(config), review_hash=key["review_hash"],
                  pairs=rows, order_consistency=sum(r["consistent"] for r in rows)/len(rows))
    write(LAB / "pairwise.json", output)
    write(LAB / "live/budget.json", llm.budget.summary())
    return output


def report():
    data = build()
    config = load_config(CONFIG)
    results = {}
    for c in data["cases"]:
        path = LAB / "scores" / f"{c['id']}.json"
        if path.exists():
            r = read(path)
            if r.get("rubric_hash") == rubric_hash() and r.get("judge_signature") == judge_signature(config):
                results[c["id"]] = r
    matched = [(c, results[c["id"]]) for c in data["cases"] if c["id"] in results]
    human = [(c, r) for c, r in matched if isinstance(c.get("human_score"), (int, float))]
    high = [r["quality"] for c, r in human if c["human_score"] >= 4]
    low = [r["quality"] for c, r in human if c["human_score"] <= 2]
    controlled = [{**p, "quality_delta": round(results[p["original"]]["quality"]-results[p["changed"]]["quality"], 3)}
                  for p in data["controlled_pairs"] if p["original"] in results and p["changed"] in results]
    metrics = {"coverage": len(matched), "total": len(data["cases"]),
               "human_spearman": spearman([c["human_score"] for c, _ in human], [r["quality"] for _, r in human]),
               "human_high_low_auc": auc(high, low),
               "controlled_success": sum(p["quality_delta"] > 0 for p in controlled),
               "controlled_count": len(controlled),
               "gen8_quality_ge4": sum(r["quality"] >= 4 for c, r in matched if c["group"] == "gen8_diagnostic"),
               "human_low_quality_ge4": sum(x >= 4 for x in low)}
    groups = {}
    for c, r in matched:
        groups.setdefault(c["group"], []).append(r["quality"])
    metrics["group_quality_means"] = {g: round(statistics.mean(v), 3) for g, v in groups.items()}
    disagreements = sorted([
        {"case_id": c["id"], "title": c["title"], "human_score": c["human_score"],
         "judge_score": r["quality"], "difference": round(r["quality"]-c["human_score"], 3),
         "human_note": c.get("human_note", ""), "judge_notes": r["judge"]["overall_notes"]}
        for c, r in human if abs(r["quality"]-c["human_score"]) >= 1.5
    ], key=lambda x: abs(x["difference"]), reverse=True)
    criteria = data["criteria"]
    checks = {"complete": metrics["coverage"] == metrics["total"],
              "human_rank_alignment": (metrics["human_spearman"] or -1) >= criteria["human_spearman_min"],
              "human_high_low_separation": (metrics["human_high_low_auc"] or 0) >= criteria["human_high_low_auc_min"],
              "controlled_degradation": metrics["controlled_success"] >= criteria["controlled_pair_success_min"],
              "gen8_not_inflated": metrics["gen8_quality_ge4"] <= criteria["max_gen8_quality_ge4"],
              "human_low_not_inflated": metrics["human_low_quality_ge4"] <= criteria["max_human_low_quality_ge4"]}
    pw_path = LAB / "pairwise.json"
    pw = read(pw_path) if pw_path.exists() else {}
    metrics["order_consistency"] = pw.get("order_consistency")
    checks["pairwise_order_consistency"] = pw.get("rubric_hash") == rubric_hash() and pw.get("judge_signature") == judge_signature(config) and (pw.get("order_consistency") or 0) >= criteria["order_consistency_min"]
    result = dict(rubric_hash=rubric_hash(), judge_signature=judge_signature(config), dataset_hash=data["dataset_hash"],
                  metrics=metrics, checks=checks, diagnostic_passed=all(checks.values()),
                  controlled_pairs=controlled, limitations=data["limitations"], human_accepted=False)
    result["evaluation_score_kind"] = "user_preference_composite; same score used by GA selection" if config["evaluation"]["judge_mode"] == "calibrated_v2" else "literary_quality"
    result["old_label_disagreements"] = disagreements
    baseline_path = BASE / "panel_lab/panel_v2_calibration.json"
    if baseline_path.exists():
        baseline = {x["blind_id"]: x for x in read(baseline_path)["poems"]}
        common = [(c, r, baseline[c["old_blind_id"]]) for c, r in human
                  if c.get("old_blind_id") in baseline]
        if all(c["human_score"] == b["human_score"] and c["title"] == b["title"] for c, _, b in common):
            ai = [(c, r, b) for c, r, b in common if b.get("source_group") != "Human_Corpus"]
            result["same_sample_baselines"] = {
                "all_cases_n": len(common),
                "previous_panel_v2_spearman": spearman([c["human_score"] for c, _, _ in common], [b["panel_v2_score"] for _, _, b in common]),
                "new_quality_spearman": spearman([c["human_score"] for c, _, _ in common], [r["quality"] for _, r, _ in common]),
                "ai_cases_n": len(ai),
                "previous_panel_v2_ai_spearman": spearman([c["human_score"] for c, _, _ in ai], [b["panel_v2_score"] for _, _, b in ai]),
                "previous_style_ai_spearman": spearman([c["human_score"] for c, _, _ in ai], [b["old_style_score"] for _, _, b in ai]),
                "new_quality_ai_spearman": spearman([c["human_score"] for c, _, _ in ai], [r["quality"] for _, r, _ in ai]),
                "note": "同一批人工偏好标签上的校准比较；旧版风格综合分与新版质量分定义不同，不是独立样本外结论。",
            }
    write(LAB / "report.json", result)
    rows = ["# 新版评委实测报告", "", "此报告不代表人工验收通过。", "", "```json", json.dumps(result, ensure_ascii=False, indent=2), "```", "", "## 逐首证据"]
    for c, r in matched:
        rows += [f"\n### {c['id']}《{c['title']}》", f"组别：{c['group']}；人工旧评分：{c.get('human_score', '无')}；新版质量：{r['quality']}/5", c["text"], r["judge"]["overall_notes"]]
    (LAB / "report.md").write_text("\n\n".join(rows), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "pilot", "human24", "score", "pairwise", "report"))
    args = parser.parse_args()
    if args.action == "build":
        print(json.dumps({k: v for k, v in build().items() if k != "cases"}, ensure_ascii=False, indent=2))
    elif args.action in ("pilot", "human24", "score"):
        if not score(limit=8 if args.action == "pilot" else None, labelled_only=args.action == "human24"):
            raise SystemExit(1)
        report()
    elif args.action == "pairwise":
        pairwise()
        report()
    else:
        report()


if __name__ == "__main__":
    main()
