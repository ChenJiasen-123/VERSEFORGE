"""VFSE-V2 RPE-GA entry point.

Examples (from the repository root):
  python experiments/vfse_v2_ga/run.py --mode estimate
  python experiments/vfse_v2_ga/run.py --mode mock --stop-after-gen 1
  python experiments/vfse_v2_ga/run.py --mode live --authorize-spend --stop-after-gen 1
  python experiments/vfse_v2_ga/run.py --mode live --authorize-spend --resume --run-id <id> --generations 2 --allow-metric-update

The default mode is ``estimate`` and performs no network calls.  Live mode
requires an explicit --authorize-spend flag.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.reverse_prompt_engineering.llm import (
    BudgetExhausted, make_live_llms, restore_budget_from_ledger,
)
from experiments.vfse_v2_ga.analyzer import ANALYZER_SYSTEM
from experiments.vfse_v2_ga.benchmark import run_benchmark
from experiments.vfse_v2_ga.config import config_digest, load_config, public_config, validate_config
from experiments.vfse_v2_ga.corpus import load_selection
from experiments.vfse_v2_ga.evaluator import JUDGE_SYSTEM
from experiments.vfse_v2_ga.generator import GENERATOR_SYSTEM
from experiments.vfse_v2_ga.initializer import INIT_SYSTEM
from experiments.vfse_v2_ga.mock import make_mock_llm
from experiments.vfse_v2_ga.mutator import CROSSOVER_SYSTEM, MUTATOR_SYSTEM
from experiments.vfse_v2_ga.optimizer import Optimizer
from experiments.vfse_v2_ga.report import write_reports
from experiments.vfse_v2_ga.store import ExperimentStore, default_run_id


def estimate_experiment(config, selection):
    m = config["population"]["size"]
    k = config["population"]["generations"]
    x = int(config["population"].get("crossover_count", 0))
    imm = int(config["population"].get("immigrant_count", 0))
    tpg = int(config["topics"].get("topics_per_generation") or 0)
    T_all = len(config["topics"]["optimization"])
    T = tpg if tpg > 0 else T_all
    anc = min(int(config["topics"].get("anchor_topic_count", 2)), T) if tpg > 0 else T
    rotated_T = max(0, T - anc)
    R = config["generation"]["repetitions"]
    Tt = len(config["topics"]["test"])
    Rt = config["benchmark"]["repetitions"]
    topk = min(config["evaluation"].get("confirmation_top_k", 0), m)
    confirm_reps = config["evaluation"].get("confirmation_repetitions", 0)
    in_run_k = min(int(config["population"].get("in_run_confirm_top_k", 0)), m) if confirm_reps > 0 else 0
    j_calls = 2 if config["evaluation"].get("judge_mode", "legacy") in ("panel_v2", "discovery_v1", "calibrated_v2") else 1
    if config["evaluation"].get("judge_mode") == "discovery_v1":
        j_calls = 2 if config["evaluation"].get("judge_layout") == "holistic" else 3
    eval_calls_per_poem = 1 + j_calls
    est_confirmed_candidates = max(topk, in_run_k + min(k, m)) if confirm_reps > 0 else 0
    confirm_calls = est_confirmed_candidates * T * confirm_reps * eval_calls_per_poem
    bench_enabled = bool(config["benchmark"]["enabled"])
    bench_calls = (1 + 3 * Tt * Rt * eval_calls_per_poem) if bench_enabled else 0
    is_seeded = bool(config["population"].get("seed_prompts_path"))
    init_prompt_calls = 0 if is_seeded else m
    init_calls = init_prompt_calls + m * (eval_calls_per_poem * T * R)
    pairwise_calls = (k + 1) * 2 * min(T, int(config["evaluation"].get("pairwise_max_pairs", 7)))
    parent_sync_calls = m * (eval_calls_per_poem * rotated_T * R)
    per_gen_calls = parent_sync_calls + m * (2 + eval_calls_per_poem * T * R) + x * (1 + eval_calls_per_poem * T * R) + imm * (1 + eval_calls_per_poem * T * R)
    exp_enabled = config["generation"].get("expansion_mode", "none") in ("expand_v1", "vfse_v2_expand")
    # Unique (topic, rep, kind) pairs expanded once and shared via LLMCache across candidates & groups.
    expand_topics_est = min(T_all, T + k * rotated_T) if exp_enabled else 0
    expand_calls = (expand_topics_est * R + (Tt * Rt if bench_enabled else 0)) if exp_enabled else 0
    expected_calls = init_calls + k * per_gen_calls + confirm_calls + pairwise_calls + bench_calls + expand_calls

    ref_chars = sum(len(p["text"]) for p in selection["references"])
    test_ref_chars = sum(len(p["text"]) for p in selection["held_out"])
    init_input = ref_chars + len(INIT_SYSTEM) + 1600
    analysis_input = ref_chars + len(ANALYZER_SYSTEM) + 6500 + 1200
    mutation_input = len(MUTATOR_SYSTEM) + 3200
    crossover_input = len(CROSSOVER_SYSTEM) + 2400
    generation_input = len(GENERATOR_SYSTEM) + 1000
    judge_input = ref_chars + len(JUDGE_SYSTEM) + 1200
    bench_judge_input = test_ref_chars + len(JUDGE_SYSTEM) + 1200
    if config["evaluation"].get("judge_mode") == "calibrated_v2":
        from experiments.vfse_v2_ga.calibrated_panel import PROMPTS, preference_examples
        from experiments.vfse_v2_ga.calibrated_panel_id_evidence import EVIDENCE_CONTRACT
        from experiments.vfse_v2_ga.judge_preference_examples import PREFERENCE_CONTRACT
        overhead = max(len(PROMPTS[k]) for k in ("PANEL_V2_SUBSTANCE_SYSTEM", "PANEL_V2_CRAFT_SYSTEM"))
        if config["evaluation"].get("evidence_format") == "line_ids":
            overhead += len(EVIDENCE_CONTRACT)
        examples = preference_examples(config, {}, {"text": ""})
        if examples:
            overhead += len(PREFERENCE_CONTRACT) + len(json.dumps(examples, ensure_ascii=False))
        judge_input = ref_chars + sum(len(p.get("title", "")) for p in selection["references"]) + overhead + 1200
        bench_judge_input = test_ref_chars + sum(len(p.get("title", "")) for p in selection["held_out"]) + overhead + 1200

    total_eval_candidates = m + k * (m + x + imm)
    eval_poem_calls = total_eval_candidates * T * R + k * m * rotated_T * R
    call_types = [
        ("initialization_and_immigrants", (0 if is_seeded else m) + imm * k, init_input, config["population"]["init_max_tokens"]),
        ("analysis", m * k, analysis_input, config["population"]["analysis_max_tokens"]),
        ("mutation", m * k, mutation_input, config["population"]["mutation_max_tokens"]),
        ("crossover", x * k, crossover_input, config["population"]["mutation_max_tokens"]),
        ("generation", eval_poem_calls, generation_input, config["generation"]["max_tokens"]),
        ("judge", eval_poem_calls * j_calls, judge_input, config["evaluation"]["judge_max_tokens"]),
        ("confirmation_generation", est_confirmed_candidates * T * confirm_reps, generation_input, config["generation"]["max_tokens"]),
        ("confirmation_judge", est_confirmed_candidates * T * confirm_reps * j_calls, judge_input, config["evaluation"]["judge_max_tokens"]),
        ("benchmark_reverse", 1 if bench_enabled else 0, init_input, config["population"]["init_max_tokens"]),
        ("benchmark_generation", 3 * Tt * Rt if bench_enabled else 0, generation_input, config["benchmark"]["max_tokens"]),
        ("benchmark_judge", (3 * Tt * Rt * j_calls) if bench_enabled else 0, bench_judge_input, config["evaluation"]["judge_max_tokens"]),
    ]
    input_tokens = sum(calls * math.ceil(input_chars / 1.2) for _, calls, input_chars, _ in call_types)
    output_low = sum(calls * out_max * 0.45 for _, calls, _, out_max in call_types)
    output_high = sum(calls * out_max for _, calls, _, out_max in call_types)
    upper_factor = 1 + config["budget"]["max_parse_retries"]
    prompt_calls = (0 if is_seeded else m) + (m + x + imm) * k + (1 if bench_enabled else 0)
    upper_calls = expected_calls * upper_factor + prompt_calls * config["population"]["max_prompt_repair_attempts"]
    return {
        "note": "估算值；真实 token 取决于模型分词与输出长度。未发起任何 API 调用。",
        "parameters": {
            "population_size": m, "generations": k, "crossover_count": x, "immigrant_count": imm,
            "optimization_topics_total": T_all, "topics_per_generation": T, "anchor_topics": anc,
            "generation_repetitions": R, "test_topics": Tt, "benchmark_repetitions": Rt,
            "confirmation_top_k": topk, "confirmation_repetitions": confirm_reps,
            "expansion_mode": config["generation"].get("expansion_mode", "none"),
        },
        "expected_api_calls": expected_calls,
        "upper_bound_api_calls_with_parse_retries": upper_calls,
        "call_breakdown": {
            "initialization_and_eval": init_calls,
            "per_generation": per_gen_calls,
            "all_generations": k * per_gen_calls,
            "confirmation": confirm_calls,
            "benchmark": bench_calls,
        },
        "tokens": {
            "input_estimate": int(input_tokens),
            "output_low_estimate": int(output_low),
            "output_high_estimate": int(output_high),
            "total_low_estimate": int(input_tokens + output_low),
            "total_high_estimate": int(input_tokens + output_high),
        },
        "configured_limits": {
            "max_api_calls": config["budget"]["max_api_calls"],
            "max_total_tokens": config["budget"]["max_total_tokens"],
        },
        "estimated_cost": _estimate_cost(config, input_tokens, output_low, output_high),
        "within_configured_limits": (
            expected_calls <= config["budget"]["max_api_calls"] and
            input_tokens + output_high <= config["budget"]["max_total_tokens"]
        ),
    }


def _estimate_cost(config, input_tokens, output_low, output_high):
    pi = config["budget"].get("price_per_million_input")
    po = config["budget"].get("price_per_million_output")
    if pi is None or po is None:
        return None
    return {
        "currency": "configured",
        "low": round((input_tokens * pi + output_low * po) / 1_000_000, 6),
        "high": round((input_tokens * pi + output_high * po) / 1_000_000, 6),
        "note": "使用 config.budget.price_per_million_* 计算；请先核对供应商当前价格。",
    }


def _print_estimate(estimate):
    print("VFSE-V2 RPE-GA 预实验估算（未调用 API）")
    print(f"- 预计 API 调用：{estimate['expected_api_calls']} 次"
          f"（含重试上界 {estimate['upper_bound_api_calls_with_parse_retries']} 次）")
    print(f"- 预计输入 token：{estimate['tokens']['input_estimate']:,}")
    print(f"- 预计输出 token：{estimate['tokens']['output_low_estimate']:,}—{estimate['tokens']['output_high_estimate']:,}")
    print(f"- 预计总 token：{estimate['tokens']['total_low_estimate']:,}—{estimate['tokens']['total_high_estimate']:,}")
    print(f"- 配置上限：{estimate['configured_limits']['max_api_calls']} 次 / "
          f"{estimate['configured_limits']['max_total_tokens']:,} token")
    if estimate.get("estimated_cost"):
        print(f"- 预计费用：{estimate['estimated_cost']['low']}—{estimate['estimated_cost']['high']} "
              f"（{estimate['estimated_cost']['currency']}，按配置单价）")
    else:
        print("- 预计费用：未配置单价，无法计算")
    if not estimate.get("within_configured_limits"):
        print("- 警告：预计调用或 token 可能超过当前配置上限；建议提高上限或降低规模。")
    print("- 估算不是承诺；实际调用次数与 token 以 ledger 为准。")


def _resolve_run_dir(config, project_root, run_id):
    root_str = (config.get("output") or {}).get("runs_dir") or config["experiment"]["output_root"]
    root = Path(root_str)
    if not root.is_absolute():
        root = project_root / root
    return root / run_id


def _comparable_config(cfg: dict, *, allow_metric_update: bool = False) -> dict:
    """Normalize config for --resume equality check, ignoring budget and population.generations."""
    cleaned = copy.deepcopy(cfg)
    cleaned.pop("budget", None)
    pop = cleaned.get("population")
    if isinstance(pop, dict):
        pop.pop("generations", None)
        if allow_metric_update:
            for k in (
                "immigrant_count", "clause_dropout_enabled", "disruptive_reframe_enabled",
                "stagnation_temp_boost", "pareto_niche_selection", "survivor_max_similarity",
                "patience",
            ):
                pop.pop(k, None)
    if allow_metric_update:
        cleaned.pop("evaluation", None)
        gen_cfg = cleaned.get("generation")
        if isinstance(gen_cfg, dict):
            gen_cfg.pop("expansion_mode", None)
    return cleaned


def run_experiment(config, mode, *, project_root=PROJECT_ROOT, run_id=None, resume=False,
                   authorized=False, skip_benchmark=False, stop_after_gen: int | None = None,
                   allow_metric_update: bool = False, live_review_path=None,
                   reevaluate_parents: bool = False, reset_early_stop: bool = False):
    if mode not in ("mock", "live"):
        raise ValueError("run_experiment 的 mode 只能是 mock 或 live")
    if mode == "live" and not authorized:
        raise PermissionError("未授权付费调用：请先查看 --mode estimate，并显式传入 --authorize-spend")
    if mode == "live" and config["evaluation"].get("judge_mode") in ("discovery_v1", "calibrated_v2"):
        from experiments.vfse_v2_ga.judge_v3_review import assert_judge_accepted
        assert_judge_accepted(config, project_root)
    if stop_after_gen is not None and stop_after_gen < 0:
        raise ValueError("--stop-after-gen 须为非负整数")

    selection = load_selection(config, project_root)
    topics = config["topics"]
    run_id = run_id or default_run_id(config, mode)
    run_dir = _resolve_run_dir(config, project_root, run_id)
    if mode == "live":
        llm, judge_llm, same_model = make_live_llms(config, run_dir, project_root=project_root)
    else:
        llm = make_mock_llm(config, run_dir)
        judge_llm, same_model = llm, True
    if resume:
        restore_budget_from_ledger(llm.budget, run_dir / "ledger.jsonl")

    store = ExperimentStore(
        run_dir, config=config, selection=selection, topics=topics,
        mode=mode, resume=resume, live_review_path=live_review_path,
    )
    resumed_config_updated = False
    if resume and store.meta:
        old_cfg = store.meta.get("config", {})
        new_cfg = public_config(config)
        old_cmp = _comparable_config(old_cfg, allow_metric_update=allow_metric_update)
        new_cmp = _comparable_config(new_cfg, allow_metric_update=allow_metric_update)
        if old_cmp != new_cmp:
            if not allow_metric_update and (
                _comparable_config(old_cfg, allow_metric_update=True)
                == _comparable_config(new_cfg, allow_metric_update=True)
            ):
                raise ValueError(
                    "断点续跑配置中的 evaluation 与首次运行不一致；如在复核后刻意调整了指标权重或 rubric，"
                    "请显式传入 --allow-metric-update"
                )
            raise ValueError(
                "断点续跑配置与首次运行不一致（除 budget 与 population.generations 外）；请使用原配置或新建运行"
            )
        if old_cfg != new_cfg:
            store.update_meta_config(config)
            resumed_config_updated = True

    state = store.load_state() if (resume and store.has_state()) else store.new_state()
    if state.get("schema_version") != "vfse-v2-rpe-ga-v1":
        raise ValueError("此断点 schema_version 不匹配，继续搜索请使用新的 run-id；旧产物可单独离线复核。")
    if state.get("mode") != mode:
        raise ValueError(f"断点续跑模式不一致：首次是 {state.get('mode')}，本次是 {mode}")

    if resume and reset_early_stop:
        if state.get("early_stopped"):
            state["early_stopped"] = None
        hist = state.get("fitness_history") or []
        if hist:
            hist[-1]["stale_generations"] = 0
        store.append_event({"event": "early_stop_reset", "generation": state.get("generation", 0)})

    if resumed_config_updated:
        state["config_hash"] = config_digest(config)
        store.append_event({
            "event": "config_updated_on_resume",
            "allow_metric_update": bool(allow_metric_update),
            "generations": config["population"]["generations"],
            "max_api_calls": config["budget"]["max_api_calls"],
            "max_total_tokens": config["budget"]["max_total_tokens"],
            "rubric_version": config["evaluation"]["rubric_version"],
            "feature_schema": config["evaluation"].get("feature_schema"),
        })

    state["generation_model"] = llm.model
    state["judge_model"] = judge_llm.model
    state["same_model_as_generator"] = same_model
    if same_model:
        state.setdefault("limitations", []).append(
            "生成与评审使用同一模型；已采用独立调用、匿名评审和 JSON 约束，但仍存在自评偏差，需要人工抽查。"
        )
    else:
        state.setdefault("limitations", []).append(
            f"评审模型（{judge_llm.model}）与生成模型（{llm.model}）不同，但仍属同一供应商家族，建议结合离线统计与人工盲评。"
        )
    if state.get("is_mock"):
        state.setdefault("limitations", []).append(
            "MOCK 运行：作品、评分、差异分析与适应度均为规则模拟，不是真实 API 结果。"
        )
    state["limitations"] = list(dict.fromkeys(state.get("limitations", [])))

    try:
        need_more_gens = (
            state.get("generation", 0) < config["population"]["generations"]
            and not state.get("early_stopped")
        )
        should_optimize = (
            state.get("status") not in ("optimization_completed", "completed", "benchmark_budget_exhausted")
            or need_more_gens
        )
        if should_optimize:
            if need_more_gens and state.get("status") in ("optimization_completed", "completed"):
                state["confirmation"] = None
            state.pop("last_error", None)
            store.update_status(state, "running")
            optimizer = Optimizer(
                config=config, selection=selection, topics=topics,
                llm=llm, store=store, judge_llm=judge_llm,
            )
            if resume and reevaluate_parents and state.get("population"):
                state = optimizer.reevaluate_population(state)
                if state.get("status") == "budget_exhausted":
                    state["llm_summary"] = llm.budget.summary()
                    store.save_state(state)
                    write_reports(state, config, selection, store, benchmark=None)
                    store._sync_live_status(state)
                    return state
            state = optimizer.run(state, stop_after_gen=stop_after_gen)
            if state.get("status") in ("budget_exhausted", "paused_after_gen"):
                state["llm_summary"] = llm.budget.summary()
                store.save_state(state)
                write_reports(state, config, selection, store, benchmark=None)
                store._sync_live_status(state)
                return state

        if state.get("status") == "budget_exhausted":
            state["llm_summary"] = llm.budget.summary()
            store.save_state(state)
            write_reports(state, config, selection, store, benchmark=None)
            store._sync_live_status(state)
            return state

        benchmark = None
        existing_benchmark = store.path / "benchmark" / "benchmark.json"
        if skip_benchmark or not config["benchmark"]["enabled"]:
            state["benchmark"] = {"completed": False, "reason": "skipped_by_configuration_or_cli"}
        elif existing_benchmark.exists():
            benchmark = json.loads(existing_benchmark.read_text(encoding="utf-8"))
            state["benchmark"] = {
                "completed": True,
                "qualified_comparison": benchmark.get("qualified_comparison"),
                "ranking_by_style_score": benchmark.get("ranking_by_style_score"),
                "comparison": benchmark.get("comparison"),
                "usage_total": benchmark.get("usage_total"),
                "details_path": "benchmark/benchmark.json",
            }
        elif state.get("final_prompt"):
            state["benchmark"] = {"completed": False, "status": "running"}
            store.save_state(state)
            try:
                benchmark = run_benchmark(
                    config=config, selection=selection, test_topics=topics["test"],
                    best_prompt=state["final_prompt"]["prompt"], llm=llm, judge_llm=judge_llm,
                    store=store, state=state,
                )
                state["benchmark"]["completed"] = True
            except BudgetExhausted as exc:
                state["benchmark"] = {"completed": False, "error": str(exc)}
                state["status"] = "benchmark_budget_exhausted"
                state["limitations"].append("对照实验因预算耗尽未完成。")
        else:
            state["benchmark"] = {"completed": False, "reason": "no_final_prompt"}

        state["llm_summary"] = llm.budget.summary()
        state["ledger_path"] = "ledger.jsonl"
        state["cache_path"] = "cache.jsonl"
        if state.get("status") not in ("benchmark_budget_exhausted",):
            state["status"] = "completed"
        store.update_status(state, state["status"])
        write_reports(state, config, selection, store, benchmark=benchmark)
        store._sync_live_status(state)
        store.append_event({"event": "run_finished", "status": state["status"], "usage": state["llm_summary"]})
        return state
    except KeyboardInterrupt:
        state["llm_summary"] = llm.budget.summary()
        store.update_status(state, "interrupted", last_error="KeyboardInterrupt")
        store.append_event({"event": "run_interrupted", "usage": state["llm_summary"]})
        raise
    except Exception as exc:
        state["llm_summary"] = llm.budget.summary()
        store.update_status(state, "failed", last_error=f"{type(exc).__name__}: {exc}")
        store.append_event({"event": "run_failed", "error": f"{type(exc).__name__}: {exc}", "usage": state["llm_summary"]})
        raise


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="VFSE-V2 RPE-GA 中文现代短诗逆向提示词实验")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    parser.add_argument("--mode", choices=["estimate", "mock", "live"], default="estimate")
    parser.add_argument("--run-id", help="运行目录名；续跑时必填")
    parser.add_argument("--resume", action="store_true", help="从 --run-id 对应目录断点续跑")
    parser.add_argument("--authorize-spend", action="store_true",
                        help="明确授权真实付费 API 调用；live 模式必需")
    parser.add_argument("--skip-benchmark", action="store_true", help="跳过 A/B/C 对照实验")
    parser.add_argument("--stop-after-gen", type=int, default=None,
                        help="在完成指定代数后暂停（不立即跑最终确认与 benchmark），便于人工复核后 --resume")
    parser.add_argument("--allow-metric-update", action="store_true",
                        help="--resume 时允许调整 evaluation 权重/rubric/阈值等指标配置")
    parser.add_argument("--live-review-path", type=Path, default=None,
                        help="可选：实时同步输出可读 Markdown 复核进度文档路径，如 experiments/vfse_v2_ga/GEN2_REVIEW.md")
    parser.add_argument("--reevaluate-parents", action="store_true",
                        help="断点续跑且更新指标后，先用新指标重评当前父代种群（复用已有生成缓存）再继续下一代")
    parser.add_argument("--reset-early-stop", action="store_true",
                        help="断点续跑时清除 early_stopped 标记并重置停滞计数")
    parser.add_argument("--max-api-calls", type=int, help="覆盖 budget.max_api_calls")
    parser.add_argument("--max-tokens", type=int, help="覆盖 budget.max_total_tokens")
    parser.add_argument("--generations", type=int, help="覆盖 population.generations")
    parser.add_argument("--population-size", type=int, help="覆盖 population.size")
    parser.add_argument("--seed", type=int, help="覆盖 experiment.seed")
    parser.add_argument("--seed-from", help="从已有 final_population.json 或种子列表热启动初始种群")
    parser.add_argument("--output-root", help="覆盖 experiment.output_root 与 output.runs_dir")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        if args.max_api_calls is not None:
            config["budget"]["max_api_calls"] = args.max_api_calls
        if args.max_tokens is not None:
            config["budget"]["max_total_tokens"] = args.max_tokens
        if args.generations is not None:
            config["population"]["generations"] = args.generations
        if args.population_size is not None:
            config["population"]["size"] = args.population_size
        if args.seed is not None:
            config["experiment"]["seed"] = args.seed
        if args.seed_from is not None:
            config["population"]["seed_prompts_path"] = args.seed_from
        if args.output_root is not None:
            config["experiment"]["output_root"] = args.output_root
            config.setdefault("output", {})["runs_dir"] = args.output_root
        validate_config(config)

        selection = load_selection(config, PROJECT_ROOT)
        estimate = estimate_experiment(config, selection)
        if args.mode == "estimate":
            _print_estimate(estimate)
            print(json.dumps(estimate, ensure_ascii=False, indent=2))
            return 0
        _print_estimate(estimate)
        if args.mode == "live" and not args.authorize_spend:
            print("拒绝执行：live 模式需要 --authorize-spend 明确授权。未发起真实调用。", file=sys.stderr)
            return 2
        if args.mode == "live" and config["evaluation"].get("judge_mode") in ("discovery_v1", "calibrated_v2"):
            from experiments.vfse_v2_ga.judge_v3_review import assert_judge_accepted
            assert_judge_accepted(config, PROJECT_ROOT)
        if args.resume and not args.run_id:
            print("错误：--resume 需要同时指定 --run-id。", file=sys.stderr)
            return 1
        resolved_run_id = args.run_id or default_run_id(config, args.mode)
        resolved_run_dir = _resolve_run_dir(config, PROJECT_ROOT, resolved_run_id)
        print(f"实时状态文档：{resolved_run_dir / 'status.txt'}", flush=True)
        if args.live_review_path:
            print(f"实时复核文档：{args.live_review_path}", flush=True)
        state = run_experiment(
            config, args.mode, project_root=PROJECT_ROOT, run_id=resolved_run_id,
            resume=args.resume, authorized=args.authorize_spend,
            skip_benchmark=args.skip_benchmark,
            stop_after_gen=args.stop_after_gen,
            allow_metric_update=args.allow_metric_update,
            live_review_path=args.live_review_path,
            reevaluate_parents=args.reevaluate_parents,
            reset_early_stop=args.reset_early_stop,
        )
        print(f"运行目录：{state['run_id']}（{args.mode}）")
        print(f"状态：{state.get('status')}（实时状态文档：{resolved_run_dir / 'status.txt'}）")
        if state.get("status") == "paused_after_gen":
            print(f"已暂停于第 {state.get('generation')} 代；可查看 report.md 与 checkpoints/，"
                  f"随后加 --resume --run-id {state['run_id']} 继续演化。")
        if state.get("final_prompt"):
            print("\n最优 Style Prompt：\n" + state["final_prompt"]["prompt"])
            print(f"\n合格率：{state['final_prompt'].get('eligible_rate')}；"
                  f"合格风格分：{state['final_prompt'].get('eligible_style')}；"
                  f"适应度：{state['final_prompt'].get('fitness')}；报告：report.md")
        if state.get("llm_summary"):
            print(f"API：{state['llm_summary']['calls']} 次；"
                  f"token：{state['llm_summary']['total_tokens']}；"
                  f"缓存命中：{state['llm_summary']['cache_hits']}")
        if state.get("is_mock"):
            print("提示：这是 MOCK 运行，所有作品与分数均为模拟数据，不能作为研究结论。")
        return 0 if state.get("status") in ("completed", "paused_after_gen") else 2
    except KeyboardInterrupt:
        print("已中断；重新运行同一 --run-id 并加 --resume 可继续（缓存会复用）。", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError, PermissionError, FileNotFoundError, FileExistsError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
