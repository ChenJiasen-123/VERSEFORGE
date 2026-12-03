"""Offline stylometry audit for VFSE-V2 vs. Haizi, Beidao, and Shuting corpora.

Never makes any live API calls. Computes:
1. All 52 ``poetry_agent.style.stylometry.NUMERIC_FEATURES`` plus 10 candidate
   features tailored to short aphoristic/everyday-metaphor modern poetry.
2. Within-corpus distributions (p10, p25, median, p75, p90, mean, sd, relative IQR)
   for VFSE-V2 (train split, n=24; held_out reported separately as sanity check)
   and baseline poets (Haizi, Beidao, Shuting train splits).
3. Mann-Whitney AUC and ``max(auc, 1 - auc)`` separation against each poet and
   against the pooled baseline corpus.
4. Monroe et al. Dirichlet log-odds distinctive character bigrams.
5. Recommended ``BAND_WEIGHTS`` and anti-slop candidates for Phase 2 metrics.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
from pathlib import Path

from poetry_agent.style.corpus import load_corpus
from poetry_agent.style.stylometry import (
    FEATURE_LABELS,
    NUMERIC_FEATURES,
    _summary,
    distinctive_terms,
    han_only,
    nonempty_lines,
    profile as base_profile,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VFSE_CORPUS = Path(__file__).resolve().parent / "data" / "corpus.jsonl"
DEFAULT_JSON_OUT = Path(__file__).resolve().parent / "metric_audit.json"
DEFAULT_MD_OUT = Path(__file__).resolve().parent / "METRIC_AUDIT.md"

BASELINE_POETS = {
    "haizi": {"name": "海子", "rel_path": "var/haizi/corpus.jsonl"},
    "beidao": {"name": "北岛", "rel_path": "var/beidao/corpus.jsonl"},
    "shuting": {"name": "舒婷", "rel_path": "var/shuting/corpus.jsonl"},
}

EXCLUDE_FLAGS = ("is_fragment", "is_duplicate", "misattributed", "is_translation")
BASELINE_MAX_LINES = 60

COPULA_EQUATION_MARKERS = ("就是", "不过是", "只不过", "仿佛", "就像", "是")
FIRST_PERSON_IDENTITY_MARKERS = ("我是", "我的", "我们是", "我不是")

EVERYDAY_OBJECT_TERMS = (
    "柠檬", "尺子", "灯盏", "灯", "苏打", "薄荷", "气泡水", "气泡", "咖啡", "糖",
    "包子", "面皮", "肉馅", "路灯", "画笔", "橡皮擦", "杯子", "气象台", "渔网",
    "贝壳", "石头", "树枝", "果核", "花盆", "嘴唇", "血管", "骨缝", "麦田",
    "蚯蚓", "诱饵", "脚丫", "年轮", "倒影", "涟漪", "信", "日记", "情书",
)

METAPOETIC_TERMS = (
    "词语", "句子", "诗行", "写诗", "写作", "诗意", "诗集", "长诗",
    "韵脚", "标点", "日记", "情书", "翻译", "灵感", "画笔", "橡皮擦",
)

TWIST_MARKER_RE = re.compile(
    r"实际上|如果|只有|才|哪怕|即使|只不过|不过|终归|便|就成了|就(?![像仿佛])[\u3400-\u9fff]"
)

_EVERYDAY_RE = re.compile("|".join(sorted(map(re.escape, EVERYDAY_OBJECT_TERMS), key=len, reverse=True)))
_METAPOETIC_RE = re.compile("|".join(sorted(map(re.escape, METAPOETIC_TERMS), key=len, reverse=True)))

CANDIDATE_FEATURES = (
    "total_lines",
    "total_han_chars",
    "mean_chars_per_line",
    "copula_equation_rate",
    "mid_line_comma_rate",
    "line_end_period_rate",
    "everyday_object_per_100",
    "metapoetic_per_100",
    "twist_marker_rate",
    "first_person_identity_rate",
)

CANDIDATE_FEATURE_LABELS = {
    "total_lines": "总行数（非空行）",
    "total_han_chars": "总汉字数",
    "mean_chars_per_line": "每行平均汉字数",
    "copula_equation_rate": "判断/等式喻行率（是/就是/仿佛/就像/不过是）",
    "mid_line_comma_rate": "行内逗号无句号行率",
    "line_end_period_rate": "行末句号率",
    "everyday_object_per_100": "日常/具体物象词/百字",
    "metapoetic_per_100": "元诗学/写作词/百字",
    "twist_marker_rate": "转折/重定义标记行率",
    "first_person_identity_rate": "第一人称身份宣言行率（我是/我的/我们是/我不是）",
}

ALL_FEATURES = tuple(NUMERIC_FEATURES) + CANDIDATE_FEATURES
ALL_LABELS = {**FEATURE_LABELS, **CANDIDATE_FEATURE_LABELS}


def _safe_div(num: float, den: float) -> float:
    return num / den if den else 0.0


def extended_profile(text: str) -> dict:
    """Compute all 52 stylometry features plus the 10 VFSE-V2 candidate features."""
    row = base_profile(text)
    lines = nonempty_lines(text)
    han = han_only(text)
    total_lines = len(lines)
    total_han = len(han)

    copula_lines = sum(1 for line in lines if any(m in line for m in COPULA_EQUATION_MARKERS))
    mid_comma_lines = sum(
        1 for line in lines
        if len(line) > 1 and ("，" in line[:-1] or "," in line[:-1]) and not line.endswith("。")
    )
    period_end_lines = sum(1 for line in lines if line.endswith("。"))
    twist_lines = sum(1 for line in lines if TWIST_MARKER_RE.search(line))
    identity_lines = sum(1 for line in lines if any(m in line for m in FIRST_PERSON_IDENTITY_MARKERS))

    everyday_hits = len(_EVERYDAY_RE.findall(han))
    metapoetic_hits = len(_METAPOETIC_RE.findall(han))

    row.update({
        "total_lines": total_lines,
        "total_han_chars": total_han,
        "mean_chars_per_line": row["mean_line_length"],
        "copula_equation_rate": round(_safe_div(copula_lines, total_lines), 6),
        "mid_line_comma_rate": round(_safe_div(mid_comma_lines, total_lines), 6),
        "line_end_period_rate": round(_safe_div(period_end_lines, total_lines), 6),
        "everyday_object_per_100": round(_safe_div(everyday_hits, total_han) * 100.0, 6),
        "metapoetic_per_100": round(_safe_div(metapoetic_hits, total_han) * 100.0, 6),
        "twist_marker_rate": round(_safe_div(twist_lines, total_lines), 6),
        "first_person_identity_rate": round(_safe_div(identity_lines, total_lines), 6),
    })
    return row


def summarize_corpus(texts: list[str], *, ids: list[str] | None = None) -> dict:
    """Aggregate ``extended_profile`` across a corpus with percentile summaries."""
    if not texts:
        raise ValueError("summarize_corpus 需要至少一篇文本")
    rows = [extended_profile(text) for text in texts]
    values = {feat: [row[feat] for row in rows] for feat in ALL_FEATURES}
    summary = {}
    for feat in ALL_FEATURES:
        s = _summary(values[feat])
        s["within_relative_iqr"] = round(_within_relative_iqr(s), 6)
        summary[feat] = s
    return {"n": len(rows), "ids": ids, "summary": summary, "values": values}


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda idx: values[idx])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[order[k]] = avg_rank
        i = j
    return ranks


def auc(pos: list[float], neg: list[float]) -> float:
    """Mann-Whitney P(random positive > random negative), ties = 0.5."""
    if not pos or not neg:
        return 0.5
    ranks = _ranks(list(pos) + list(neg))
    n1, n2 = len(pos), len(neg)
    u1 = sum(ranks[:n1]) - n1 * (n1 + 1) / 2.0
    return u1 / (n1 * n2)


def _separation(a: float) -> float:
    return max(a, 1.0 - a)


def _within_relative_iqr(summary: dict) -> float:
    median = summary["median"]
    if abs(median) < 1e-9:
        return 0.0 if summary["p75"] == summary["p25"] else 1.0
    return (summary["p75"] - summary["p25"]) / abs(median)


def resolve_baseline_root(explicit_root: Path | None = None) -> Path:
    """Locate the directory containing ``var/{haizi,beidao,shuting}/corpus.jsonl``."""
    candidates = []
    if explicit_root is not None:
        candidates.append(explicit_root)
    candidates.extend([ROOT, ROOT.parent / "VF-StyleEngine"])
    for candidate in candidates:
        if all((candidate / meta["rel_path"]).exists() for meta in BASELINE_POETS.values()):
            return candidate
    raise FileNotFoundError(
        "找不到基线诗人语料 (var/{haizi,beidao,shuting}/corpus.jsonl)；请通过 --baseline-root 指定。"
    )


def load_baseline_poems(poet_key: str, baseline_root: Path, split: str = "train") -> list[dict]:
    meta = BASELINE_POETS[poet_key]
    rows, _ = load_corpus(baseline_root / meta["rel_path"])
    result = []
    for row in rows:
        if row.get("split") != split:
            continue
        metadata = row.get("metadata") or {}
        if any(metadata.get(flag) for flag in EXCLUDE_FLAGS):
            continue
        if meta["name"] in row.get("text", ""):
            continue
        line_cnt = len(nonempty_lines(row["text"]))
        if line_cnt > BASELINE_MAX_LINES:
            continue
        result.append({
            "poem_id": row["poem_id"],
            "title": row.get("title") or "",
            "text": row["text"],
        })
    return result


def load_vfse_poems(corpus_path: Path, split: str) -> list[dict]:
    rows, _ = load_corpus(corpus_path)
    return [
        {"poem_id": row["poem_id"], "title": row.get("title") or "", "text": row["text"]}
        for row in rows
        if row.get("split") == split
    ]


def _analyze_features(
    vfse_profile: dict,
    baseline_profiles: dict[str, dict],
    pooled_baseline: dict,
) -> list[dict]:
    rows = []
    for feat in ALL_FEATURES:
        vfse_vals = vfse_profile["values"][feat]
        vfse_sum = vfse_profile["summary"][feat]
        pool_vals = pooled_baseline["values"][feat]
        auc_all = auc(vfse_vals, pool_vals)
        sep_all = _separation(auc_all)

        per_poet = {}
        pair_seps = []
        for poet_key, prof in baseline_profiles.items():
            a = auc(vfse_vals, prof["values"][feat])
            s = _separation(a)
            pair_seps.append(s)
            per_poet[poet_key] = {
                "auc": round(a, 6),
                "separation": round(s, 6),
                "median": prof["summary"][feat]["median"],
                "p10": prof["summary"][feat]["p10"],
                "p90": prof["summary"][feat]["p90"],
                "within_relative_iqr": prof["summary"][feat]["within_relative_iqr"],
            }

        baseline_iqr_mean = statistics.mean(
            prof["summary"][feat]["within_relative_iqr"] for prof in baseline_profiles.values()
        )
        rows.append({
            "feature": feat,
            "label": ALL_LABELS.get(feat, feat),
            "is_candidate": feat in CANDIDATE_FEATURES,
            "vfse_summary": vfse_sum,
            "vfse_within_relative_iqr": vfse_sum["within_relative_iqr"],
            "baseline_within_relative_iqr": round(baseline_iqr_mean, 6),
            "vfse_vs_all_auc": round(auc_all, 6),
            "vfse_vs_all_separation": round(sep_all, 6),
            "min_pairwise_separation": round(min(pair_seps), 6),
            "direction_vs_all": "VFSE更高" if auc_all > 0.5 else ("VFSE更低" if auc_all < 0.5 else "无差异"),
            "vs_poets": per_poet,
        })
    return rows


_REDUNDANT_OR_DEGENERATE = {
    "total_lines",
    "mean_chars_per_line",
    "hapax_ratio",
    "repetition_ratio",
    "copula_per_100",
    "stanza_return_rate",
    "first_last_return",
    "stanza_length_cv",
    "core_motif_span",
    "mid_stanza_novelty",
    "last_line_end_punct",
    "summary_ending_flag",
    "simile_ending_flag",
    "tame_putdown_flag",
}


def _recommend_band_weights(feature_rows: list[dict]) -> dict[str, float]:
    """Select well-separated, non-redundant features across structural, syntactic, and lexical axes."""
    eligible = []
    for row in feature_rows:
        feat = row["feature"]
        if feat in _REDUNDANT_OR_DEGENERATE:
            continue
        s = row["vfse_summary"]
        # Skip features collapsed to a single constant 0 across [p10, p90]
        if s["p90"] == s["p10"] == 0.0:
            continue
        if row["vfse_vs_all_separation"] < 0.60 and row["min_pairwise_separation"] < 0.56:
            continue
        # Bounded stability factor so zero-inflated medians don't artificially dominate
        stability = 1.0 / (1.0 + 0.35 * min(row["vfse_within_relative_iqr"], 1.5))
        score = (0.55 * row["min_pairwise_separation"] + 0.45 * row["vfse_vs_all_separation"]) * stability
        eligible.append((feat, score, row))

    eligible.sort(key=lambda item: item[1], reverse=True)
    selected = eligible[:14]
    total_score = sum(item[1] for item in selected) or 1.0
    weights = {}
    for feat, score, _ in selected:
        weights[feat] = round(score / total_score, 4)
    if weights:
        diff = round(1.0 - sum(weights.values()), 4)
        first_key = next(iter(weights))
        weights[first_key] = round(weights[first_key] + diff, 4)
    return weights


def _build_anti_slop_candidates(vfse_profile: dict, pooled_baseline: dict) -> list[dict]:
    """Propose anti-slop diagnostic thresholds grounded in observed VFSE-V2 p90 bounds."""
    s = vfse_profile["summary"]
    b = pooled_baseline["summary"]
    candidates = [
        {
            "code": "line_end_period_prose",
            "label": "行末句号过多（像切分散文而非短诗）",
            "feature": "line_end_period_rate",
            "vfse_median": s["line_end_period_rate"]["median"],
            "vfse_p90": s["line_end_period_rate"]["p90"],
            "baseline_median": b["line_end_period_rate"]["median"],
            "suggested_threshold": f"> {max(0.20, round(s['line_end_period_rate']['p90'] + 0.15, 2))}",
        },
        {
            "code": "overlong_poem_bloat",
            "label": "篇幅过长（偏离微诗/短制警句密度）",
            "feature": "total_han_chars",
            "vfse_median": s["total_han_chars"]["median"],
            "vfse_p90": s["total_han_chars"]["p90"],
            "baseline_median": b["total_han_chars"]["median"],
            "suggested_threshold": f"> {int(max(120, round(s['total_han_chars']['p90'] * 1.4)))} 汉字或 > 12 行",
        },
        {
            "code": "long_line_prose_drift",
            "label": "长行占比偏高（≥15字散文化长句）",
            "feature": "long_line_rate",
            "vfse_median": s["long_line_rate"]["median"],
            "vfse_p90": s["long_line_rate"]["p90"],
            "baseline_median": b["long_line_rate"]["median"],
            "suggested_threshold": f"> {max(0.15, round(s['long_line_rate']['p90'] + 0.10, 2))}",
        },
        {
            "code": "abstract_overuse",
            "label": "抽象抒情词堆砌（缺少日常具体物象载体）",
            "feature": "abstract_per_100",
            "vfse_median": s["abstract_per_100"]["median"],
            "vfse_p90": s["abstract_per_100"]["p90"],
            "baseline_median": b["abstract_per_100"]["median"],
            "suggested_threshold": f"> {max(3.5, round(s['abstract_per_100']['p90'] * 1.35, 2))}/百字",
        },
        {
            "code": "connective_overuse",
            "label": "解释性连词过多（过度说明因果/逻辑）",
            "feature": "connective_per_100",
            "vfse_median": s["connective_per_100"]["median"],
            "vfse_p90": s["connective_per_100"]["p90"],
            "baseline_median": b["connective_per_100"]["median"],
            "suggested_threshold": f"> {max(2.5, round(s['connective_per_100']['p90'] * 1.35, 2))}/百字",
        },
        {
            "code": "dash_ellipsis_overuse",
            "label": "破折号/省略号滥用（靠符号制造余韵）",
            "feature": "dash_ellipsis_per_100",
            "vfse_median": s["dash_ellipsis_per_100"]["median"],
            "vfse_p90": s["dash_ellipsis_per_100"]["p90"],
            "baseline_median": b["dash_ellipsis_per_100"]["median"],
            "suggested_threshold": f"> {max(0.5, round(s['dash_ellipsis_per_100']['p90'] + 0.5, 2))}/百字",
        },
        {
            "code": "missing_concrete_object",
            "label": "日常/具体字面物象匮乏（纯抽象口号）",
            "feature": "concrete_char_per_100",
            "vfse_median": s["concrete_char_per_100"]["median"],
            "vfse_p90": s["concrete_char_per_100"]["p90"],
            "baseline_median": b["concrete_char_per_100"]["median"],
            "suggested_threshold": f"< {max(2.0, round(s['concrete_char_per_100']['p10'] * 0.7, 2))}/百字",
        },
        {
            "code": "tame_putdown_closure",
            "label": "套路轻放收尾（弯腰/轻轻合上/放回盘里等模板动作）",
            "feature": "tame_putdown_flag",
            "vfse_median": s["tame_putdown_flag"]["median"],
            "vfse_p90": s["tame_putdown_flag"]["p90"],
            "baseline_median": b["tame_putdown_flag"]["median"],
            "suggested_threshold": "== 1",
        },
    ]
    return candidates


def build_audit(
    vfse_corpus_path: Path = DEFAULT_VFSE_CORPUS,
    baseline_root: Path | None = None,
) -> dict:
    b_root = resolve_baseline_root(baseline_root)
    vfse_train = load_vfse_poems(vfse_corpus_path, "train")
    vfse_held = load_vfse_poems(vfse_corpus_path, "held_out")
    baselines = {key: load_baseline_poems(key, b_root, "train") for key in BASELINE_POETS}

    vfse_train_prof = summarize_corpus([p["text"] for p in vfse_train], ids=[p["poem_id"] for p in vfse_train])
    vfse_held_prof = summarize_corpus([p["text"] for p in vfse_held], ids=[p["poem_id"] for p in vfse_held])
    baseline_profs = {
        key: summarize_corpus([p["text"] for p in poems], ids=[p["poem_id"] for p in poems])
        for key, poems in baselines.items()
    }
    pooled_texts = [p["text"] for poems in baselines.values() for p in poems]
    pooled_prof = summarize_corpus(pooled_texts)

    feature_rows = _analyze_features(vfse_train_prof, baseline_profs, pooled_prof)
    ranked_vs_all = sorted(
        feature_rows,
        key=lambda row: (row["vfse_vs_all_separation"], row["min_pairwise_separation"]),
        reverse=True,
    )
    ranked_min_pair = sorted(
        feature_rows,
        key=lambda row: (row["min_pairwise_separation"], row["vfse_vs_all_separation"]),
        reverse=True,
    )

    vfse_train_texts = [p["text"] for p in vfse_train]
    distinctive_vs_all = distinctive_terms(vfse_train_texts, pooled_texts, n=2, top=30, min_count=2)
    distinctive_vs_poets = {
        key: distinctive_terms(
            vfse_train_texts,
            [p["text"] for p in baselines[key]],
            n=2,
            top=20,
            min_count=2,
        )
        for key in BASELINE_POETS
    }

    band_weights = _recommend_band_weights(feature_rows)
    anti_slop = _build_anti_slop_candidates(vfse_train_prof, pooled_prof)

    return {
        "schema_version": "vfse-v2-metric-audit-v1",
        "vfse_corpus_path": str(vfse_corpus_path),
        "baseline_root": str(b_root),
        "counts": {
            "vfse_v2_train": len(vfse_train),
            "vfse_v2_held_out": len(vfse_held),
            "baselines_train": {key: len(poems) for key, poems in baselines.items()},
            "baselines_pooled_train": len(pooled_texts),
        },
        "lexicons": {
            "everyday_object_terms": list(EVERYDAY_OBJECT_TERMS),
            "metapoetic_terms": list(METAPOETIC_TERMS),
            "copula_equation_markers": list(COPULA_EQUATION_MARKERS),
            "first_person_identity_markers": list(FIRST_PERSON_IDENTITY_MARKERS),
            "twist_marker_pattern": TWIST_MARKER_RE.pattern,
        },
        "profiles": {
            "vfse_v2_train": {"n": vfse_train_prof["n"], "summary": vfse_train_prof["summary"]},
            "vfse_v2_held_out": {"n": vfse_held_prof["n"], "summary": vfse_held_prof["summary"]},
            "baselines_pooled": {"n": pooled_prof["n"], "summary": pooled_prof["summary"]},
            **{key: {"n": prof["n"], "summary": prof["summary"]} for key, prof in baseline_profs.items()},
        },
        "feature_analysis": feature_rows,
        "top_separating_vs_all": [
            {
                "feature": r["feature"],
                "label": r["label"],
                "is_candidate": r["is_candidate"],
                "vfse_vs_all_auc": r["vfse_vs_all_auc"],
                "vfse_vs_all_separation": r["vfse_vs_all_separation"],
                "min_pairwise_separation": r["min_pairwise_separation"],
                "direction_vs_all": r["direction_vs_all"],
                "vfse_within_relative_iqr": r["vfse_within_relative_iqr"],
            }
            for r in ranked_vs_all[:25]
        ],
        "top_separating_min_pairwise": [
            {
                "feature": r["feature"],
                "label": r["label"],
                "min_pairwise_separation": r["min_pairwise_separation"],
                "vfse_vs_all_auc": r["vfse_vs_all_auc"],
                "vfse_within_relative_iqr": r["vfse_within_relative_iqr"],
            }
            for r in ranked_min_pair[:20]
        ],
        "distinctive_bigrams": {
            "vs_all_baselines": distinctive_vs_all,
            "vs_each_poet": distinctive_vs_poets,
        },
        "recommended_band_weights": band_weights,
        "anti_slop_candidates": anti_slop,
    }


def _fmt(value: float) -> str:
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.3f}"


def write_markdown(report: dict, path: Path) -> None:
    counts = report["counts"]
    profiles = report["profiles"]
    by_feat = {row["feature"]: row for row in report["feature_analysis"]}

    lines = [
        "# VFSE-V2 语料离线风格审计报告",
        "",
        "本报告仅执行离线统计（零 API 调用），对比 `vfse_v2` 训练集（24 首）与海子、北岛、舒婷训练集短诗的表面分布特征与词项特征。",
        "",
        "## 1. 语料规模",
        "",
        "| 语料 | Split | 篇数 |",
        "|---|---|---:|",
        f"| VFSE-V2 目标诗人 | train | {counts['vfse_v2_train']} |",
        f"| VFSE-V2 目标诗人 | held_out (仅留出参考) | {counts['vfse_v2_held_out']} |",
    ]
    for key, meta in BASELINE_POETS.items():
        lines.append(f"| {meta['name']} | train (≤60行) | {counts['baselines_train'][key]} |")
    lines.append(f"| 三位基线诗人合计 | train | {counts['baselines_pooled_train']} |")

    lines += [
        "",
        "## 2. 最能区分 VFSE-V2 与三位基线诗人的特征（按总分离度排序 Top 25）",
        "",
        "| 特征 | 类别 | AUC(vs 全基线) | 分离度 max(AUC,1-AUC) | 最小单诗人分离度 | 方向 | VFSE 相对 IQR | VFSE 中位 (p10—p90) |",
        "|---|---|---:|---:|---:|---|---:|---|",
    ]
    for item in report["top_separating_vs_all"]:
        row = by_feat[item["feature"]]
        s = row["vfse_summary"]
        tag = "新增候选" if row["is_candidate"] else "基础52维"
        lines.append(
            f"| {row['label']} (`{row['feature']}`) | {tag} | {row['vfse_vs_all_auc']:.3f} | "
            f"{row['vfse_vs_all_separation']:.3f} | {row['min_pairwise_separation']:.3f} | "
            f"{row['direction_vs_all']} | {row['vfse_within_relative_iqr']:.2f} | "
            f"{_fmt(s['median'])} ({_fmt(s['p10'])}—{_fmt(s['p90'])}) |"
        )

    lines += [
        "",
        "## 3. 核心特征跨诗人中位数对比（VFSE-V2 vs 海子 / 北岛 / 舒婷）",
        "",
        "| 特征 | VFSE-V2 中位 (p10—p90) | 海子中位 | 北岛中位 | 舒婷中位 | 三诗人中最小分离度 |",
        "|---|---|---|---|---|---:|",
    ]
    key_features = [
        "total_lines", "total_han_chars", "stanza_count", "median_line_length",
        "line_length_cv", "short_line_rate", "long_line_rate",
        "line_end_punct_rate", "line_end_period_rate", "mid_line_comma_rate",
        "unpunctuated_break_rate", "comma_per_line",
        "copula_equation_rate", "copula_per_100", "first_person_identity_rate",
        "twist_marker_rate", "everyday_object_per_100", "metapoetic_per_100",
        "concrete_char_per_100", "abstract_per_100", "generic_per_100",
        "connective_per_100", "simile_per_100", "primal_per_100",
        "char_ttr", "hapax_ratio", "last_line_length", "summary_ending_flag",
    ]
    for feat in key_features:
        row = by_feat[feat]
        vs = row["vfse_summary"]
        vp = row["vs_poets"]
        lines.append(
            f"| {row['label']} (`{feat}`) | {_fmt(vs['median'])} ({_fmt(vs['p10'])}—{_fmt(vs['p90'])}) | "
            f"{_fmt(vp['haizi']['median'])} | {_fmt(vp['beidao']['median'])} | {_fmt(vp['shuting']['median'])} | "
            f"{row['min_pairwise_separation']:.3f} |"
        )

    lines += [
        "",
        "## 4. 新增 10 个候选特征完整审计（含分位数 p10/p25/p50/p75/p90）",
        "",
        "| 候选特征 | p10 | p25 | 中位数 | p75 | p90 | 相对 IQR | AUC(vs 全基线) | vs 海子 | vs 北岛 | vs 舒婷 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for feat in CANDIDATE_FEATURES:
        row = by_feat[feat]
        s = row["vfse_summary"]
        vp = row["vs_poets"]
        lines.append(
            f"| {row['label']} (`{feat}`) | {_fmt(s['p10'])} | {_fmt(s['p25'])} | {_fmt(s['median'])} | "
            f"{_fmt(s['p75'])} | {_fmt(s['p90'])} | {row['vfse_within_relative_iqr']:.2f} | "
            f"{row['vfse_vs_all_auc']:.3f} | {vp['haizi']['auc']:.3f} | {vp['beidao']['auc']:.3f} | {vp['shuting']['auc']:.3f} |"
        )

    lines += [
        "",
        "## 5. Monroe et al. Dirichlet Log-Odds 区分性字符二元组（min_count=2）",
        "",
    ]
    pos_all = report["distinctive_bigrams"]["vs_all_baselines"]["positive"]
    neg_all = report["distinctive_bigrams"]["vs_all_baselines"]["negative"]
    lines.append(
        "- **VFSE-V2 高频特征二元组（vs 三位基线合并）**："
        + "、".join(f"{r['term']}({r['target_count']}/{r['baseline_count']}, z={r['log_odds_z']:.2f})" for r in pos_all[:25])
    )
    lines.append(
        "- **相对基线明显稀缺的二元组**："
        + "、".join(f"{r['term']}({r['target_count']}/{r['baseline_count']}, z={r['log_odds_z']:.2f})" for r in neg_all[:15])
    )
    for key, meta in BASELINE_POETS.items():
        pos_p = report["distinctive_bigrams"]["vs_each_poet"][key]["positive"][:15]
        lines.append(
            f"- **VFSE-V2 vs {meta['name']}**："
            + "、".join(f"{r['term']}(z={r['log_odds_z']:.2f})" for r in pos_p)
        )

    lines += [
        "",
        "## 6. 推荐 Phase 2 `BAND_WEIGHTS`（按跨诗人最小分离度 × 内部稳定性加权）",
        "",
        "| 特征 | 推荐权重 | VFSE 带 [p10, p90] | 中位数 | 最小单诗人分离度 | 相对 IQR |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for feat, weight in report["recommended_band_weights"].items():
        row = by_feat[feat]
        s = row["vfse_summary"]
        lines.append(
            f"| `{feat}` ({row['label']}) | {weight:.4f} | [{_fmt(s['p10'])}, {_fmt(s['p90'])}] | "
            f"{_fmt(s['median'])} | {row['min_pairwise_separation']:.3f} | {row['vfse_within_relative_iqr']:.2f} |"
        )

    lines += [
        "",
        "## 7. 推荐反套路 / 反散文诊断（Anti-Slop Candidates）",
        "",
        "| 规则码 | 说明 | 特征 | VFSE 中位 | VFSE p90 | 基线中位 | 建议触发阈值 |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for item in report["anti_slop_candidates"]:
        lines.append(
            f"| `{item['code']}` | {item['label']} | `{item['feature']}` | "
            f"{_fmt(item['vfse_median'])} | {_fmt(item['vfse_p90'])} | {_fmt(item['baseline_median'])} | "
            f"{item['suggested_threshold']} |"
        )

    lines += [
        "",
        "## 8. 审计备忘（Phase 2 约束）",
        "",
        "- `VFSE-V2` 训练集篇幅极短（仅 2—11 行、约 15—80 字），`char_ttr` 与 `hapax_ratio` 天然偏高，部分受短文本长度效应影响，赋权时需与结构/句法特征配合。",
        "- `VFSE-V2` 中 36 首绝大多数为无句号短行、行内逗号顿挫（如“流云，是天空的碎片”），行末句号率极低；生成稿若每行以句号收尾即偏离该诗集排版与呼吸习惯。",
        "- 训练集与留出集按 `poem_id` SHA-256 严格 24/12 切分，留出集仅在报告第 1 节记录篇数，不参与任何权重拟合。",
        "",
    ]

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="VFSE-V2 语料离线风格审计")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_VFSE_CORPUS)
    parser.add_argument("--baseline-root", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args()

    report = build_audit(args.corpus, args.baseline_root)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report, args.md_out)

    print(f"Counts: {report['counts']}")
    print(f"Wrote JSON: {args.json_out}")
    print(f"Wrote Markdown: {args.md_out}")
    print("Top separating features vs all baselines:")
    for row in report["top_separating_vs_all"][:12]:
        print(
            f"  {row['feature']} ({row['label']}): "
            f"AUC={row['vfse_vs_all_auc']:.3f}, sep={row['vfse_vs_all_separation']:.3f}, "
            f"min_pair={row['min_pairwise_separation']:.3f}, iqr={row['vfse_within_relative_iqr']:.2f}"
        )


if __name__ == "__main__":
    main()
