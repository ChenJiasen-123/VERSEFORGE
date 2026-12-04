"""Deterministic, offline poetry-style metrics (vfse-v2-poetry-style-v1).

Tailored empirically from ``experiments/vfse_v2_ga/METRIC_AUDIT.md`` for short,
epigrammatic, everyday-metaphor / metapoetic modern Chinese poetry.

Combines three complementary signals computed strictly from the active
reference set:
1. Empirical corpus-band alignment across 17 audited brevity, definitional-copula,
   everyday-object, metapoetic, twist, and punctuation features;
2. Leave-one-out calibrated character 1-2 gram sublinear TF-IDF similarity;
3. Pairwise structural profile similarity minus tailored anti-slop diagnostics.
"""
from __future__ import annotations

import math
import re
import statistics
from functools import lru_cache

from experiments.reverse_prompt_engineering.metrics import (
    _quantile,
    compare_profiles,
    copy_diagnostics,
    han_only,
    longest_common_substring_length,
    nonempty_lines,
    profile,
    prompt_similarity,
    rouge1_char,
    stanza_line_counts,
)
from poetry_agent.style import similarity as ngram_sim
from poetry_agent.style import stylometry
from .audit_corpus import ALL_LABELS, extended_profile


FEATURE_SCHEMA = "vfse-v2-poetry-style-v8"

# Compressed 8 orthogonal human-aligned stylometry features (sum = 1.00),
# grounded in panel_lab statistical audit (LOO AUC improved after removing 5 collinear pairs)
# and human blind-test Spearman alignment (twist, copula, identity, concise clauses).
BAND_WEIGHTS = {
    "total_han_chars": 0.18,
    "copula_equation_rate": 0.16,
    "clause_mean_length": 0.15,
    "core_lexical_focus": 0.14,
    "everyday_object_per_100": 0.12,
    "twist_marker_rate": 0.11,
    "first_person_identity_rate": 0.07,
    "simile_stanza_rate": 0.07,
}

MIN_FEATURE_SCALES = {
    "total_han_chars": 6.0,
    "total_lines": 1.0,
    "stanza_count": 0.5,
    "core_lexical_focus": 0.03,
    "core_motif_span": 0.10,
    "mid_stanza_novelty": 0.08,
    "char_ttr": 0.05,
    "copula_equation_rate": 0.15,
    "copula_per_100": 1.2,
    "everyday_object_per_100": 2.0,
    "metapoetic_per_100": 2.0,
    "twist_marker_rate": 0.12,
    "first_person_identity_rate": 0.12,
    "unpunctuated_break_rate": 0.10,
    "line_end_punct_rate": 0.10,
    "mid_line_comma_rate": 0.12,
    "comma_per_line": 0.15,
    "line_length_cv": 0.06,
    "clause_mean_length": 1.0,
    "line_end_period_rate": 0.08,
    "long_line_rate": 0.06,
    "abstract_per_100": 1.2,
    "connective_per_100": 0.8,
    "dash_ellipsis_per_100": 0.4,
    "concrete_char_per_100": 2.5,
    "repeated_line_rate": 0.06,
    "anaphora_rate": 0.06,
    "stanza_head_clone_rate": 0.08,
    "mid_line_space_rate": 0.08,
    "simile_stanza_rate": 0.10,
    "tame_putdown_flag": 0.20,
}

_GRAND_MELODRAMA_RE = re.compile(
    r"苍穹|史诗|宿命|悲壮|咆哮|深渊|永恒的|万古|洪荒|浩瀚无垠|铁与血|废墟之上|祭坛|神明"
)
_CHICKEN_SOUP_CLICHE_RE = re.compile(
    r"治愈|烟火气?|人间值得|温柔以待|奔赴山海|星辰大海|岁月静好|不负韶华|满天星辰|心之所向|终有回响|被世界温柔"
)
_IMPLICIT_LEAP_RE = re.compile(
    r"[\u3400-\u9fff]成(?![功熟就实绩效长立果都])|化[作为]|变[成作]|当[成作]|"
    r"把[\u3400-\u9fff]{1,8}(?:当|看|算|读|写|折|揉|卷|踩|晃|烤|穿|咽|吞|锯|擦|照|渡)|"
    r"沉进|退进|退潮|咽下|吞下|长出|站立|站起来|学会|醒来|翻个身|发芽|亮着"
)
_PROSE_CONNECTIVE_RE = re.compile(r"因为|所以|因此|由于|于是|然而|但是|并且|而且|虽然|可是")
_DASH_ELLIPSIS_TOKEN_RE = re.compile(r"—{2,}|…{2,}|\.{3,}")
_SIMILE_TOKEN_RE = re.compile(r"像|如同|犹如|仿佛|宛如")
_LITERARY_MOOD_CLICHE_RE = re.compile(
    r"练习平衡|陌生人的余温|未说完的话|各自上升|各自变轻|静默的证人|仓促的判决|时间的褶皱|被按成静音|"
    r"轻轻地|悄悄地|静静地|温柔地|不是失去|有了方向|薄成一片|排队握手"
)


@lru_cache(maxsize=32)
def _build_reference_model(ref_tuple: tuple[str, ...]) -> dict:
    ref_profiles = [profile(text) for text in ref_tuple]
    stylo_profiles = [extended_profile(text) for text in ref_tuple]
    bands = {}
    all_keys = set(BAND_WEIGHTS) | {
        "line_end_period_rate",
        "long_line_rate",
        "abstract_per_100",
        "connective_per_100",
        "dash_ellipsis_per_100",
        "concrete_char_per_100",
        "repeated_line_rate",
        "anaphora_rate",
        "stanza_head_clone_rate",
        "mid_line_space_rate",
        "simile_stanza_rate",
        "tame_putdown_flag",
        "median_line_length",
        "mean_line_length",
        "line_end_function_rate",
        "function_char_ratio",
        "mid_stanza_novelty",
        "core_motif_span",
    }
    for feat in all_keys:
        vals = sorted(float(sp[feat]) for sp in stylo_profiles)
        p10 = _quantile(vals, 0.10)
        p25 = _quantile(vals, 0.25)
        med = _quantile(vals, 0.50)
        p75 = _quantile(vals, 0.75)
        p90 = _quantile(vals, 0.90)
        iqr = p75 - p25
        sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        scale = max(iqr / 1.349, sd, MIN_FEATURE_SCALES.get(feat, 0.05))
        bands[feat] = {
            "p10": p10,
            "p25": p25,
            "median": med,
            "p75": p75,
            "p90": p90,
            "iqr": iqr,
            "sd": sd,
            "scale": scale,
        }
    tfidf_index = ngram_sim.Index(list(ref_tuple), ns=(1, 2), sublinear=True, han=True)
    if len(ref_tuple) > 1:
        loo_scores = []
        for i in range(len(ref_tuple)):
            others = [
                ngram_sim.cosine(tfidf_index.vectors[i], tfidf_index.vectors[j])
                for j in range(len(ref_tuple))
                if j != i
            ]
            loo_scores.append(0.5 * (sum(others) / len(others) + max(others)))
        tfidf_anchor = max(0.03, _quantile(sorted(loo_scores), 0.85) * 1.12)
    else:
        tfidf_anchor = 1.0
    return {
        "ref_profiles": ref_profiles,
        "stylo_profiles": stylo_profiles,
        "bands": bands,
        "tfidf_index": tfidf_index,
        "tfidf_anchor": tfidf_anchor,
    }


def _anti_slop_diagnostics(text: str, gen_stylo: dict, bands: dict) -> dict:
    """Detect prose punctuation, bloated length, missing metaphor leaps, and clichés."""
    penalty = 0.0
    flags = []

    period_rate = float(gen_stylo.get("line_end_period_rate", 0.0))
    if period_rate > 0.0:
        p = min(0.22, 0.06 + 0.20 * period_rate)
        penalty += p
        flags.append(f"prose_period_endings(period_rate={period_rate:.2f})")

    total_han = float(gen_stylo.get("total_han_chars", 0))
    total_lines = float(gen_stylo.get("total_lines", 0))
    if total_han > 100 or total_lines > 12:
        han_over = max(0.0, total_han - 100.0) / 80.0
        line_over = max(0.0, total_lines - 12.0) / 6.0
        p = min(0.15, 0.05 + 0.08 * max(han_over, line_over))
        penalty += p
        flags.append(f"bloated_length_sprawl(han={int(total_han)},lines={int(total_lines)})")

    long_rate = float(gen_stylo.get("long_line_rate", 0.0))
    if long_rate > 0.15:
        p = min(0.09, 0.03 + 0.12 * (long_rate - 0.15))
        penalty += p
        flags.append(f"long_line_prose_drift(long_rate={long_rate:.2f})")

    copula_eq = float(gen_stylo.get("copula_equation_rate", 0.0))
    simile_stanza = float(gen_stylo.get("simile_stanza_rate", 0.0))
    twist_rate = float(gen_stylo.get("twist_marker_rate", 0.0))
    implicit_leap = bool(_IMPLICIT_LEAP_RE.search(text))
    if copula_eq == 0.0 and simile_stanza == 0.0 and twist_rate == 0.0 and not implicit_leap:
        penalty += 0.04
        flags.append("missing_metaphor_leap(no_copula_simile_or_twist)")

    melodrama_hits = len(_GRAND_MELODRAMA_RE.findall(text))
    if melodrama_hits >= 2:
        p = min(0.08, 0.04 * melodrama_hits)
        penalty += p
        flags.append(f"grand_melodrama_inflation(hits={melodrama_hits})")

    cliche_hits = len(_CHICKEN_SOUP_CLICHE_RE.findall(text))
    if cliche_hits:
        p = min(0.08, 0.04 * cliche_hits)
        penalty += p
        flags.append(f"web_chicken_soup_cliche(hits={cliche_hits})")

    rep_rate = float(gen_stylo.get("repeated_line_rate", 0.0))
    ana_rate = float(gen_stylo.get("anaphora_rate", 0.0))
    if rep_rate > 0.15 or ana_rate > 0.50:
        p = min(0.12, 0.06 + 0.10 * max(0.0, rep_rate - 0.15, ana_rate - 0.50))
        penalty += p
        flags.append(f"mechanical_line_repetition(rep={rep_rate:.2f},anaphora={ana_rate:.2f})")

    clone_rate = float(gen_stylo.get("stanza_head_clone_rate", 0.0))
    if clone_rate >= 0.50 and len(stanza_line_counts(text)) >= 3:
        penalty += 0.08
        flags.append(f"stanza_head_template_cloning(rate={clone_rate:.2f})")

    prose_conn_hits = len(_PROSE_CONNECTIVE_RE.findall(text))
    if prose_conn_hits >= 2:
        p = min(0.08, 0.03 + 0.02 * (prose_conn_hits - 1))
        penalty += p
        flags.append(f"explanatory_connectives(hits={prose_conn_hits})")

    mid_space = float(gen_stylo.get("mid_line_space_rate", 0.0))
    if mid_space > 0.25:
        p = min(0.08, 0.03 + 0.10 * (mid_space - 0.25))
        penalty += p
        flags.append(f"telegraph_mid_line_spacing(rate={mid_space:.2f})")

    if float(gen_stylo.get("tame_putdown_flag", 0.0)) >= 1.0:
        penalty += 0.05
        flags.append("tame_putdown_closure")

    dash_tokens = len(_DASH_ELLIPSIS_TOKEN_RE.findall(text))
    if dash_tokens >= 2:
        penalty += min(0.08, 0.03 * dash_tokens)
        flags.append(f"dash_ellipsis_overuse(tokens={dash_tokens})")

    simile_hits = len(_SIMILE_TOKEN_RE.findall(text))
    if simile_hits >= 2:
        penalty += min(0.08, 0.04 * (simile_hits - 1))
        flags.append(f"simile_crutch_overuse(hits={simile_hits})")

    mood_hits = len(_LITERARY_MOOD_CLICHE_RE.findall(text))
    if mood_hits >= 1:
        penalty += min(0.08, 0.04 * mood_hits)
        flags.append(f"literary_youth_mood_cliche(hits={mood_hits})")

    return {"penalty": min(0.35, penalty), "flags": flags}


def style_similarity(generated_text: str, reference_texts: list[str]) -> dict:
    if not reference_texts:
        raise ValueError("style_similarity 需要至少一篇参考文本")
    ref_tuple = tuple(reference_texts)
    model = _build_reference_model(ref_tuple)
    gen = profile(generated_text)
    gen_stylo = extended_profile(generated_text)

    rows = []
    component_rows = []
    for index, ref_prof in enumerate(model["ref_profiles"], 1):
        result = compare_profiles(gen, ref_prof)
        rows.append({
            "reference": index,
            "score": round(result["score"], 4),
            "components": {k: round(v, 6) for k, v in result["components"].items()},
        })
        component_rows.append(result["components"])
    pairwise_scores = [row["score"] for row in rows]
    mean_components = {
        key: round(sum(row[key] for row in component_rows) / len(component_rows), 6)
        for key in component_rows[0]
    }
    pairwise_mean = (sum(pairwise_scores) / len(pairwise_scores)) / 100.0

    bands = model["bands"]
    band_components = {}
    for feat in tuple(BAND_WEIGHTS) + ("mid_stanza_novelty", "core_motif_span"):
        if feat in band_components:
            continue
        b = bands[feat]
        val = float(gen_stylo[feat])
        if b["p25"] <= val <= b["p75"]:
            z = 0.20 * abs(val - b["median"]) / b["scale"]
        else:
            edge = b["p25"] if val < b["p25"] else b["p75"]
            z = 0.20 * abs(edge - b["median"]) / b["scale"] + abs(val - edge) / b["scale"]
        band_components[feat] = round(math.exp(-0.5 * z * z), 6)
    band_sim = sum(BAND_WEIGHTS[k] * band_components[k] for k in BAND_WEIGHTS) / sum(BAND_WEIGHTS.values())

    tfidf_sims = model["tfidf_index"].similarity(generated_text)
    raw_tfidf = 0.5 * (sum(tfidf_sims) / len(tfidf_sims) + max(tfidf_sims))
    tfidf_sim = min(1.0, raw_tfidf / model["tfidf_anchor"])

    slop = _anti_slop_diagnostics(generated_text, gen_stylo, bands)
    composite = max(0.0, min(1.0, 0.52 * band_sim + 0.26 * tfidf_sim + 0.22 * pairwise_mean - slop["penalty"]))
    score = 100.0 * composite
    if any(generated_text == ref for ref in ref_tuple):
        score = 100.0

    return {
        "score": round(score, 4),
        "mean": round(sum(pairwise_scores) / len(pairwise_scores), 4),
        "max": round(max(pairwise_scores), 4),
        "min": round(min(pairwise_scores), 4),
        "std": round(statistics.pstdev(pairwise_scores), 4) if len(pairwise_scores) > 1 else 0.0,
        "corpus_band_score": round(100.0 * band_sim, 4),
        "tfidf_lexical_score": round(100.0 * tfidf_sim, 4),
        "pairwise_profile_score": round(100.0 * pairwise_mean, 4),
        "anti_slop_penalty": round(100.0 * slop["penalty"], 4),
        "anti_slop_flags": slop["flags"],
        "band_components": band_components,
        "per_reference": rows,
        "mean_components": mean_components,
        "feature_schema": FEATURE_SCHEMA,
        "notes": (
            "满分100；vfse-v2-poetry-style-v7 复用海子的行序敏感推进度信号（mid_stanza_novelty 与 "
            "core_motif_span），并融合极简短制密度（~4行/25字）、判断等式喻、趣味反转标尺与无句号短行呼吸；"
            "不设消极字面词表扣分以保留欲扬先抑空间，并严惩行末句号切分散文化、多次‘像/如同’明喻拐杖、文艺腔套词与篇幅膨胀。"
        ),
    }


_METAPOETIC_CLICHE_RE = re.compile(r"词语|句子|短句|标点|逗号|句号|断行|韵脚|诗行|写成|正文")
_COPULA_OPENER_RE = re.compile(r"^[^，。！？]{1,14}(?:就|不过|只不过)?是(?!否|不)")
_LUMINOUS_ENDING_RE = re.compile(r"光|亮|星|灯|暖|阳|晨|日出|微芒|火苗|萤|明晃|放晴|晴朗")
_PETTY_ROLEPLAY_RE = re.compile(r"退休|辞职|办入住|房租|值班|候车员|打卡|履历|说明书")


def cross_topic_pattern_diagnostics(poems: list[str]) -> dict:
    """Detect candidate-level cross-topic template cloning (metapoetic, X是Y openers, luminous endings, sprawl, similes & petty roleplay)."""
    valid_poems = [p for p in poems if isinstance(p, str) and p.strip()]
    count = len(valid_poems)
    if count == 0:
        return {
            "poem_count": 0,
            "metapoetic_topic_rate": 0.0,
            "copula_opening_rate": 0.0,
            "luminous_ending_rate": 0.0,
            "simile_topic_rate": 0.0,
            "petty_roleplay_hits": 0,
            "mean_han": 0.0,
            "median_lines": 0.0,
            "metapoetic_penalty": 0.0,
            "copula_opening_penalty": 0.0,
            "luminous_ending_penalty": 0.0,
            "length_sprawl_penalty": 0.0,
            "simile_topic_penalty": 0.0,
            "petty_roleplay_penalty": 0.0,
            "total_penalty": 0.0,
            "flags": [],
        }

    metapoetic_hits = sum(1 for p in valid_poems if _METAPOETIC_CLICHE_RE.search(p))
    simile_topic_hits = sum(1 for p in valid_poems if _SIMILE_TOKEN_RE.search(p))
    roleplay_hits = sum(1 for p in valid_poems if _PETTY_ROLEPLAY_RE.search(p))
    copula_openers = 0
    luminous_hits = 0
    han_lengths = []
    line_counts = []
    for p in valid_poems:
        lines = nonempty_lines(p)
        line_counts.append(len(lines))
        han_lengths.append(len(han_only(p)))
        if lines and _COPULA_OPENER_RE.match(lines[0]):
            copula_openers += 1
        tail = "\n".join(lines[-2:]) if lines else ""
        if tail and _LUMINOUS_ENDING_RE.search(tail):
            luminous_hits += 1

    meta_rate = metapoetic_hits / count
    copula_rate = copula_openers / count
    luminous_rate = luminous_hits / count
    simile_topic_rate = simile_topic_hits / count
    mean_han = statistics.mean(han_lengths)
    median_lines = statistics.median(line_counts)
    flags = []

    meta_penalty = 0.0
    if count >= 3 and meta_rate > 0.50:
        meta_penalty = round(min(6.0, (meta_rate - 0.50) * 12.0), 4)
        flags.append(f"metapoetic_cross_topic_overuse({metapoetic_hits}/{count})")

    copula_penalty = 0.0
    if count >= 4 and copula_rate >= 0.80:
        copula_penalty = round(2.0 if copula_rate < 0.99 else 3.5, 4)
        flags.append(f"copula_opening_monotony({copula_openers}/{count})")

    luminous_penalty = 0.0
    if count >= 4 and luminous_rate >= 0.60:
        luminous_penalty = round(min(4.5, (luminous_rate - 0.50) * 9.0), 4)
        flags.append(f"luminous_ending_monotony({luminous_hits}/{count})")

    sprawl_penalty = 0.0
    if count >= 4 and (mean_han > 50.0 or median_lines >= 7.0):
        sprawl_penalty = round(
            min(4.0, max(0.0, (mean_han - 50.0) * 0.12) + max(0.0, (median_lines - 6.5) * 1.0)),
            4,
        )
        flags.append(f"verbose_narrative_sprawl(mean_han={mean_han:.1f},med_lines={median_lines:.1f})")

    simile_topic_penalty = 0.0
    if count >= 4 and simile_topic_rate >= 0.50:
        simile_topic_penalty = round(min(3.5, (simile_topic_rate - 0.40) * 6.0), 4)
        flags.append(f"simile_cross_topic_overuse({simile_topic_hits}/{count})")

    roleplay_penalty = 0.0
    if count >= 3 and roleplay_hits >= 2:
        roleplay_penalty = round(min(4.0, roleplay_hits * 1.25), 4)
        flags.append(f"petty_roleplay_cliche({roleplay_hits}/{count})")

    total_penalty = round(
        meta_penalty + copula_penalty + luminous_penalty + sprawl_penalty + simile_topic_penalty + roleplay_penalty,
        4,
    )
    return {
        "poem_count": count,
        "metapoetic_topic_rate": round(meta_rate, 4),
        "copula_opening_rate": round(copula_rate, 4),
        "luminous_ending_rate": round(luminous_rate, 4),
        "simile_topic_rate": round(simile_topic_rate, 4),
        "petty_roleplay_hits": roleplay_hits,
        "mean_han": round(mean_han, 2),
        "median_lines": round(float(median_lines), 2),
        "metapoetic_penalty": meta_penalty,
        "copula_opening_penalty": copula_penalty,
        "luminous_ending_penalty": luminous_penalty,
        "length_sprawl_penalty": sprawl_penalty,
        "simile_topic_penalty": simile_topic_penalty,
        "petty_roleplay_penalty": roleplay_penalty,
        "total_penalty": total_penalty,
        "flags": flags,
    }


def corpus_stylometry_summary(reference_texts: list[str]) -> dict:
    """Anonymous quantitative distribution summary of the reference set for prompting/analysis."""
    if not reference_texts:
        return {}
    model = _build_reference_model(tuple(reference_texts))
    bands = model["bands"]
    selected = tuple(BAND_WEIGHTS.keys()) + (
        "line_end_period_rate",
        "long_line_rate",
        "abstract_per_100",
        "connective_per_100",
        "concrete_char_per_100",
        "median_line_length",
    )
    seen = set()
    ordered = [k for k in selected if not (k in seen or seen.add(k))]
    return {
        key: {
            "p10": round(bands[key]["p10"], 3),
            "median": round(bands[key]["median"], 3),
            "p90": round(bands[key]["p90"], 3),
        }
        for key in ordered
        if key in bands
    }


def diagnose_poem_vs_corpus(generated_text: str, reference_texts: list[str]) -> dict:
    """Return concrete surface deviations between one generated poem and reference bands."""
    if not reference_texts:
        return {"deviations": [], "anti_slop_flags": []}
    model = _build_reference_model(tuple(reference_texts))
    bands = model["bands"]
    gp = extended_profile(generated_text)
    deviations = []
    for feat in BAND_WEIGHTS:
        b = bands[feat]
        val = float(gp[feat])
        label = ALL_LABELS.get(feat, stylometry.FEATURE_LABELS.get(feat, feat))
        if val < b["p10"]:
            deviations.append(f"{label}偏低（生成 {val:.2f} < 参考p10 {b['p10']:.2f}，中位数 {b['median']:.2f}）")
        elif val > b["p90"]:
            deviations.append(f"{label}偏高（生成 {val:.2f} > 参考p90 {b['p90']:.2f}，中位数 {b['median']:.2f}）")
    slop = _anti_slop_diagnostics(generated_text, gp, bands)
    return {"deviations": deviations[:6], "anti_slop_flags": slop["flags"]}


def reference_diversity(reference_texts: list[str]) -> dict:
    """Pairwise reference similarity, useful to show that references are not copies."""
    scores = []
    for i in range(len(reference_texts)):
        for j in range(i + 1, len(reference_texts)):
            scores.append(style_similarity(reference_texts[i], [reference_texts[j]])["score"])
    return {
        "pairs": len(scores),
        "mean_style_similarity": round(sum(scores) / len(scores), 4) if scores else None,
        "max_style_similarity": round(max(scores), 4) if scores else None,
        "min_style_similarity": round(min(scores), 4) if scores else None,
    }
