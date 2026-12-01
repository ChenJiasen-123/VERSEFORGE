"""Paired v4/v5 style evaluation for saved Expand-v1 benchmark anchors.

This reuses the existing C-group anchors and v4 poems. It generates only the
v5 poems and their per-poem anonymous judgments; it never expands or compares
poems with extra AB/BA calls.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.reverse_prompt_engineering import evaluator, expansion_ga, generator, metrics
from experiments.reverse_prompt_engineering.config import load_config
from experiments.reverse_prompt_engineering.corpus import load_selection
from experiments.reverse_prompt_engineering.llm import BudgetExhausted, JsonlLedger, make_live_llms
from poetry_agent.style.corpus import digest, write as atomic_write


RUN_DIR = Path(__file__).resolve().parent
SOURCE_DIR = ROOT / "experiments/reverse_prompt_engineering/runs/live-haizi-expand-v1-v5score-01"
SOURCE_BENCHMARK = SOURCE_DIR / "benchmark/benchmark.json"
SOURCE_MANIFEST = SOURCE_DIR / "run.json"
SOURCE_REPORT = SOURCE_DIR / "expand_report.json"
V5_PROMPT_PATH = ROOT / "experiments/reverse_prompt_engineering/runs/live-haizi-v5-emotion-01/final_prompt.txt"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_inputs(cfg: dict, selection: dict, source_manifest: dict, benchmark: dict,
                 v4_prompt: str, v5_prompt: str) -> dict:
    current_style_v4 = (ROOT / "experiments/reverse_prompt_engineering/optimal_style_prompt_v4.txt").read_text(encoding="utf-8").strip()
    if source_manifest.get("mode") != "live":
        raise ValueError("源 Expand-v1 run 不是 live 运行")
    if source_manifest.get("evaluation") != cfg["evaluation"]:
        raise ValueError("当前 evaluation 配置与源 run manifest 不一致")
    if source_manifest.get("generation") != cfg["generation"]:
        raise ValueError("当前 generation 配置与源 run manifest 不一致")
    if source_manifest.get("rubric_version") != cfg["evaluation"]["rubric_version"]:
        raise ValueError("当前 rubric 与源 run manifest 不一致")
    selection_hash = digest(selection)
    if source_manifest.get("selection_sha256") != selection_hash:
        raise ValueError("当前语料选集与源 run manifest 不一致")
    v4_hash = sha256_bytes(v4_prompt.encode("utf-8"))
    if v4_hash != source_manifest.get("locked_step3_prompt_sha256"):
        raise ValueError("v4 提示词与源 run 锁定哈希不一致")
    if not isinstance(v5_prompt, str) or not v5_prompt.strip():
        raise ValueError("Style-v5 final_prompt.txt 为空")
    rows = benchmark.get("C", {}).get("evaluations")
    if not isinstance(rows, list) or len(rows) != 16:
        raise ValueError(f"源 benchmark C.evaluations 应为16条，实际{len(rows) if isinstance(rows, list) else '缺失'}")
    topics = {topic["id"]: topic for topic in expansion_ga.EXPANSION_TEST_TOPICS}
    seen = set()
    for row in rows:
        key = (row.get("topic_id"), row.get("repetition"))
        if key in seen or key[0] not in topics or key[1] not in (0, 1):
            raise ValueError(f"源 C 样本 topic/repetition 重复或不匹配: {key}")
        seen.add(key)
        if not row.get("ok") or not row.get("anchor") or not row.get("generation", {}).get("ok"):
            raise ValueError(f"源 C 样本缺少可复用 anchor/v4 诗: {key}")
        gm = row["generation"].get("meta", {})
        jm = row.get("judge_meta", {})
        req = gm.get("request_settings", {})
        if gm.get("model") != "deepseek-flash" or req.get("max_tokens") != cfg["generation"]["max_tokens"] or req.get("temperature") != cfg["generation"]["temperature"] or req.get("thinking") != cfg["generation"]["thinking"]:
            raise ValueError(f"源 C generation 参数与当前配置不一致: {key}")
        jreq = jm.get("request_settings", {})
        if jm.get("model") != cfg["evaluation"]["judge_model"] or jreq.get("max_tokens") != cfg["evaluation"]["judge_max_tokens"] or jreq.get("temperature") != cfg["evaluation"]["judge_temperature"] or jreq.get("thinking") != cfg["evaluation"]["judge_thinking"]:
            raise ValueError(f"源 C judge 参数与当前配置不一致: {key}")
    if len(seen) != 16:
        raise ValueError("源 C benchmark 缺少唯一 topic/repetition 组合")

    source_payload = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "source_run_id": SOURCE_DIR.name,
        "source_run_manifest_sha256": sha256_bytes(SOURCE_MANIFEST.read_bytes()),
        "source_benchmark_sha256": sha256_bytes(SOURCE_BENCHMARK.read_bytes()),
        "source_c_evaluations_sha256": sha256_bytes(source_payload),
        "selection_sha256": selection_hash,
        "rubric_version": cfg["evaluation"]["rubric_version"],
        "evaluation_config": cfg["evaluation"],
        "generation_config": cfg["generation"],
        "generator_model_expected": "deepseek-flash",
        "judge_model_expected": cfg["evaluation"]["judge_model"],
        "locked_v4_style_prompt_sha256": v4_hash,
        "v5_style_prompt_path": str(V5_PROMPT_PATH.relative_to(ROOT)),
        "v5_style_prompt_sha256": sha256_bytes(v5_prompt.encode("utf-8")),
        "v5_style_prompt_len_strip": len(v5_prompt.strip()),
        "source_samples": len(rows),
        "expansion_calls": 0,
        "v4_generation_calls": 0,
        "pairwise_ab_ba_calls": 0,
    }


def eligible_pairwise_by_topic(v4_rows: list[dict], v5_rows: list[dict]) -> dict:
    by_topic: dict[str, list[tuple[float, float]]] = defaultdict(list)
    v4_map = {(r["topic_id"], r["repetition"]): r for r in v4_rows}
    v5_map = {(r["topic_id"], r["repetition"]): r for r in v5_rows}
    for key in sorted(v4_map):
        old, new = v4_map[key], v5_map[key]
        if old.get("ok") and new.get("ok") and old["components"]["eligible"] and new["components"]["eligible"]:
            by_topic[key[0]].append((old["components"]["style_score"], new["components"]["style_score"]))
    wins = losses = ties = 0
    details = []
    for topic_id, pairs in sorted(by_topic.items()):
        old_mean = sum(x[0] for x in pairs) / len(pairs)
        new_mean = sum(x[1] for x in pairs) / len(pairs)
        old_rounded, new_rounded = round(old_mean, 4), round(new_mean, 4)
        if new_rounded > old_rounded:
            outcome = "v5_win"
            wins += 1
        elif new_rounded < old_rounded:
            outcome = "v5_loss"
            losses += 1
        else:
            outcome = "tie"
            ties += 1
        details.append({"topic_id": topic_id, "jointly_eligible_repetitions": len(pairs),
                        "v4_mean_style": old_rounded, "v5_mean_style": new_rounded,
                        "v5_minus_v4": round(new_mean - old_mean, 4), "outcome": outcome})
    return {"topics_with_jointly_eligible_poems": len(details), "topic_equal_weight_wins": wins,
            "topic_equal_weight_ties": ties, "topic_equal_weight_losses": losses,
            "details": details}


def main() -> int:
    cfg = load_config(ROOT / "experiments/reverse_prompt_engineering/config.yaml")
    selection = load_selection(cfg, ROOT)
    source_manifest = read_json(SOURCE_MANIFEST)
    source_benchmark = read_json(SOURCE_BENCHMARK)
    source_report = read_json(SOURCE_REPORT)
    rows = source_benchmark["C"]["evaluations"]
    v4_prompt = (ROOT / "experiments/reverse_prompt_engineering/optimal_style_prompt_v4.txt").read_text(encoding="utf-8").strip()
    v5_prompt = V5_PROMPT_PATH.read_text(encoding="utf-8").strip()
    input_manifest = check_inputs(cfg, selection, source_manifest, source_benchmark, v4_prompt, v5_prompt)
    input_manifest["champion_id"] = source_report["champion"]["id"]
    input_manifest["champion_step2_prompt_sha256"] = sha256_bytes(source_report["champion"]["prompt"].strip().encode("utf-8"))
    manifest_path = RUN_DIR / "manifest.json"
    if manifest_path.exists() and read_json(manifest_path) != input_manifest:
        raise ValueError("paired run manifest 不一致；拒绝覆盖已有结果")
    if not manifest_path.exists():
        atomic_write(manifest_path, input_manifest)

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    rows_dir = RUN_DIR / "rows"
    rows_dir.mkdir(parents=True, exist_ok=True)
    llm, judge_llm, same_model = make_live_llms(cfg, RUN_DIR, project_root=ROOT)
    if llm.model != input_manifest["generator_model_expected"] or judge_llm.model != input_manifest["judge_model_expected"] or same_model:
        raise ValueError(f"实际模型不符合冻结配置: generation={llm.model}, judge={judge_llm.model}, same={same_model}")

    topic_map = {topic["id"]: topic for topic in expansion_ga.EXPANSION_TEST_TOPICS}
    held_texts = [p["text"] for p in selection["held_out"]]
    all_copy_texts = held_texts + [p["text"] for p in selection["references"]]
    v5_rows = []
    for source in rows:
        topic_id, rep = source["topic_id"], int(source["repetition"])
        row_path = rows_dir / f"{topic_id}-rep{rep:02d}.json"
        if row_path.exists():
            v5_row = read_json(row_path)
            if v5_row.get("ok") and "rouge1_diagnostic" not in v5_row:
                rouge = [metrics.rouge1_char(v5_row["generation"]["text"], ref) for ref in held_texts]
                v5_row["rouge1_diagnostic"] = {"mean_f1": round(sum(x["f1"] for x in rouge) / len(rouge), 6)}
                atomic_write(row_path, v5_row)
            v5_rows.append(v5_row)
            continue
        topic = topic_map[topic_id]
        expanded_topic = expansion_ga.build_expanded_topic(topic, source["anchor"])
        cache_id = f"paired-expand-v4-v5:{input_manifest['source_c_evaluations_sha256']}:{topic_id}:rep{rep}"
        generation = generator.generate_poem(llm, cfg, v5_prompt, expanded_topic, cache_variant=cache_id + ":v5gen")
        v5_row = {
            "topic_id": topic_id, "topic": topic["topic"], "repetition": rep, "ok": False,
            "anchor_reused": source["anchor"], "v4_generation_reused": True,
            "generation": generation, "judge_topic_excludes_anchor": True,
            "judge_model": judge_llm.model, "rubric_version": cfg["evaluation"]["rubric_version"],
        }
        if generation.get("ok"):
            deterministic = metrics.style_similarity(generation["text"], held_texts)
            copy = metrics.copy_diagnostics(
                generation["text"], all_copy_texts,
                lcs_chars=cfg["evaluation"]["copy_lcs_chars"],
                line_chars=cfg["evaluation"]["copy_line_chars"],
                rouge1_cap=cfg["evaluation"]["copy_rouge1_cap"],
            )
            rouge = [metrics.rouge1_char(generation["text"], ref) for ref in held_texts]
            try:
                judge, judge_meta = evaluator.judge_poem(
                    judge_llm, cfg, selection, topic, generation, kind="held_out",
                    cache_variant=cache_id + ":v5judge:" + cfg["evaluation"]["rubric_version"],
                )
            except Exception as exc:
                v5_row["error"] = f"judge failed: {type(exc).__name__}: {exc}"
                v5_row["deterministic"] = deterministic
                v5_row["copy_diagnostics"] = copy
            else:
                comp = evaluator._per_poem_fitness(cfg, deterministic, judge, generation["form_ok"], copy)
                anchor_chars = sum(len(str(source["anchor"].get(k, ""))) for k in
                                   ("entry_anchor", "world_scale", "stance_and_relation", "arc_turn", "avoid"))
                if anchor_chars > 145:
                    over_penalty = min(4.0, (anchor_chars - 145) * 0.08)
                    comp["fitness"] = round(max(0.0, comp["fitness"] - over_penalty), 4)
                    comp["anchor_length_penalty"] = round(over_penalty, 4)
                comp["anchor_chars"] = anchor_chars
                v5_row.update({"ok": True, "deterministic": deterministic, "copy_diagnostics": copy,
                               "rouge1_diagnostic": {"mean_f1": round(sum(x["f1"] for x in rouge) / len(rouge), 6)},
                               "judge": judge, "judge_meta": judge_meta, "components": comp})
        atomic_write(row_path, v5_row)
        v5_rows.append(v5_row)
        atomic_write(RUN_DIR / "progress.json", {
            "completed_samples": len(v5_rows), "total_samples": len(rows),
            "last_topic_id": topic_id, "last_repetition": rep,
            "ledger_entries": len(JsonlLedger(RUN_DIR / "ledger.jsonl").entries()),
        })

    v4_evaluations = [row for row in rows]
    v5_evaluations = v5_rows
    ev_cfg = {**cfg, "evaluation": {**cfg["evaluation"], "prompt_length_free": 440}}
    candidate = {"id": "bench-C-expand-v1", "prompt": source_report["champion"]["prompt"]}
    v4_summary = evaluator.aggregate_evaluations(candidate, v4_evaluations, ev_cfg)
    expected_v4 = source_benchmark["C"]
    for metric in ("eligible_rate", "eligible_style", "fitness", "evaluation_count"):
        if v4_summary.get(metric) != expected_v4.get(metric):
            raise ValueError(f"本地v4重算与benchmark不一致：{metric} {v4_summary.get(metric)} != {expected_v4.get(metric)}")
    v5_summary = evaluator.aggregate_evaluations({"id": "paired-C-v5-style", "prompt": candidate["prompt"]}, v5_evaluations, ev_cfg)
    pairwise = eligible_pairwise_by_topic(v4_evaluations, v5_evaluations)

    if v5_summary["eligible_rate"] > v4_summary["eligible_rate"]:
        primary_winner = "v5"
    elif v5_summary["eligible_rate"] < v4_summary["eligible_rate"]:
        primary_winner = "v4"
    elif (v5_summary.get("eligible_style") or -1) > (v4_summary.get("eligible_style") or -1):
        primary_winner = "v5"
    elif (v5_summary.get("eligible_style") or -1) < (v4_summary.get("eligible_style") or -1):
        primary_winner = "v4"
    else:
        primary_winner = "tie"

    ledger_rows = JsonlLedger(RUN_DIR / "ledger.jsonl").entries()
    billable = [row for row in ledger_rows if not row.get("cache_hit")]
    accounting = {
        "api_calls": len(billable),
        "input_tokens": sum(int(r.get("input_tokens") or 0) for r in billable),
        "output_tokens": sum(int(r.get("output_tokens") or 0) for r in billable),
        "total_tokens": sum(int(r.get("total_tokens") or 0) for r in billable),
        "cache_hits": sum(bool(r.get("cache_hit")) for r in ledger_rows),
        "models": dict((model, sum(1 for r in billable if r.get("model") == model))
                       for model in sorted({r.get("model") for r in billable})),
        "estimated_cost": sum(float(r.get("estimated_cost") or 0) for r in billable),
        "cost_note": "config未提供价格，estimated_cost为0不代表供应商账单金额",
    }
    summary = {
        "status": "completed", "source_run_id": SOURCE_DIR.name,
        "samples": len(rows), "topics": len(topic_map), "repetitions_per_topic": 2,
        "v4_recomputed": v4_summary, "v5": v5_summary,
        "primary_winner_by_qualification_then_qualified_style": primary_winner,
        "topic_equal_weight_pairwise_on_jointly_eligible_poems": pairwise,
        "accounting": accounting,
        "method": {
            "expansion_calls": 0, "v4_regeneration_calls": 0, "pairwise_ab_ba_calls": 0,
            "generation": "reuse each C evaluation's saved anchor; build the identical expanded topic; generate with final_prompt.txt and existing generator.generate_poem (including configured one-attempt form repair)",
            "judge": "one anonymous per-poem rpe-poetry-zh-v4 judge call for each usable v5 generation; judge payload uses original topic requirements and does not include expansion anchor",
            "metrics": "existing deterministic style similarity, copy diagnostics, _per_poem_fitness, and aggregate_evaluations; applies existing >145-char anchor penalty and 440-char prompt-length rule",
            "pairing": "within each topic, average style scores over repetitions where both versions qualify; each topic contributes one win/tie/loss",
        },
    }
    atomic_write(RUN_DIR / "summary.json", summary)
    atomic_write(RUN_DIR / "progress.json", {"status": "completed", "completed_samples": len(v5_rows), "total_samples": len(rows)})
    report = [
        "# Expand-v1 saved-anchor v4/v5 paired supplement", "",
        f"- Source run: `{SOURCE_DIR.name}`; state completed.",
        f"- Samples: {len(rows)} (8 topics × 2 repetitions); expansion and v4 regeneration calls: 0.",
        f"- V4: qualified {v4_summary['eligible_count']}/{v4_summary['evaluation_count']} ({v4_summary['eligible_rate']:.4f}); qualified-poem style {v4_summary['eligible_style']:.4f}.",
        f"- V5: qualified {v5_summary['eligible_count']}/{v5_summary['evaluation_count']} ({v5_summary['eligible_rate']:.4f}); qualified-poem style {v5_summary['eligible_style'] if v5_summary['eligible_style'] is not None else 'NA'}.",
        f"- Format-pass rate: V4 {v4_summary['form_ok_rate']:.4f} ({round(v4_summary['form_ok_rate'] * len(rows))}/{len(rows)}); V5 {v5_summary['form_ok_rate']:.4f} ({round(v5_summary['form_ok_rate'] * len(rows))}/{len(rows)}); V5 format repairs: {sum(int(r['generation'].get('form_repair_attempts', 0)) for r in v5_rows)}.",
        f"- Primary winner (qualification rate, then qualified-poem style): **{primary_winner}**.",
        f"- Topic-equal paired results among topics with jointly eligible repetitions: {pairwise['topic_equal_weight_wins']} wins / {pairwise['topic_equal_weight_ties']} ties / {pairwise['topic_equal_weight_losses']} losses ({pairwise['topics_with_jointly_eligible_poems']} topics).",
        f"- Successful API calls: {accounting['api_calls']} (deepseek-flash {accounting['models'].get('deepseek-flash', 0)} = 16 initial generations + 5 form repairs; deepseek-chat {accounting['models'].get('deepseek-chat', 0)} = 16 judges + 3 JSON retries); tokens: {accounting['input_tokens']} input + {accounting['output_tokens']} output = {accounting['total_tokens']} total; cache hits: {accounting['cache_hits']}.",
        "- No anchor expansion, v4 regeneration, or AB/BA judge calls were made.",
        "- Cost in ledger is zero because configured prices are null; this is not a provider invoice amount.",
    ]
    (RUN_DIR / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BudgetExhausted as exc:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        atomic_write(RUN_DIR / "blocked.json", {"status": "budget_exhausted", "error": str(exc)})
        raise
