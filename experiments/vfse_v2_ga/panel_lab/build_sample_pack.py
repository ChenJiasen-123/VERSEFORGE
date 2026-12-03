"""Build a strictly blind 24-poem evaluation pack + 10 blind pairs for panel exploration.

Usage:
    python experiments/vfse_v2_ga/panel_lab/build_sample_pack.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.vfse_v2_ga.audit_corpus import extended_profile
from experiments.vfse_v2_ga.metrics import BAND_WEIGHTS, style_similarity

BASE_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga"
PANEL_DIR = BASE_DIR / "panel_lab"
SEED = 20261202


def _load_corpus_map() -> dict[str, dict]:
    rows = [
        json.loads(line)
        for line in (BASE_DIR / "data" / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {row["poem_id"]: row for row in rows}


def _load_benchmark(run_id: str) -> dict:
    path = BASE_DIR / "runs" / run_id / "benchmark" / "benchmark.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _find_eval(bench: dict, group: str, topic_id: str, repetition: int) -> dict:
    for ev in bench["groups"][group]["evaluations"]:
        if ev["topic_id"] == topic_id and int(ev["repetition"]) == repetition:
            return ev
    raise KeyError(f"Missing evaluation group={group} topic_id={topic_id} rep={repetition}")


def _extract_det(text: str, ref_texts: list[str]) -> tuple[dict, dict]:
    prof = extended_profile(text)
    sim = style_similarity(text, ref_texts)
    features = {k: round(float(prof[k]), 6) for k in BAND_WEIGHTS if k in prof}
    for extra in (
        "line_end_period_rate",
        "long_line_rate",
        "abstract_per_100",
        "connective_per_100",
        "mid_line_space_rate",
        "simile_stanza_rate",
        "tame_putdown_flag",
        "median_line_length",
        "mean_line_length",
    ):
        if extra in prof:
            features[extra] = round(float(prof[extra]), 6)
    return features, {
        "det_score": sim["score"],
        "band_score": sim["corpus_band_score"],
        "tfidf_score": sim["tfidf_lexical_score"],
        "pairwise_score": sim["pairwise_profile_score"],
        "anti_slop_penalty": sim["anti_slop_penalty"],
        "anti_slop_flags": sim["anti_slop_flags"],
        "band_components": sim["band_components"],
    }


def build_pack() -> tuple[dict, dict]:
    rng = random.Random(SEED)
    corpus_map = _load_corpus_map()
    held_out_refs = [p["text"] for p in corpus_map.values() if p.get("split") == "held_out"]
    train_refs = [p["text"] for p in corpus_map.values() if p.get("split") != "held_out"]

    b6 = _load_benchmark("vfse-v2-gen6-dual-expand")
    b4 = _load_benchmark("vfse-v2-gen4-wit")
    b5 = _load_benchmark("vfse-v2-gen5-progression-expand")

    raw_items = []

    # 6 real human poems from corpus.jsonl (held_out split)
    human_specs = [
        ("vfse2-p072", "大地之诗（生活感）"),
        ("vfse2-p073", "包子（日常微物）"),
        ("vfse2-p074", "痛风（生活感）"),
        ("vfse2-p082", "纸上下雨（日常书写）"),
        ("vfse2-p146", "我不是我（存在/身份）"),
        ("vfse2-p049", "时间之河（时间/成长）"),
    ]
    for pid, pseudo_topic in human_specs:
        row = corpus_map[pid]
        # Leave-one-out against train_refs so human poems are scored fairly against disjoint refs.
        feat, det = _extract_det(row["text"], train_refs)
        raw_items.append({
            "slot_key": f"human:{pid}",
            "topic": pseudo_topic,
            "title": row["title"],
            "text": row["text"],
            "source_group": "Human_Corpus",
            "run_id": "corpus.jsonl",
            "original_id": pid,
            "split": row.get("split"),
            "old_det_score": det["det_score"],
            "old_det_summary": det,
            "old_det_features": feat,
            "old_anti_slop": det["anti_slop_flags"],
            "old_judge_dims": None,
            "old_judge_style_score": None,
            "old_style_score": None,
            "old_qual_score": None,
            "eligible": True,
        })

    # AI poems from Gen 6, Gen 4, Gen 5 benchmarks
    ai_specs = [
        # 6 Gen 6 Group C (3 abstract + 3 concrete)
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-01", 1),
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-02", 0),
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-02", 1),
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-03", 0),
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-04", 0),
        ("gen6_C", "vfse-v2-gen6-dual-expand", b6, "C", "test-04", 1),
        # 4 Gen 6 Group B (2 abstract + 2 concrete)
        ("gen6_B", "vfse-v2-gen6-dual-expand", b6, "B", "test-01", 0),
        ("gen6_B", "vfse-v2-gen6-dual-expand", b6, "B", "test-02", 0),
        ("gen6_B", "vfse-v2-gen6-dual-expand", b6, "B", "test-03", 0),
        ("gen6_B", "vfse-v2-gen6-dual-expand", b6, "B", "test-04", 0),
        # 4 Gen 6 Group A (2 abstract + 2 concrete)
        ("gen6_A", "vfse-v2-gen6-dual-expand", b6, "A", "test-01", 1),
        ("gen6_A", "vfse-v2-gen6-dual-expand", b6, "A", "test-02", 1),
        ("gen6_A", "vfse-v2-gen6-dual-expand", b6, "A", "test-03", 0),
        ("gen6_A", "vfse-v2-gen6-dual-expand", b6, "A", "test-04", 1),
        # 2 Gen 4 Group C (tight wit contrast)
        ("gen4_C", "vfse-v2-gen4-wit", b4, "C", "test-02", 0),
        ("gen4_C", "vfse-v2-gen4-wit", b4, "C", "test-01", 0),
        # 2 Gen 5 Group C (dark/bloated/telegraph failure contrast)
        ("gen5_C", "vfse-v2-gen5-progression-expand", b5, "C", "test-02", 0),
        ("gen5_C", "vfse-v2-gen5-progression-expand", b5, "C", "test-01", 0),
    ]
    for src_group, run_id, bench, grp, tid, rep in ai_specs:
        ev = _find_eval(bench, grp, tid, rep)
        gen = ev["generation"]
        comp = ev["components"]
        feat, det = _extract_det(gen["text"], held_out_refs)
        dims = {
            k: v["score"]
            for k, v in (ev.get("judge") or {}).get("dimensions", {}).items()
        }
        raw_items.append({
            "slot_key": f"{run_id}:{grp}:{tid}:rep{rep}",
            "topic": ev["topic"],
            "title": gen.get("title") or ev["topic"],
            "text": gen["text"],
            "source_group": src_group,
            "run_id": run_id,
            "original_id": f"{grp}-{tid}-rep{rep}",
            "split": "benchmark",
            "old_det_score": comp["deterministic_style_score"],
            "old_det_summary": det,
            "old_det_features": feat,
            "old_anti_slop": ev["deterministic"].get("anti_slop_flags", []),
            "old_judge_dims": dims,
            "old_judge_style_score": comp["judge_style_score"],
            "old_style_score": comp["style_score"],
            "old_qual_score": comp["literary_quality_score"],
            "eligible": comp["eligible"],
            "rubric_version": ev.get("rubric_version"),
        })

    assert len(raw_items) == 24, f"Expected 24 poems, got {len(raw_items)}"
    shuffled = list(raw_items)
    rng.shuffle(shuffled)

    blind_poems = []
    key_poems = {}
    slot_to_blind = {}
    for idx, item in enumerate(shuffled, 1):
        bid = f"P{idx:02d}"
        slot_to_blind[item["slot_key"]] = bid
        blind_poems.append({
            "blind_id": bid,
            "topic": item["topic"],
            "title": item["title"],
            "text": item["text"],
        })
        key_poems[bid] = {
            "blind_id": bid,
            **item,
        }

    pair_specs = [
        ("PAIR01", "思念", "vfse-v2-gen6-dual-expand:C:test-01:rep1", "vfse-v2-gen6-dual-expand:B:test-01:rep0"),
        ("PAIR02", "希望", "vfse-v2-gen6-dual-expand:C:test-02:rep0", "vfse-v2-gen6-dual-expand:B:test-02:rep0"),
        ("PAIR03", "半块橡皮", "vfse-v2-gen6-dual-expand:C:test-03:rep0", "vfse-v2-gen6-dual-expand:B:test-03:rep0"),
        ("PAIR04", "公交站台", "vfse-v2-gen6-dual-expand:C:test-04:rep0", "vfse-v2-gen6-dual-expand:B:test-04:rep0"),
        ("PAIR05", "希望", "vfse-v2-gen6-dual-expand:C:test-02:rep1", "vfse-v2-gen6-dual-expand:A:test-02:rep1"),
        ("PAIR06", "公交站台", "vfse-v2-gen6-dual-expand:C:test-04:rep1", "vfse-v2-gen6-dual-expand:A:test-04:rep1"),
        ("PAIR07", "半块橡皮", "vfse-v2-gen4-wit:C:test-02:rep0", "vfse-v2-gen5-progression-expand:C:test-02:rep0"),
        ("PAIR08", "公交站台", "vfse-v2-gen4-wit:C:test-01:rep0", "vfse-v2-gen5-progression-expand:C:test-01:rep0"),
        ("PAIR09", "日常微物与书写（盲对）", "human:vfse2-p082", "vfse-v2-gen4-wit:C:test-02:rep0"),
        ("PAIR10", "日常感与轻盈奇想（盲对）", "human:vfse2-p074", "vfse-v2-gen6-dual-expand:C:test-04:rep0"),
    ]

    blind_pairs = []
    key_pairs = {}
    for pair_id, topic, slot_a, slot_b in pair_specs:
        bid_a = slot_to_blind[slot_a]
        bid_b = slot_to_blind[slot_b]
        item_a = key_poems[bid_a]
        item_b = key_poems[bid_b]
        if rng.random() < 0.5:
            left_item, right_item = item_a, item_b
        else:
            left_item, right_item = item_b, item_a
        blind_pairs.append({
            "pair_id": pair_id,
            "topic": topic,
            "left": {
                "blind_id": left_item["blind_id"],
                "title": left_item["title"],
                "text": left_item["text"],
            },
            "right": {
                "blind_id": right_item["blind_id"],
                "title": right_item["title"],
                "text": right_item["text"],
            },
        })
        key_pairs[pair_id] = {
            "pair_id": pair_id,
            "topic": topic,
            "left_blind_id": left_item["blind_id"],
            "left_source": left_item["source_group"],
            "left_original_id": left_item["original_id"],
            "left_old_style": left_item["old_style_score"],
            "right_blind_id": right_item["blind_id"],
            "right_source": right_item["source_group"],
            "right_original_id": right_item["original_id"],
            "right_old_style": right_item["old_style_score"],
        }

    blind_pack = {
        "schema_version": "vfse-v2-blind-pack-v1",
        "seed": SEED,
        "poem_count": len(blind_poems),
        "pair_count": len(blind_pairs),
        "poems": blind_poems,
        "pairs": blind_pairs,
    }
    ground_truth = {
        "schema_version": "vfse-v2-ground-truth-v1",
        "seed": SEED,
        "poems": key_poems,
        "pairs": key_pairs,
    }
    return blind_pack, ground_truth


def main() -> int:
    PANEL_DIR.mkdir(parents=True, exist_ok=True)
    blind_pack, ground_truth = build_pack()
    (PANEL_DIR / "blind_pack.json").write_text(
        json.dumps(blind_pack, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (PANEL_DIR / "ground_truth_key.json").write_text(
        json.dumps(ground_truth, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Wrote {blind_pack['poem_count']} blind poems and {blind_pack['pair_count']} blind pairs to {PANEL_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
