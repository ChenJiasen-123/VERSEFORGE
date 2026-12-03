"""Evaluate Codex split-specialist blind pilot against existing metrics & ground truth.

Usage:
    python experiments/vfse_v2_ga/panel_lab/evaluate_pilot.py
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.vfse_v2_ga.panel_lab.analyze_metrics import (
    CORE_9_FEATURES,
    _cohens_d,
    _corr_matrix,
    _mann_whitney_auc,
    _pc1_explained_ratio,
)

PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"
CODEX_DIMS = (
    "conceit_leap",
    "surprise_density",
    "human_vs_ai_authenticity",
    "compression_rhythm",
    "warmth_vitality",
    "ai_slop_risk",
)


def _compressed_det_score(feat_row: dict, corpus_means_sds: dict[str, tuple[float, float]], weights: dict[str, dict]) -> float:
    """Compute signed-distance probability/score (0-100) using the compressed 9-core logistic weights."""
    z = 0.0
    for k in CORE_9_FEATURES:
        mu, sd = corpus_means_sds[k]
        val_z = (float(feat_row[k]) - mu) / (sd or 1.0)
        z += float(weights[k]["signed_coef"]) * val_z
    prob = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z))))
    return round(prob * 100.0, 2)


def evaluate() -> dict:
    gt = json.loads((PANEL_DIR / "ground_truth_key.json").read_text(encoding="utf-8"))
    pilot = json.loads((PANEL_DIR / "codex_blind_pilot.json").read_text(encoding="utf-8"))
    stats = json.loads((PANEL_DIR / "stats_digest.json").read_text(encoding="utf-8"))

    # Compute mean/sd across the 24 blind poems for compressed 9-core projection
    core9_weights = stats["deterministic_audit"]["loo_corpus_vs_ai_9_core_features"]["weights"]
    gt_poems = gt["poems"]
    core_means_sds = {}
    for k in CORE_9_FEATURES:
        vals = [float(p["old_det_features"][k]) for p in gt_poems.values()]
        core_means_sds[k] = (statistics.mean(vals), statistics.pstdev(vals) or 1.0)

    pilot_map = {row["blind_id"]: row for row in pilot["poems"]}
    merged = []
    for bid in sorted(gt_poems):
        g = gt_poems[bid]
        c = pilot_map[bid]
        comp_det = _compressed_det_score(g["old_det_features"], core_means_sds, core9_weights)
        merged.append({
            "blind_id": bid,
            "source_group": g["source_group"],
            "topic": g["topic"],
            "title": g["title"],
            "old_det_score": g["old_det_score"],
            "compressed_det_9core": comp_det,
            "old_judge_style_score": g["old_judge_style_score"],
            "old_style_score": g["old_style_score"],
            "codex_panel_score": c["codex_panel_score"],
            **{d: c[d] for d in CODEX_DIMS},
            "conceit_reason": c["conceit_reason"],
            "craft_reason": c["craft_reason"],
        })

    # 1. Inter-dimension halo check on Codex 6 dims vs Old 13 dims
    codex_cols = {d: [float(m[d]) for m in merged] for d in CODEX_DIMS}
    codex_corr = _corr_matrix(codex_cols)
    codex_pca = _pc1_explained_ratio(codex_cols)

    # Check specifically cross-specialist correlation (Conceit A vs Craft B)
    conceit_dims = ("conceit_leap", "surprise_density", "human_vs_ai_authenticity")
    craft_dims = ("compression_rhythm", "warmth_vitality", "ai_slop_risk")
    cross_corrs = [abs(codex_corr[a][b]) for a in conceit_dims for b in craft_dims]

    # 2. Group averages
    groups_summary = {}
    for grp in ("Human_Corpus", "gen4_C", "gen6_C", "gen6_B", "gen6_A", "gen5_C"):
        sub = [m for m in merged if m["source_group"] == grp]
        if not sub:
            continue
        row = {"count": len(sub)}
        for metric in (
            "old_det_score",
            "compressed_det_9core",
            "old_style_score",
            "codex_panel_score",
            *CODEX_DIMS,
        ):
            vals = [m[metric] for m in sub if m[metric] is not None]
            row[metric] = round(statistics.mean(vals), 2) if vals else None
        groups_summary[grp] = row

    # 3. Separation tests (AUC + Cohen's d)
    def sep_test(pos_pred, neg_pred):
        pos = [m for m in merged if pos_pred(m)]
        neg = [m for m in merged if neg_pred(m)]
        out = {"pos_n": len(pos), "neg_n": len(neg)}
        for metric in ("old_det_score", "compressed_det_9core", "old_style_score", "codex_panel_score", *CODEX_DIMS):
            pv = [float(m[metric]) for m in pos if m[metric] is not None]
            nv = [float(m[metric]) for m in neg if m[metric] is not None]
            if not pv or not nv:
                continue
            auc = _mann_whitney_auc(pv, nv)
            d = _cohens_d(pv, nv)
            out[metric] = {"auc": round(auc, 4), "abs_auc": round(max(auc, 1 - auc), 4), "d": round(d, 3)}
        return out

    separations = {
        "Human_vs_All_AI": sep_test(
            lambda m: m["source_group"] == "Human_Corpus",
            lambda m: m["source_group"] != "Human_Corpus",
        ),
        "Human_vs_Gen6C": sep_test(
            lambda m: m["source_group"] == "Human_Corpus",
            lambda m: m["source_group"] == "gen6_C",
        ),
        "Gen6C_vs_Gen6AB": sep_test(
            lambda m: m["source_group"] == "gen6_C",
            lambda m: m["source_group"] in ("gen6_A", "gen6_B"),
        ),
        "TopAI_Gen46C_vs_Gen5C": sep_test(
            lambda m: m["source_group"] in ("gen4_C", "gen6_C"),
            lambda m: m["source_group"] == "gen5_C",
        ),
    }

    # 4. Pairwise blind adjudication accuracy
    gt_pairs = gt["pairs"]
    pair_results = []
    tier_order = {"Human_Corpus": 4, "gen6_C": 3, "gen4_C": 3, "gen6_B": 2, "gen5_C": 1.5, "gen6_A": 1}
    matched = 0
    decided = 0
    for v in pilot["pairs"]:
        pid = v["pair_id"]
        gp = gt_pairs[pid]
        lt, rt = tier_order[gp["left_source"]], tier_order[gp["right_source"]]
        expected = "left" if lt > rt else ("right" if rt > lt else "tie")
        agree = v["winner"] == expected
        if expected != "tie":
            decided += 1
            if agree:
                matched += 1
        pair_results.append({
            "pair_id": pid,
            "topic": gp["topic"],
            "left_source": gp["left_source"],
            "right_source": gp["right_source"],
            "codex_winner": v["winner"],
            "expected_hierarchy_winner": expected,
            "matches_hierarchy": agree,
            "confidence": v["confidence"],
            "decisive_factor": v["decisive_factor"],
            "rationale": v["rationale"],
        })

    comparison = {
        "schema_version": "vfse-v2-pilot-comparison-v1",
        "halo_comparison": {
            "old_deepseek_13dim_pc1_var": stats["judge_audit"]["pca_halo_diagnostic"]["pc1_var_ratio"],
            "old_deepseek_13dim_eff_rank": f"{stats['judge_audit']['pca_halo_diagnostic']['effective_rank_entropy']}/13",
            "new_codex_split_6dim_pc1_var": codex_pca["pc1_var_ratio"],
            "new_codex_split_6dim_eff_rank": f"{codex_pca['effective_rank_entropy']}/6",
            "codex_mean_abs_cross_specialist_corr": round(statistics.mean(cross_corrs), 4),
            "codex_corr_matrix": codex_corr,
        },
        "groups_summary": groups_summary,
        "separations": separations,
        "pairwise_summary": {
            "total_pairs": len(pair_results),
            "hierarchy_decided_pairs": decided,
            "hierarchy_matched": matched,
            "hierarchy_accuracy": round(matched / decided, 4) if decided else None,
            "details": pair_results,
        },
        "poems": merged,
    }
    out = PANEL_DIR / "pilot_comparison.json"
    out.write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out}")
    print(
        f"Halo PC1: Old 13-dim={comparison['halo_comparison']['old_deepseek_13dim_pc1_var']:.1%} "
        f"vs Codex Split 6-dim={comparison['halo_comparison']['new_codex_split_6dim_pc1_var']:.1%} "
        f"(mean cross-specialist |r|={comparison['halo_comparison']['codex_mean_abs_cross_specialist_corr']})"
    )
    print(f"Pairwise hierarchy agreement: {matched}/{decided}")
    return comparison


if __name__ == "__main__":
    evaluate()
