"""Calibrate automated metrics against human blind-test labels.

Reads ``human_labels.json`` exported or submitted via ``blind_ui.html``,
computes rank correlation (Spearman) and pairwise agreement across:
  - Human ratings & blind pair preferences
  - Old DeepSeek 13-dim style score
  - Old deterministic v7 score
  - Compressed 9-core deterministic score
  - Codex split-specialist panel score

Also fits L2 ridge weights from human scores (when >= 8 poems rated)
and writes ``human_calibration_report.md``.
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

PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"


def _average_ranks(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and vals[order[j]] == vals[order[i]]:
            j += 1
        r = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[order[k]] = r
        i = j
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 4 or len(xs) != len(ys):
        return None
    rx = np.asarray(_average_ranks(xs), dtype=float)
    ry = np.asarray(_average_ranks(ys), dtype=float)
    rx -= rx.mean()
    ry -= ry.mean()
    nx, ny = np.linalg.norm(rx), np.linalg.norm(ry)
    if nx < 1e-12 or ny < 1e-12:
        return None
    return round(float(np.dot(rx, ry) / (nx * ny)), 4)


def calibrate(labels_path: Path | None = None, write_report: bool = True) -> dict:
    labels_file = labels_path or (PANEL_DIR / "human_labels.json")
    if not labels_file.exists():
        raise FileNotFoundError(f"Human labels file not found: {labels_file}")

    labels = json.loads(labels_file.read_text(encoding="utf-8"))
    gt = json.loads((PANEL_DIR / "ground_truth_key.json").read_text(encoding="utf-8"))

    pilot_path = PANEL_DIR / "pilot_comparison.json"
    if pilot_path.exists():
        pilot_poems = {p["blind_id"]: p for p in json.loads(pilot_path.read_text(encoding="utf-8"))["poems"]}
        codex_pw_path = PANEL_DIR / "codex_pairwise_verdicts.json"
        codex_pw = (
            {v["pair_id"]: v for v in json.loads(codex_pw_path.read_text(encoding="utf-8"))["verdicts"]}
            if codex_pw_path.exists()
            else {}
        )
    else:
        pilot_poems = {}
        codex_pw = {}

    poem_ratings = labels.get("poem_ratings") or {}
    pair_votes = labels.get("pair_votes") or {}

    # Single-poem alignment
    rated_ids = [
        bid for bid, row in sorted(poem_ratings.items())
        if isinstance(row, dict) and row.get("overall_score") is not None and bid in gt["poems"]
    ]
    human_scores = [float(poem_ratings[bid]["overall_score"]) for bid in rated_ids]

    correlations = {}
    metric_extractors = {
        "old_det_score": lambda bid: gt["poems"][bid].get("old_det_score"),
        "old_style_score": lambda bid: gt["poems"][bid].get("old_style_score"),
        "old_judge_style_score": lambda bid: gt["poems"][bid].get("old_judge_style_score"),
        "compressed_det_9core": lambda bid: pilot_poems.get(bid, {}).get("compressed_det_9core"),
        "codex_panel_score": lambda bid: pilot_poems.get(bid, {}).get("codex_panel_score"),
        "codex_surprise_density": lambda bid: pilot_poems.get(bid, {}).get("surprise_density"),
        "codex_conceit_leap": lambda bid: pilot_poems.get(bid, {}).get("conceit_leap"),
        "codex_human_authenticity": lambda bid: pilot_poems.get(bid, {}).get("human_vs_ai_authenticity"),
        "codex_compression_rhythm": lambda bid: pilot_poems.get(bid, {}).get("compression_rhythm"),
    }
    for name, fn in metric_extractors.items():
        paired = [(h, fn(bid)) for h, bid in zip(human_scores, rated_ids)]
        valid = [(h, float(v)) for h, v in paired if v is not None]
        if len(valid) >= 4:
            correlations[name] = {
                "n": len(valid),
                "spearman": spearman([h for h, _ in valid], [v for _, v in valid]),
            }

    # Human source perception accuracy
    guess_rows = []
    correct_human_ai = 0
    decided_human_ai = 0
    for bid in rated_ids:
        guess = poem_ratings[bid].get("source_intuition")
        is_human = gt["poems"][bid]["source_group"] == "Human_Corpus"
        if guess in ("human", "ai"):
            decided_human_ai += 1
            if (guess == "human" and is_human) or (guess == "ai" and not is_human):
                correct_human_ai += 1
        guess_rows.append({
            "blind_id": bid,
            "source_group": gt["poems"][bid]["source_group"],
            "title": gt["poems"][bid]["title"],
            "human_score": poem_ratings[bid]["overall_score"],
            "source_intuition": guess,
            "tags": poem_ratings[bid].get("tags") or [],
            "note": poem_ratings[bid].get("note") or "",
        })

    # Group means as rated by Human
    by_group_human = {}
    for row in guess_rows:
        by_group_human.setdefault(row["source_group"], []).append(float(row["human_score"]))
    group_human_means = {
        k: {"n": len(v), "mean_human_score": round(statistics.mean(v), 2)}
        for k, v in sorted(by_group_human.items())
    }

    # Pairwise agreement: Human vs Codex vs Old style_score hierarchy
    pair_summary_rows = []
    agree_codex = total_decisive_codex = 0
    agree_old_style = total_decisive_old = 0
    for pid, pinfo in sorted(gt["pairs"].items()):
        hv = (pair_votes.get(pid) or {}).get("winner")
        if hv not in ("left", "right", "tie"):
            continue
        cw = (codex_pw.get(pid) or {}).get("winner")
        ls = pinfo.get("left_old_style")
        rs = pinfo.get("right_old_style")
        ow = None
        if ls is not None and rs is not None:
            ow = "left" if ls > rs else ("right" if rs > ls else "tie")
        if hv in ("left", "right") and cw in ("left", "right"):
            total_decisive_codex += 1
            if hv == cw:
                agree_codex += 1
        if hv in ("left", "right") and ow in ("left", "right"):
            total_decisive_old += 1
            if hv == ow:
                agree_old_style += 1
        pair_summary_rows.append({
            "pair_id": pid,
            "topic": pinfo["topic"],
            "left_source": pinfo["left_source"],
            "right_source": pinfo["right_source"],
            "human_winner": hv,
            "codex_winner": cw,
            "old_style_winner": ow,
            "human_tags": (pair_votes.get(pid) or {}).get("tags") or [],
            "human_note": (pair_votes.get(pid) or {}).get("note") or "",
        })

    # Fit ridge importance weights across Codex 6 specialist dims -> human score if >= 8 rated
    fitted_human_weights = None
    if len(rated_ids) >= 8 and all(bid in pilot_poems for bid in rated_ids):
        dim_names = [
            "conceit_leap",
            "surprise_density",
            "human_vs_ai_authenticity",
            "compression_rhythm",
            "warmth_vitality",
            "ai_slop_risk",
        ]
        X = np.array([[float(pilot_poems[bid][d]) for d in dim_names] for bid in rated_ids])
        y = np.asarray(human_scores, dtype=float)
        mu_x = X.mean(axis=0)
        sd_x = np.where(X.std(axis=0) > 1e-9, X.std(axis=0), 1.0)
        Xz = (X - mu_x) / sd_x
        yc = y - y.mean()
        w = np.linalg.solve(Xz.T @ Xz + 6.0 * np.eye(len(dim_names)), Xz.T @ yc)
        abs_sum = float(np.abs(w).sum()) or 1.0
        fitted_human_weights = {
            d: {"ridge_coef": round(float(coef), 4), "norm_weight": round(float(abs(coef) / abs_sum), 4)}
            for d, coef in zip(dim_names, w)
        }

    report = {
        "schema_version": "vfse-v2-human-calibration-v1",
        "rated_poem_count": len(rated_ids),
        "pair_vote_count": len(pair_summary_rows),
        "human_source_turing_accuracy": (
            round(correct_human_ai / decided_human_ai, 4) if decided_human_ai else None
        ),
        "human_vs_metrics_spearman": correlations,
        "group_human_means": group_human_means,
        "pairwise_agreement": {
            "human_vs_codex_decisive": f"{agree_codex}/{total_decisive_codex}",
            "human_vs_old_style_decisive": f"{agree_old_style}/{total_decisive_old}",
            "details": pair_summary_rows,
        },
        "fitted_human_aligned_weights": fitted_human_weights,
        "poem_details": guess_rows,
    }

    if write_report:
        lines = [
            "# 人类盲测对齐与评审校准报告",
            "",
            f"- 已完成单首盲评：{report['rated_poem_count']} / 24 首",
            f"- 已完成两两盲选：{report['pair_vote_count']} / 10 组",
            f"- 人类盲辨真人 vs AI 准确率：{report['human_source_turing_accuracy']}",
            f"- 人类 vs Codex 专家团成对一致率：{report['pairwise_agreement']['human_vs_codex_decisive']}",
            f"- 人类 vs 旧体系成对一致率：{report['pairwise_agreement']['human_vs_old_style_decisive']}",
            "",
            "## 各组作品人类均分",
            "",
            "| 来源分组 | 样本数 | 人类均分 (1—5) |",
            "|---|---:|---:|",
        ]
        for grp, info in group_human_means.items():
            lines.append(f"| {grp} | {info['n']} | {info['mean_human_score']:.2f} |")
        lines += [
            "",
            "## 各自动评审信号与人类评分的 Spearman 相关性",
            "",
            "| 指标 | 样本数 | Spearman ρ |",
            "|---|---:|---:|",
        ]
        for k, v in correlations.items():
            lines.append(f"| `{k}` | {v['n']} | {v['spearman']} |")
        if fitted_human_weights:
            lines += [
                "",
                "## 基于本次人类评分反推的专家维度建议权重（L2 Ridge）",
                "",
                "| 维度 | 有向系数 | 归一化权重 |",
                "|---|---:|---:|",
            ]
            for d, info in fitted_human_weights.items():
                lines.append(f"| `{d}` | {info['ridge_coef']:+.4f} | {info['norm_weight']:.2%} |")
        (PANEL_DIR / "human_calibration_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (PANEL_DIR / "human_calibration.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return report


def main() -> int:
    report = calibrate()
    print(json.dumps({k: v for k, v in report.items() if k != "poem_details"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
