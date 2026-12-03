"""Statistical pre-audit of deterministic stylometry & LLM judge dimensions.

Usage:
    python experiments/vfse_v2_ga/panel_lab/analyze_metrics.py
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

from experiments.vfse_v2_ga.audit_corpus import (
    BASELINE_POETS,
    extended_profile,
    load_baseline_poems,
    resolve_baseline_root,
)
from experiments.vfse_v2_ga.metrics import BAND_WEIGHTS

BASE_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga"
PANEL_DIR = BASE_DIR / "panel_lab"

# Orthogonal compressed deterministic core (10 features selected to remove r>0.85 collinearity)
COMPRESSED_DET_FEATURES = [
    "total_han_chars",          # keeps length density (drops collinear total_lines r=0.85)
    "stanza_count",             # structural grouping
    "core_lexical_focus",       # motif concentration
    "mid_stanza_novelty",       # progression/novelty (drops collinear char_ttr r=0.86)
    "core_motif_span",          # motif persistence across poem
    "copula_equation_rate",     # definitional leap (drops collinear copula_per_100 r=0.92)
    "everyday_object_per_100",  # concrete everyday anchoring
    "twist_marker_rate",        # cognitive reversal markers
    "first_person_identity_rate",  # playful self-redefinition
    "simile_stanza_rate",       # inverse-banded simile restraint
    "unpunctuated_break_rate",  # line-end unpunctuated breath (drops line_end_punct_rate r=-0.95)
    "clause_mean_length",       # prose-vs-short-clause separation (d=-0.82!)
]
# Strict 9-feature core (further drops low-sep comma/cv noise and keeps highest-signal orthogonal axes)
STRICT_9_FEATURES = [
    "total_han_chars",
    "core_lexical_focus",
    "mid_stanza_novelty",
    "core_motif_span",
    "copula_equation_rate",
    "everyday_object_per_100",
    "twist_marker_rate",
    "first_person_identity_rate",
    "simile_stanza_rate",
    "clause_mean_length",
    "unpunctuated_break_rate",
]
CORE_9_FEATURES = [
    "total_han_chars",
    "core_lexical_focus",
    "mid_stanza_novelty",
    "copula_equation_rate",
    "everyday_object_per_100",
    "twist_marker_rate",
    "first_person_identity_rate",
    "simile_stanza_rate",
    "clause_mean_length",
]


def _mann_whitney_auc(pos: list[float], neg: list[float]) -> float:
    if not pos or not neg:
        return 0.5
    wins = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def _cohens_d(pos: list[float], neg: list[float]) -> float:
    if not pos or not neg:
        return 0.0
    mp, mn = statistics.mean(pos), statistics.mean(neg)
    sp = statistics.pstdev(pos) if len(pos) > 1 else 0.0
    sn = statistics.pstdev(neg) if len(neg) > 1 else 0.0
    pooled = math.sqrt(0.5 * (sp * sp + sn * sn))
    return (mp - mn) / pooled if pooled > 1e-12 else 0.0


def _corr_matrix(cols: dict[str, list[float]]) -> dict[str, dict[str, float]]:
    names = list(cols.keys())
    mat = {n: {} for n in names}
    for i, a in enumerate(names):
        xa = np.asarray(cols[a], dtype=float)
        xa_c = xa - xa.mean()
        na = np.linalg.norm(xa_c)
        for j, b in enumerate(names):
            if j < i:
                mat[a][b] = mat[b][a]
                continue
            if i == j:
                mat[a][b] = 1.0
                continue
            xb = np.asarray(cols[b], dtype=float)
            xb_c = xb - xb.mean()
            nb = np.linalg.norm(xb_c)
            r = float(np.dot(xa_c, xb_c) / (na * nb)) if (na > 1e-12 and nb > 1e-12) else 0.0
            mat[a][b] = round(r, 4)
    return mat


def _pc1_explained_ratio(cols: dict[str, list[float]]) -> dict:
    names = list(cols.keys())
    X = np.column_stack([np.asarray(cols[n], dtype=float) for n in names])
    std = X.std(axis=0)
    keep = std > 1e-12
    X = (X[:, keep] - X[:, keep].mean(axis=0)) / std[keep]
    corr = np.corrcoef(X, rowvar=False)
    eigvals = np.sort(np.linalg.eigvalsh(corr))[::-1]
    total = float(eigvals.sum()) or 1.0
    return {
        "n_dims": int(X.shape[1]),
        "pc1_var_ratio": round(float(eigvals[0] / total), 4),
        "pc2_var_ratio": round(float(eigvals[1] / total), 4) if len(eigvals) > 1 else 0.0,
        "top3_cum_ratio": round(float(eigvals[:3].sum() / total), 4),
        "effective_rank_entropy": round(
            float(math.exp(-sum((v / total) * math.log(max(v / total, 1e-12)) for v in eigvals if v > 1e-12))),
            2,
        ),
    }


def _fit_l2_logistic(X: np.ndarray, y: np.ndarray, l2: float = 2.0, steps: int = 400) -> tuple[np.ndarray, float]:
    n, d = X.shape
    w = np.zeros(d, dtype=float)
    b = 0.0
    lr = 0.25
    for _ in range(steps):
        z = np.clip(X @ w + b, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-z))
        err = p - y
        grad_w = (X.T @ err) / n + l2 * w / n
        grad_b = float(err.mean())
        w -= lr * grad_w
        b -= lr * grad_b
    return w, b


def _loo_logistic_auc(X_raw: np.ndarray, y: np.ndarray, feature_names: list[str], l2: float = 4.0) -> dict:
    n = len(y)
    probs = np.zeros(n, dtype=float)
    for i in range(n):
        mask = np.ones(n, dtype=bool)
        mask[i] = False
        X_tr = X_raw[mask]
        y_tr = y[mask]
        mu = X_tr.mean(axis=0)
        sd = np.where(X_tr.std(axis=0) > 1e-9, X_tr.std(axis=0), 1.0)
        X_tr_z = (X_tr - mu) / sd
        X_te_z = (X_raw[i] - mu) / sd
        w, b = _fit_l2_logistic(X_tr_z, y_tr, l2=l2)
        probs[i] = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, float(X_te_z @ w + b)))))

    mu_all = X_raw.mean(axis=0)
    sd_all = np.where(X_raw.std(axis=0) > 1e-9, X_raw.std(axis=0), 1.0)
    w_all, _ = _fit_l2_logistic((X_raw - mu_all) / sd_all, y, l2=l2)
    abs_sum = float(np.abs(w_all).sum()) or 1.0
    weights = {
        name: {"signed_coef": round(float(coef), 4), "norm_importance": round(float(abs(coef) / abs_sum), 4)}
        for name, coef in zip(feature_names, w_all)
    }
    pos_p = [float(p) for p, label in zip(probs, y) if label == 1]
    neg_p = [float(p) for p, label in zip(probs, y) if label == 0]
    return {
        "loo_auc": round(_mann_whitney_auc(pos_p, neg_p), 4),
        "weights": weights,
    }


def _load_baseline_poems() -> list[dict]:
    try:
        b_root = resolve_baseline_root(None)
    except FileNotFoundError:
        return []
    poems = []
    for key in BASELINE_POETS:
        try:
            rows = load_baseline_poems(key, b_root, "train")
        except Exception:
            continue
        for row in rows:
            poems.append({"poet": key, "text": row["text"]})
    return poems


def analyze() -> dict:
    corpus = [
        json.loads(line)
        for line in (BASE_DIR / "data" / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    corpus_profiles = [extended_profile(p["text"]) for p in corpus]

    bench_rows = []
    for run_id in ("vfse-v2-gen4-wit", "vfse-v2-gen5-progression-expand", "vfse-v2-gen6-dual-expand"):
        b = json.loads((BASE_DIR / "runs" / run_id / "benchmark" / "benchmark.json").read_text(encoding="utf-8"))
        for grp, gd in b.get("groups", {}).items():
            for ev in gd.get("evaluations", []):
                if ev.get("ok"):
                    bench_rows.append({
                        "run_id": run_id,
                        "group": grp,
                        "topic": ev["topic"],
                        "text": ev["generation"]["text"],
                        "profile": extended_profile(ev["generation"]["text"]),
                        "judge_dims": {k: v["score"] for k, v in ev["judge"]["dimensions"].items()},
                        "style_score": ev["components"]["style_score"],
                        "det_score": ev["components"]["deterministic_style_score"],
                        "judge_score": ev["components"]["judge_style_score"],
                    })

    # Collect all Gen 6 evaluated rows (74 total: candidate evals + benchmark)
    gen6_rows = []
    gen6_dir = BASE_DIR / "runs" / "vfse-v2-gen6-dual-expand"
    for p in sorted((gen6_dir / "evaluations").glob("*.json")):
        if p.name.startswith("pairwise_"):
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        for ev in d.get("evaluations", []):
            if ev.get("ok"):
                gen6_rows.append(ev)
    gen6_bench = json.loads((gen6_dir / "benchmark" / "benchmark.json").read_text(encoding="utf-8"))
    for grp, gd in gen6_bench["groups"].items():
        for ev in gd["evaluations"]:
            if ev.get("ok"):
                gen6_rows.append(ev)

    # 1. Deterministic 19 features audit
    det_keys = list(BAND_WEIGHTS.keys())
    all_det_cols = {
        k: [float(p[k]) for p in corpus_profiles] + [float(r["profile"][k]) for r in bench_rows]
        for k in det_keys
    }
    det_corr = _corr_matrix(all_det_cols)
    redundant_det = []
    for i, a in enumerate(det_keys):
        for b in det_keys[i + 1 :]:
            r = det_corr[a][b]
            if abs(r) >= 0.70:
                redundant_det.append({"a": a, "b": b, "r": r})
    redundant_det.sort(key=lambda x: abs(x["r"]), reverse=True)

    baseline_poems = _load_baseline_poems()
    baseline_profiles = [extended_profile(p["text"]) for p in baseline_poems]

    gen6_c = [r for r in bench_rows if r["run_id"] == "vfse-v2-gen6-dual-expand" and r["group"] == "C"]
    gen6_ab = [r for r in bench_rows if r["run_id"] == "vfse-v2-gen6-dual-expand" and r["group"] in ("A", "B")]

    det_separation = []
    for k in det_keys:
        c_vals = [float(p[k]) for p in corpus_profiles]
        ai_vals = [float(r["profile"][k]) for r in bench_rows]
        base_vals = [float(p[k]) for p in baseline_profiles]
        g6c_vals = [float(r["profile"][k]) for r in gen6_c]
        g6ab_vals = [float(r["profile"][k]) for r in gen6_ab]
        auc_ai = _mann_whitney_auc(c_vals, ai_vals)
        auc_base = _mann_whitney_auc(c_vals, base_vals) if base_vals else None
        det_separation.append({
            "feature": k,
            "current_weight": BAND_WEIGHTS[k],
            "corpus_mean": round(statistics.mean(c_vals), 4),
            "ai_mean": round(statistics.mean(ai_vals), 4),
            "d_corpus_vs_ai": round(_cohens_d(c_vals, ai_vals), 3),
            "sep_auc_corpus_vs_ai": round(max(auc_ai, 1.0 - auc_ai), 4),
            "d_corpus_vs_baselines": round(_cohens_d(c_vals, base_vals), 3) if base_vals else None,
            "sep_auc_corpus_vs_baselines": round(max(auc_base, 1.0 - auc_base), 4) if auc_base is not None else None,
            "d_gen6C_vs_AB": round(_cohens_d(g6c_vals, g6ab_vals), 3),
        })
    det_separation.sort(key=lambda x: abs(x["d_corpus_vs_ai"]), reverse=True)

    # L2 logistic separation comparison: 19 full vs 9 compressed core
    y_corp_ai = np.array([1.0] * len(corpus_profiles) + [0.0] * len(bench_rows))
    all_profs = corpus_profiles + [r["profile"] for r in bench_rows]
    X_full = np.array([[float(p[k]) for k in det_keys] for p in all_profs])
    X_comp9 = np.array([[float(p[k]) for k in CORE_9_FEATURES] for p in all_profs])
    full_19_loo = _loo_logistic_auc(X_full, y_corp_ai, det_keys, l2=4.0)
    comp_9_loo = _loo_logistic_auc(X_comp9, y_corp_ai, CORE_9_FEATURES, l2=4.0)

    # 2. LLM Judge 13 dims audit (on 74 Gen 6 rows)
    judge_dims = list(gen6_rows[0]["judge"]["dimensions"].keys())
    judge_cols = {d: [float(ev["judge"]["dimensions"][d]["score"]) for ev in gen6_rows] for d in judge_dims}
    judge_corr = _corr_matrix(judge_cols)
    judge_pca = _pc1_explained_ratio(judge_cols)
    high_judge_pairs = []
    for i, a in enumerate(judge_dims):
        for b in judge_dims[i + 1 :]:
            r = judge_corr[a][b]
            if abs(r) >= 0.78:
                high_judge_pairs.append({"a": a, "b": b, "r": r})
    high_judge_pairs.sort(key=lambda x: abs(x["r"]), reverse=True)

    judge_dim_stats = []
    for d in judge_dims:
        all_v = judge_cols[d]
        c_v = [float(r["judge_dims"][d]) for r in gen6_c]
        ab_v = [float(r["judge_dims"][d]) for r in gen6_ab]
        judge_dim_stats.append({
            "dimension": d,
            "mean": round(statistics.mean(all_v), 3),
            "std": round(statistics.pstdev(all_v), 3),
            "min": min(all_v),
            "max": max(all_v),
            "gen6C_mean": round(statistics.mean(c_v), 3),
            "gen6AB_mean": round(statistics.mean(ab_v), 3),
            "d_gen6C_vs_AB": round(_cohens_d(c_v, ab_v), 3),
        })
    judge_dim_stats.sort(key=lambda x: x["d_gen6C_vs_AB"], reverse=True)

    digest = {
        "schema_version": "vfse-v2-panel-stats-v1",
        "counts": {
            "target_corpus": len(corpus_profiles),
            "benchmark_ai_gen456": len(bench_rows),
            "baseline_poets": len(baseline_profiles),
            "gen6_judge_rows": len(gen6_rows),
        },
        "deterministic_audit": {
            "num_features": len(det_keys),
            "redundant_pairs_ge_070": redundant_det,
            "feature_separation_ranked": det_separation,
            "loo_corpus_vs_ai_19_features": full_19_loo,
            "loo_corpus_vs_ai_9_core_features": comp_9_loo,
            "core_9_features": CORE_9_FEATURES,
        },
        "judge_audit": {
            "num_dimensions": len(judge_dims),
            "pca_halo_diagnostic": judge_pca,
            "high_collinear_pairs_ge_078": high_judge_pairs,
            "dimension_stats_ranked": judge_dim_stats,
        },
    }
    return digest


def main() -> int:
    PANEL_DIR.mkdir(parents=True, exist_ok=True)
    digest = analyze()
    out = PANEL_DIR / "stats_digest.json"
    out.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
    da = digest["deterministic_audit"]
    ja = digest["judge_audit"]
    print(f"Wrote {out}")
    print(f"Counts: {digest['counts']}")
    print(
        f"Det LOO AUC (Corpus 36 vs AI 72): 19-feat={da['loo_corpus_vs_ai_19_features']['loo_auc']} "
        f"vs 9-core={da['loo_corpus_vs_ai_9_core_features']['loo_auc']}"
    )
    print(
        f"Gen6 Judge PCA halo: PC1={ja['pca_halo_diagnostic']['pc1_var_ratio']:.1%}, "
        f"effective_rank={ja['pca_halo_diagnostic']['effective_rank_entropy']}/{ja['num_dimensions']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
