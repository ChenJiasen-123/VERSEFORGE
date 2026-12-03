"""VFSE-V2 RPE-GA optimizer: initialization, evaluation, targeted mutation, semantic
crossover, similarity-niched (mu+lambda) selection, and progressive elite confirmation.

All selection is strictly on prompt-level generation performance, never by
editing generated poems.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from experiments.evolution.selection import crossover_pairs, select_survivors
from experiments.reverse_prompt_engineering.llm import (
    BudgetExhausted, LLMOutputError, is_output_truncation_error,
)
from .analyzer import analyze_candidate
from .evaluator import (
    aggregate_evaluations, evaluate_candidate, pairwise_compare_candidates, selection_objective,
)
from .initializer import generate_random_immigrant, initialize_population
from .metrics import prompt_similarity
from .mutator import (
    crossover_candidates,
    disruptive_reframe_candidate,
    dropout_mutate_candidate,
    mutate_candidate,
)
from .validation import validate_prompt


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _stable_tiebreak(candidate_id: str) -> int:
    return int(hashlib.sha1(candidate_id.encode("utf-8")).hexdigest()[:12], 16)


class Optimizer:
    def __init__(self, *, config, selection, topics, llm, store, judge_llm=None):
        self.config = config
        self.selection = selection
        self.topics = topics
        self.llm = llm
        self.judge_llm = judge_llm or llm
        self.store = store
        self.size = config["population"]["size"]
        self._last_selection_reasons: dict[str, str] = {}

    def _metric_tag(self) -> str:
        ev = self.config["evaluation"]
        return f"{ev.get('rubric_version')}+{ev.get('feature_schema')}"

    def _active_topics_for_generation(self, generation: int) -> list[dict]:
        all_opt = list(self.topics["optimization"])
        k = int(self.topics.get("topics_per_generation") or 0)
        if k <= 0 or k >= len(all_opt):
            return all_opt
        anchor_n = min(int(self.topics.get("anchor_topic_count", 2)), k, len(all_opt))
        anchors = all_opt[:anchor_n]
        rot_pool = all_opt[anchor_n:]
        need = k - anchor_n
        if need <= 0 or not rot_pool:
            return anchors
        if need >= len(rot_pool):
            return anchors + rot_pool[:need]
        start = (generation * need) % len(rot_pool)
        rotated = [rot_pool[(start + i) % len(rot_pool)] for i in range(need)]
        return anchors + rotated

    # -- candidate records --------------------------------------------
    def _new_candidate(self, record, *, generation, index, kind, parent=None, extra_parents=None):
        prompt = record.get("prompt", "")
        cid = f"g{generation:02d}-{kind}{index:02d}-{_short_hash(prompt)}"
        if extra_parents:
            parent_ids = [p["id"] for p in extra_parents]
            parent_id = "+".join(parent_ids)
        else:
            parent_ids = [parent["id"]] if parent else []
            parent_id = parent["id"] if parent else None
        candidate = {
            "id": cid,
            "prompt": prompt,
            "generation": generation,
            "origin": record.get("origin") or ("initializer" if parent is None and not extra_parents else "mutation"),
            "parent_id": parent_id,
            "parent_ids": parent_ids,
            "source_index": index,
            "created_at": utc_now(),
            "valid": bool(record.get("valid")),
            "validation": record.get("validation"),
            "design_notes": record.get("design_notes", ""),
            "covered_dimensions": record.get("covered_dimensions", []),
            "focus": record.get("focus", ""),
            "attempts": record.get("attempts", []),
            "model": record.get("model"),
            "mock": bool(record.get("mock")),
            "evaluation": None,
            "fitness": None,
            "eligible": False,
            "analysis": None,
            "mutation": None,
        }
        if parent is not None or extra_parents:
            candidate["mutation"] = {
                "strategy": record.get("strategy", ""),
                "changes": record.get("changes", []),
                "preserved": record.get("preserved", []),
                "resolved_conflicts": record.get("resolved_conflicts", []),
                "summary": record.get("summary", ""),
                "valid": record.get("valid"),
                "validation": record.get("validation"),
            }
        return candidate

    def _apply_evaluation(self, candidate, evaluation):
        candidate["evaluation"] = evaluation
        candidate["metric_tag"] = self._metric_tag()
        for key in (
            "fitness", "eligible", "style_score", "deterministic_style_score",
            "judge_style_score", "literary_quality_score", "topic_adherence",
            "originality", "form_ok_rate", "copy_rate", "score_std",
            "mean_rouge1_f1", "evaluation_count", "successful_evaluations",
            "failed_evaluations", "eligible_count", "eligible_rate", "eligible_style",
            "prompt_length_chars", "prompt_length_penalty",
            "cross_topic_penalty", "cross_topic_diagnostics", "emotional_warmth_mean",
            "progression_mean", "behavioral_niche", "active_topic_ids",
        ):
            candidate[key] = evaluation.get(key)

    def _evaluate(self, candidate, *, topics=None, repetitions=None, repetition_offset=0, kind="references"):
        active_topics = list(topics if topics is not None else self.topics["optimization"])
        reps = int(self.config["generation"]["repetitions"] if repetitions is None else repetitions)
        target_tag = self._metric_tag()
        if candidate.get("metric_tag") and candidate.get("metric_tag") != target_tag:
            candidate["all_evaluations"] = []
        history = candidate.setdefault("all_evaluations", [])
        if not history and candidate.get("evaluation") and candidate.get("metric_tag") in (None, target_tag):
            ev_old = candidate["evaluation"]
            old_tag = f"{ev_old.get('rubric_version')}+{ev_old.get('feature_schema')}"
            if old_tag == target_tag:
                history.extend(ev_old.get("evaluations") or [])

        existing_map = {
            (row["topic_id"], int(row.get("repetition", 0))): row
            for row in history
            if row.get("ok")
        }
        target_reps = list(range(repetition_offset, repetition_offset + reps))
        needed_topics = [
            t for t in active_topics
            if any((t["id"], r) not in existing_map for r in target_reps)
        ]
        if needed_topics:
            # Evaluate missing topics across target repetitions; filter merged rows afterwards.
            new_eval = evaluate_candidate(
                self.llm, self.config, candidate, needed_topics, self.selection,
                judge_llm=self.judge_llm, repetitions=reps,
                repetition_offset=repetition_offset, kind=kind,
            )
            for row in new_eval.get("evaluations") or []:
                key = (row["topic_id"], int(row.get("repetition", 0)))
                existing_map[key] = row

        active_ids = {t["id"] for t in active_topics}
        merged_all = list(existing_map.values())
        candidate["all_evaluations"] = merged_all
        active_rows = [
            existing_map[(t["id"], r)]
            for t in active_topics
            for r in target_reps
            if (t["id"], r) in existing_map
        ]
        evaluation = aggregate_evaluations(candidate, active_rows, self.config)
        evaluation["active_topic_ids"] = [t["id"] for t in active_topics]
        evaluation["historical_eval_count"] = len(merged_all)
        self._apply_evaluation(candidate, evaluation)
        self.store.write_json(f"evaluations/{candidate['id']}.json", evaluation)
        return evaluation

    def _extend_evaluation_to_reps(self, candidate, target_reps: int, *, topics=None) -> int:
        """Ensure candidate has at least ``target_reps`` repetitions per active optimization topic."""
        if target_reps <= 0 or not candidate.get("evaluation"):
            return 0
        active_topics = list(topics if topics is not None else self.topics["optimization"])
        old_evaluations = candidate["evaluation"].get("evaluations", [])
        topic_count = len(active_topics)
        if topic_count <= 0:
            return 0
        current_reps = len(old_evaluations) // topic_count
        needed = target_reps - current_reps
        if needed <= 0:
            return 0
        max_rep = max((row.get("repetition", -1) for row in old_evaluations), default=-1)
        extra = evaluate_candidate(
            self.llm, self.config, candidate, active_topics, self.selection,
            judge_llm=self.judge_llm, repetitions=needed,
            repetition_offset=max_rep + 1, kind="references",
        )
        merged = old_evaluations + extra.get("evaluations", [])
        candidate.setdefault("all_evaluations", []).extend(extra.get("evaluations", []))
        evaluation = aggregate_evaluations(candidate, merged, self.config)
        evaluation["active_topic_ids"] = [t["id"] for t in active_topics]
        evaluation["historical_eval_count"] = len(candidate.get("all_evaluations", []))
        self._apply_evaluation(candidate, evaluation)
        self.store.write_json(f"evaluations/{candidate['id']}.json", evaluation)
        return len(extra.get("evaluations", []))

    def _resolve_elite_ties(self, state, candidates):
        """Run symmetric AB+BA pairwise comparison when top-2 confirmed elites are within noise margin."""
        margin = float(self.config["evaluation"].get("pairwise_tiebreak_margin", 0.0))
        if margin <= 0 or self.judge_llm is None or not hasattr(self.judge_llm, "call_json"):
            return candidates
        for c in candidates:
            c["pairwise_tiebreak_bonus"] = 0.0
        ranked = [c for c in self._rank(candidates) if c.get("fitness") is not None and (c.get("eligible_rate") or 0) > 0]
        if len(ranked) < 2:
            return candidates
        c1, c2 = ranked[0], ranked[1]
        if c1.get("eligible_rate") != c2.get("eligible_rate"):
            return candidates
        s1, s2 = c1.get("eligible_style"), c2.get("eligible_style")
        if s1 is None or s2 is None or abs(float(s1) - float(s2)) > margin:
            return candidates
        result = pairwise_compare_candidates(
            self.judge_llm, self.config, c1, c2, self.selection, kind="references",
        )
        c1["pairwise_tiebreak_bonus"] = result["bonus_a"]
        c2["pairwise_tiebreak_bonus"] = round(-result["bonus_a"], 4)
        c1["pairwise_summary"] = {
            "opponent": c2["id"],
            "consistent_wins": result["consistent_wins_a"],
            "consistent_losses": result["consistent_wins_b"],
            "ties_or_flips": result["ties_or_order_flips"],
            "order_flips": result["order_flips"],
            "bonus": result["bonus_a"],
        }
        c2["pairwise_summary"] = {
            "opponent": c1["id"],
            "consistent_wins": result["consistent_wins_b"],
            "consistent_losses": result["consistent_wins_a"],
            "ties_or_flips": result["ties_or_order_flips"],
            "order_flips": result["order_flips"],
            "bonus": round(-result["bonus_a"], 4),
        }
        state.setdefault("pairwise_tiebreaks", []).append({
            "generation": state.get("generation", 0),
            "created_at": utc_now(),
            **{k: v for k, v in result.items() if k != "details"},
        })
        if self.store:
            self.store.write_json(
                f"evaluations/pairwise_{c1['id']}_vs_{c2['id']}.json", result,
            )
            self.store.append_event({
                "event": "pairwise_tiebreak",
                "candidate_a": c1["id"],
                "candidate_b": c2["id"],
                "consistent_wins_a": result["consistent_wins_a"],
                "consistent_wins_b": result["consistent_wins_b"],
                "order_flips": result["order_flips"],
                "bonus_a": result["bonus_a"],
            })
        return self._rank(candidates)

    def _confirm_leaders_in_run(self, state, candidates=None):
        """Confirm top-k elites during evolution so 1-sample flukes cannot freeze progress."""
        in_run_k = min(int(self.config["population"].get("in_run_confirm_top_k", 0)), self.size)
        confirm_reps = int(self.config["evaluation"].get("confirmation_repetitions", 0))
        if in_run_k <= 0 or confirm_reps <= 0 or self.llm is None:
            return candidates if candidates is not None else state.get("population", [])
        target_reps = int(self.config["generation"]["repetitions"]) + confirm_reps
        target_pool = state["population"] if candidates is None else candidates
        ranked = [c for c in self._rank(target_pool) if c.get("fitness") is not None][:in_run_k]
        changed = False
        for candidate in ranked:
            before = candidate.get("fitness")
            added = self._extend_evaluation_to_reps(candidate, target_reps)
            if added > 0:
                changed = True
                self.store.append_event({
                    "event": "in_run_elite_confirmed",
                    "candidate_id": candidate["id"],
                    "added_evaluations": added,
                    "fitness_before": before,
                    "fitness_after": candidate.get("fitness"),
                    "eligible_rate": candidate.get("eligible_rate"),
                    "eligible_style": candidate.get("eligible_style"),
                })
                self.store.save_state(state)
        ranked_all = self._resolve_elite_ties(state, self._rank(target_pool))
        if changed or ranked_all != target_pool:
            if candidates is None:
                state["population"] = ranked_all
                self.store.save_state(state)
            return ranked_all
        return target_pool

    def _load_seed_records(self) -> list[dict]:
        seed_path_raw = self.config["population"].get("seed_prompts_path")
        if not seed_path_raw:
            return []
        seed_path = Path(seed_path_raw)
        if not seed_path.is_absolute():
            cfg_base = Path(self.config.get("_config_path", ".")).resolve()
            repo_root = cfg_base.parents[2] if len(cfg_base.parents) >= 3 else Path.cwd()
            if (repo_root / seed_path).exists():
                seed_path = repo_root / seed_path
        payload = json.loads(seed_path.read_text(encoding="utf-8"))
        raw_items = payload.get("candidates", []) if isinstance(payload, dict) else payload
        rules = {
            **self.config["prompt_rules"],
            "min_prompt_chars": self.config["population"]["min_prompt_chars"],
            "max_prompt_chars": self.config["population"]["max_prompt_chars"],
        }
        records, seen_prompts = [], set()
        for idx, item in enumerate(raw_items):
            prompt = (item.get("prompt") if isinstance(item, dict) else str(item)).strip()
            if not prompt or prompt in seen_prompts:
                continue
            seen_prompts.add(prompt)
            validation = validate_prompt(
                prompt, rules=rules, references=self.selection["references"],
                target_name=self.selection["target_name"],
                target_aliases=self.selection.get("target_aliases"),
                min_chars=self.config["population"]["min_prompt_chars"],
                max_chars=self.config["population"]["max_prompt_chars"],
            )
            if not validation["ok"]:
                continue
            src_id = item.get("id", f"seed-{idx}") if isinstance(item, dict) else f"seed-{idx}"
            records.append({
                "origin": "seed",
                "focus": f"seeded_from:{src_id}",
                "source_index": len(records),
                "prompt": prompt,
                "design_notes": f"精英种子热启动（源自 {src_id}）",
                "covered_dimensions": (item.get("covered_dimensions") if isinstance(item, dict) else None) or [],
                "valid": True,
                "validation": validation,
                "attempts": [{"attempt": 1, "validation": validation, "meta": {"seed_source": src_id}}],
                "model": getattr(self.llm, "model", None),
                "mock": bool(getattr(self.llm, "mock", False)),
            })
            if len(records) >= self.size:
                break
        return records

    # -- initialization ----------------------------------------------
    def _ensure_initial_population(self, state):
        init = state.setdefault("initialization", {"expected": self.size, "candidates": []})
        candidates = init.setdefault("candidates", [])
        if not candidates:
            seeded = self._load_seed_records()
            generated = list(seeded)
            if len(generated) < self.size:
                needed_cfg = {
                    **self.config,
                    "population": {**self.config["population"], "size": self.size - len(generated)},
                }
                generated.extend(initialize_population(self.llm, needed_cfg, self.selection))
            for index, record in enumerate(generated[:self.size]):
                kind = "s" if record.get("origin") == "seed" else "i"
                candidate = self._new_candidate(record, generation=0, index=index, kind=kind)
                candidates.append(candidate)
                self.store.append_event({
                    "event": "initial_candidate_created", "candidate_id": candidate["id"],
                    "valid": candidate["valid"], "origin": candidate["origin"],
                })
                self.store.save_state(state)
            self.store.write_json("initial_population.json", {
                "candidates": candidates,
                "note": "初始种群；fitness 在随后评估中填入。",
            })
        active_topics = self._active_topics_for_generation(int(state.get("generation", 0)))
        active_ids = [t["id"] for t in active_topics]
        state["active_topic_ids"] = active_ids
        for candidate in candidates:
            if candidate.get("valid") and (
                candidate.get("evaluation") is None
                or candidate.get("active_topic_ids") != active_ids
                or candidate.get("metric_tag") != self._metric_tag()
            ):
                self._evaluate(candidate, topics=active_topics)
                self.store.append_event({
                    "event": "initial_candidate_evaluated", "candidate_id": candidate["id"],
                    "fitness": candidate.get("fitness"), "eligible": candidate.get("eligible"),
                    "active_topic_ids": active_ids,
                })
                self.store.save_state(state)
        valid_evaluated = [c for c in candidates if c.get("evaluation") is not None]
        if not valid_evaluated:
            raise RuntimeError("初始种群没有产生任何可评估的候选 Prompt；请检查模型输出或提示词规则")
        if not state.get("population"):
            state["population"] = candidates
            state["generation"] = 0
            state["population"] = self._resolve_elite_ties(state, self._confirm_leaders_in_run(state))
        self.store.write_json("initial_population.json", {
            "candidates": candidates,
            "valid_evaluated": len(valid_evaluated),
            "note": "初始种群及评估结果。",
        })
        self.store.save_state(state)

    # -- ranking and selection ---------------------------------------
    @staticmethod
    def rank_key(candidate):
        fitness = candidate.get("fitness")
        return (
            1 if fitness is not None else 0,
            *selection_objective(candidate),
            float(fitness) if fitness is not None else 0.0,
            float(candidate.get("literary_quality_score") or 0.0),
            -float(candidate.get("score_std") or 0.0),
            -_stable_tiebreak(candidate["id"]),
        )

    def _rank(self, candidates):
        return sorted(candidates, key=self.rank_key, reverse=True)

    @staticmethod
    def _pareto_objectives(candidate: dict) -> tuple[float, float, float, float]:
        return (
            float(candidate.get("deterministic_style_score") or 0.0),
            float(candidate.get("judge_style_score") or 0.0),
            float(candidate.get("literary_quality_score") or 0.0),
            -float(candidate.get("cross_topic_penalty") or 0.0),
        )

    @classmethod
    def _dominates(cls, cand_a: dict, cand_b: dict) -> bool:
        va = cls._pareto_objectives(cand_a)
        vb = cls._pareto_objectives(cand_b)
        return all(a >= b - 1e-9 for a, b in zip(va, vb)) and any(a > b + 1e-9 for a, b in zip(va, vb))

    def _select_survivors(self, pool):
        self._last_selection_reasons = {}
        if not self.config["population"].get("pareto_niche_selection", False) or self.size < 3:
            selected = select_survivors(
                pool,
                size=self.size,
                rank_key=self.rank_key,
                genome=lambda c: c.get("prompt", ""),
                similarity=prompt_similarity,
                max_similarity=float(self.config["population"].get("survivor_max_similarity", 0.88)),
            )
            self._last_selection_reasons = {c["id"]: "selected_by_rank" for c in selected}
            return selected

        ranked = [c for c in self._rank(pool) if c.get("fitness") is not None]
        if not ranked:
            return []
        max_sim = float(self.config["population"].get("survivor_max_similarity", 0.82))
        selected: list[dict] = []
        selected_ids: set[str] = set()
        seen_prompts: set[str] = set()

        def _can_add(c: dict, *, check_sim: bool = True) -> bool:
            if c["id"] in selected_ids or c.get("fitness") is None:
                return False
            prompt = c.get("prompt", "")
            if prompt in seen_prompts:
                return False
            if check_sim and any(prompt_similarity(prompt, s.get("prompt", "")) >= max_sim for s in selected):
                return False
            return True

        def _pick(c: dict, reason: str) -> None:
            selected.append(c)
            selected_ids.add(c["id"])
            seen_prompts.add(c.get("prompt", ""))
            self._last_selection_reasons[c["id"]] = reason

        elite_slots = max(1, self.size - 2)
        for cand in ranked:
            if len(selected) >= elite_slots:
                break
            if _can_add(cand):
                _pick(cand, "selected_by_rank")

        best_elig = max((float(c.get("eligible_rate") or 0.0) for c in ranked), default=0.0)
        elig_floor = max(0.6, best_elig - 0.2)
        floor_pool = [c for c in ranked if float(c.get("eligible_rate") or 0.0) >= elig_floor]

        # Slot N-1: Pareto Frontier elite (non-dominated in remaining eligible pool)
        if len(selected) < self.size:
            rem = [c for c in floor_pool if _can_add(c)]
            pareto_front = [
                c for c in rem
                if not any(self._dominates(other, c) for other in floor_pool if other["id"] != c["id"])
            ]
            if not pareto_front:
                pareto_front = [
                    c for c in rem
                    if not any(self._dominates(other, c) for other in rem if other["id"] != c["id"])
                ]
            if pareto_front:
                _pick(pareto_front[0], "selected_by_pareto_frontier")

        # Slot N: Behavioral Niche elite (QDAIF-lite diversity preservation)
        if len(selected) < self.size:
            rem = [c for c in floor_pool if _can_add(c)]
            represented_niches = {(s.get("behavioral_niche") or {}).get("niche_key") for s in selected}
            has_low_lum = any(
                (s.get("behavioral_niche") or {}).get("luminous_bucket") == "low_luminous"
                for s in selected
            )
            chosen_niche = None
            if not has_low_lum:
                low_lum_cands = [
                    c for c in rem
                    if (c.get("behavioral_niche") or {}).get("luminous_bucket") == "low_luminous"
                ]
                if low_lum_cands:
                    chosen_niche = low_lum_cands[0]
            if chosen_niche is None:
                novel = [
                    c for c in rem
                    if (c.get("behavioral_niche") or {}).get("niche_key") not in represented_niches
                ]
                if novel:
                    chosen_niche = novel[0]
            if chosen_niche is not None:
                _pick(chosen_niche, "selected_by_behavioral_niche")

        for cand in ranked:
            if len(selected) >= self.size:
                break
            if _can_add(cand, check_sim=True):
                _pick(cand, "selected_by_rank")

        for cand in ranked:
            if len(selected) >= self.size:
                break
            if _can_add(cand, check_sim=False):
                _pick(cand, "selected_by_similarity_fallback")

        return selected

    def _selection_summary(self, generation, pool, survivors):
        survivor_ids = {c["id"] for c in survivors}
        ranked = self._rank(pool)
        max_sim = float(self.config["population"].get("survivor_max_similarity", 0.88))
        rows = []
        for rank, candidate in enumerate(ranked, 1):
            if candidate["id"] in survivor_ids:
                reason = self._last_selection_reasons.get(candidate["id"], "selected_by_rank")
            elif candidate.get("fitness") is None:
                reason = "not_evaluated_or_invalid_prompt"
            elif candidate.get("prompt") in {c.get("prompt") for c in survivors if c["id"] != candidate["id"]}:
                reason = "duplicate_prompt_of_another_survivor"
            elif any(prompt_similarity(candidate.get("prompt", ""), s.get("prompt", "")) >= max_sim for s in survivors):
                reason = "near_duplicate_niched_out"
            elif not candidate.get("eligible"):
                reason = "ineligible_constraints"
            else:
                reason = "lower_fitness_than_survivors"
            rows.append({
                "rank": rank,
                "candidate_id": candidate["id"],
                "parent_id": candidate.get("parent_id"),
                "origin": candidate.get("origin"),
                "strategy": (candidate.get("mutation") or {}).get("strategy") or candidate.get("focus"),
                "fitness": candidate.get("fitness"),
                "eligible": candidate.get("eligible"),
                "style_score": candidate.get("style_score"),
                "literary_quality_score": candidate.get("literary_quality_score"),
                "score_std": candidate.get("score_std"),
                "eligible_rate": candidate.get("eligible_rate"),
                "eligible_style": candidate.get("eligible_style"),
                "evaluation_count": candidate.get("evaluation_count"),
                "active_topic_ids": candidate.get("active_topic_ids"),
                "behavioral_niche": candidate.get("behavioral_niche"),
                "selected": candidate["id"] in survivor_ids,
                "reason": reason,
            })
        fitnesses = [c["fitness"] for c in pool if c.get("fitness") is not None]
        return {
            "generation": generation,
            "parents": [c["id"] for c in pool if c.get("generation", 0) < generation],
            "pool_size": len(pool),
            "survivor_ids": [c["id"] for c in survivors],
            "ranking": rows,
            "statistics": {
                "count": len(fitnesses),
                "best": round(max(fitnesses), 4) if fitnesses else None,
                "mean": round(statistics.mean(fitnesses), 4) if fitnesses else None,
                "median": round(statistics.median(fitnesses), 4) if fitnesses else None,
                "std": round(statistics.pstdev(fitnesses), 4) if len(fitnesses) > 1 else 0.0,
            },
            "created_at": utc_now(),
        }

    def _crossover_pairs(self, parents, count: int):
        return crossover_pairs(
            parents,
            count=count,
            rank_key=self.rank_key,
            genome=lambda c: c.get("prompt", ""),
            similarity=prompt_similarity,
            eligible=lambda p: p.get("valid") and p.get("fitness") is not None,
        )

    # -- one generation ----------------------------------------------
    def _sync_parents_to_active_topics(self, state, parents, active_topics, generation: int) -> None:
        active_ids = [t["id"] for t in active_topics]
        target_tag = self._metric_tag()
        changed = False
        for idx, parent in enumerate(parents, 1):
            if not parent.get("valid", True):
                continue
            if (
                parent.get("active_topic_ids") == active_ids
                and parent.get("metric_tag") == target_tag
                and parent.get("evaluation") is not None
            ):
                continue
            state["stage_detail"] = (
                f"第 {generation} 代父代轮换题目重评中（{idx}/{len(parents)}：{parent['id']}）"
            )
            self.store.save_state(state)
            self._evaluate(parent, topics=active_topics)
            parent.pop("pairwise_tiebreak_bonus", None)
            parent.pop("pairwise_summary", None)
            changed = True
            self.store.append_event({
                "event": "parent_synced_to_active_topics",
                "generation": generation,
                "candidate_id": parent["id"],
                "active_topic_ids": active_ids,
                "fitness": parent.get("fitness"),
                "eligible_style": parent.get("eligible_style"),
            })
            self.store.save_state(state)
        if changed:
            state.pop("stage_detail", None)
            self.store.save_state(state)

    def _run_generation(self, state, generation):
        active_topics = self._active_topics_for_generation(generation)
        active_ids = [t["id"] for t in active_topics]
        state["active_topic_ids"] = active_ids

        pending = state.get("pending_generation")
        if pending and pending.get("generation") == generation:
            parents = state["population"]
            children = pending.setdefault("children", [])
        else:
            parents = state["population"]
            children = []
            state["pending_generation"] = {
                "generation": generation,
                "parent_ids": [p["id"] for p in parents],
                "active_topic_ids": active_ids,
                "children": children,
            }
            self.store.save_state(state)

        self._sync_parents_to_active_topics(state, parents, active_topics, generation)
        ranked_parents = self._rank(parents)

        history = state.get("fitness_history") or []
        stale = int(history[-1].get("stale_generations", 0)) if history else 0
        pop_cfg = self.config["population"]
        dropout_enabled = bool(pop_cfg.get("clause_dropout_enabled", True))
        reframe_enabled = bool(pop_cfg.get("disruptive_reframe_enabled", True))
        base_mut_temp = float(pop_cfg["mutation_temperature"])
        boosted_temp = min(1.2, base_mut_temp + float(pop_cfg.get("stagnation_temp_boost", 0.25)))

        done_mutation_parents = {
            child.get("parent_id")
            for child in children
            if str(child.get("origin") or "").startswith("mutation")
        }
        p0 = ranked_parents[0] if ranked_parents else None
        p0_needs_dropout = bool(
            dropout_enabled
            and p0 is not None
            and (
                len(p0.get("prompt", "")) > 420
                or float((p0.get("cross_topic_diagnostics") or {}).get("luminous_ending_penalty") or 0.0) > 0.0
                or stale >= 1
            )
        )
        reframe_count = 0
        for index, parent in enumerate(ranked_parents):
            if parent["id"] in done_mutation_parents:
                continue
            analysis = analyze_candidate(
                self.llm, self.config, parent, parent.get("evaluation") or {}, self.selection,
            )
            parent["analysis"] = analysis
            self.store.write_json(f"analyses/{parent['id']}.json", analysis)
            self.store.append_event({
                "event": "difference_analysis", "candidate_id": parent["id"],
                "fallback": bool(analysis.get("fallback")),
            })

            if len(ranked_parents) >= 4:
                if index == 0:
                    op_mode = "dropout" if p0_needs_dropout else "guided"
                elif index == 1:
                    op_mode = "guided" if p0_needs_dropout else ("dropout" if dropout_enabled else "guided")
                elif index == 2:
                    op_mode = "reframe" if reframe_enabled else "guided"
                else:
                    op_mode = "reframe" if (reframe_enabled and (stale >= 1 or index % 2 == 1)) else "guided"
            else:
                if index == 0:
                    op_mode = "dropout" if (dropout_enabled and stale >= 1) else "guided"
                else:
                    op_mode = "reframe" if reframe_enabled else "guided"

            contrast_parent = None
            if op_mode == "reframe" and len(ranked_parents) > 1:
                others = [p for p in ranked_parents if p["id"] != parent["id"]]
                contrast_parent = min(
                    others,
                    key=lambda o: prompt_similarity(parent.get("prompt", ""), o.get("prompt", "")),
                )

            try:
                if op_mode == "dropout":
                    mutated = dropout_mutate_candidate(
                        self.llm, self.config, parent, analysis, self.selection,
                        round_id=f"g{generation:02d}",
                        temperature_override=boosted_temp if stale >= 1 else base_mut_temp,
                    )
                    child_origin, child_kind = "mutation_dropout", "d"
                elif op_mode == "reframe":
                    mutated = disruptive_reframe_candidate(
                        self.llm, self.config, parent, analysis, self.selection,
                        round_id=f"g{generation:02d}",
                        lens_index=generation + index + reframe_count,
                        contrast_parent=contrast_parent,
                        temperature_override=boosted_temp,
                    )
                    reframe_count += 1
                    child_origin, child_kind = "mutation_reframe", "r"
                else:
                    mutated = mutate_candidate(
                        self.llm, self.config, parent, analysis, self.selection,
                        round_id=f"g{generation:02d}", strategy_index=generation + index,
                        temperature_override=boosted_temp if stale >= 2 else base_mut_temp,
                    )
                    child_origin, child_kind = "mutation", "m"
            except LLMOutputError as exc:
                mutated = {
                    "prompt": parent.get("prompt", ""),
                    "valid": False,
                    "validation": {"ok": False, "errors": [str(exc)], "warnings": [], "metrics": {}},
                    "changes": [], "preserved": [], "summary": "", "attempts": [],
                    "model": getattr(self.llm, "model", None), "mock": bool(getattr(self.llm, "mock", False)),
                }
                child_origin = {"dropout": "mutation_dropout", "reframe": "mutation_reframe"}.get(op_mode, "mutation")
                child_kind = {"dropout": "d", "reframe": "r"}.get(op_mode, "m")
            except RuntimeError as exc:
                if not is_output_truncation_error(exc):
                    raise
                mutated = {
                    "prompt": parent.get("prompt", ""),
                    "valid": False,
                    "validation": {"ok": False, "errors": [f"变异输出被截断：{exc}"], "warnings": [], "metrics": {}},
                    "changes": [], "preserved": [], "summary": "", "attempts": [],
                    "model": getattr(self.llm, "model", None), "mock": bool(getattr(self.llm, "mock", False)),
                }
                child_origin = {"dropout": "mutation_dropout", "reframe": "mutation_reframe"}.get(op_mode, "mutation")
                child_kind = {"dropout": "d", "reframe": "r"}.get(op_mode, "m")
            child = self._new_candidate(
                {**mutated, "origin": child_origin}, generation=generation, index=index,
                kind=child_kind, parent=parent,
            )
            child["analysis_id"] = parent["id"]
            if child["valid"]:
                self._evaluate(child, topics=active_topics)
            else:
                self.store.append_event({
                    "event": "mutation_invalid", "candidate_id": child["id"],
                    "parent_id": parent["id"], "origin": child_origin,
                    "errors": (child.get("validation") or {}).get("errors"),
                })
            children.append(child)
            self._record_child_artifacts(state, generation, child)

        crossover_count = int(pop_cfg.get("crossover_count", 0))
        pairs = self._crossover_pairs(ranked_parents, crossover_count)
        done_crossovers = {
            child.get("parent_id") for child in children if child.get("origin") == "crossover"
        }
        for pair_idx, (pa, pb) in enumerate(pairs):
            pair_key = f"{pa['id']}+{pb['id']}"
            if pair_key in done_crossovers:
                continue
            try:
                crossed = crossover_candidates(
                    self.llm, self.config, pa, pb, self.selection,
                    round_id=f"g{generation:02d}", pair_index=pair_idx,
                )
            except LLMOutputError as exc:
                crossed = {
                    "prompt": "",
                    "valid": False,
                    "validation": {"ok": False, "errors": [str(exc)], "warnings": [], "metrics": {}},
                    "changes": [], "preserved": [], "summary": "", "attempts": [],
                    "model": getattr(self.llm, "model", None), "mock": bool(getattr(self.llm, "mock", False)),
                }
            except RuntimeError as exc:
                if not is_output_truncation_error(exc):
                    raise
                crossed = {
                    "prompt": "",
                    "valid": False,
                    "validation": {"ok": False, "errors": [f"重组输出被截断：{exc}"], "warnings": [], "metrics": {}},
                    "changes": [], "preserved": [], "summary": "", "attempts": [],
                    "model": getattr(self.llm, "model", None), "mock": bool(getattr(self.llm, "mock", False)),
                }
            child = self._new_candidate(
                {**crossed, "origin": "crossover"}, generation=generation, index=pair_idx,
                kind="x", extra_parents=[pa, pb],
            )
            if child["valid"]:
                self._evaluate(child, topics=active_topics)
            else:
                self.store.append_event({
                    "event": "crossover_invalid", "candidate_id": child["id"],
                    "parent_id": child["parent_id"],
                    "errors": (child.get("validation") or {}).get("errors"),
                })
            children.append(child)
            self._record_child_artifacts(state, generation, child)

        immigrant_count = int(pop_cfg.get("immigrant_count", 0))
        done_immigrants = {
            child.get("source_index")
            for child in children
            if child.get("origin") == "immigrant"
        }
        seed = int(self.config["experiment"]["seed"])
        for imm_idx in range(immigrant_count):
            if imm_idx in done_immigrants:
                continue
            imm = generate_random_immigrant(
                self.llm, self.config, self.selection,
                generation=generation, immigrant_index=imm_idx, seed=seed,
            )
            sampled_ids = imm.get("sampled_reference_ids") or []
            child = self._new_candidate(
                {**imm, "origin": "immigrant"}, generation=generation, index=imm_idx, kind="z",
            )
            child["mutation"] = {
                "strategy": "zero_order_immigrant",
                "changes": [{"op": "zero_order_reset", "target": "独立随机抽样", "reason": imm.get("focus", "")}],
                "preserved": [],
                "resolved_conflicts": [],
                "summary": f"从15首参考诗随机采样{len(sampled_ids)}首零阶重建新风格分支",
                "sampled_reference_ids": sampled_ids,
                "valid": child["valid"],
                "validation": child.get("validation"),
            }
            if child["valid"]:
                self._evaluate(child, topics=active_topics)
            else:
                self.store.append_event({
                    "event": "immigrant_invalid", "candidate_id": child["id"],
                    "errors": (child.get("validation") or {}).get("errors"),
                })
            children.append(child)
            self._record_child_artifacts(state, generation, child)

        pool = parents + children
        survivors = self._select_survivors(pool)
        # Reconfirm leaders on active_topics if confirmation_repetitions > 0; run symmetric pairwise tiebreaks.
        in_run_k = min(int(pop_cfg.get("in_run_confirm_top_k", 0)), self.size)
        confirm_reps = int(self.config["evaluation"].get("confirmation_repetitions", 0))
        if in_run_k > 0 and confirm_reps > 0 and self.llm is not None:
            target_reps = int(self.config["generation"]["repetitions"]) + confirm_reps
            for cand in [c for c in self._rank(survivors) if c.get("fitness") is not None][:in_run_k]:
                self._extend_evaluation_to_reps(cand, target_reps, topics=active_topics)
        survivors = self._resolve_elite_ties(state, self._rank(survivors))
        state["population"] = survivors
        state["generation"] = generation
        state["pending_generation"] = None
        summary = self._selection_summary(generation, pool, survivors)
        summary["parents"] = [p["id"] for p in parents]
        summary["children"] = [c["id"] for c in children]
        summary["active_topic_ids"] = active_ids
        state.setdefault("generations", []).append(summary)
        self.store.write_json(f"population/gen_{generation:03d}.json", {
            "generation": generation,
            "active_topic_ids": active_ids,
            "parents": parents,
            "children": children,
            "survivors": survivors,
            "summary": summary,
        })
        return summary

    def _record_child_artifacts(self, state, generation, child):
        state.setdefault("all_children", []).append({
            "generation": generation,
            "id": child["id"],
            "origin": child.get("origin"),
            "parent_id": child.get("parent_id"),
            "valid": child["valid"],
            "fitness": child.get("fitness"),
            "eligible": child.get("eligible"),
            "eligible_rate": child.get("eligible_rate"),
            "eligible_style": child.get("eligible_style"),
            "changes": (child.get("mutation") or {}).get("changes", []),
            "summary": (child.get("mutation") or {}).get("summary", ""),
            "prompt": child["prompt"],
        })
        self.store.write_json(f"mutations/{child['id']}.json", {
            "child_id": child["id"],
            "origin": child.get("origin"),
            "parent_id": child.get("parent_id"),
            "prompt": child["prompt"],
            "valid": child["valid"],
            "validation": child.get("validation"),
            "mutation": child.get("mutation"),
        })
        self.store.save_state(state)
        self.store.append_event({
            "event": "child_evaluated", "candidate_id": child["id"],
            "origin": child.get("origin"), "parent_id": child.get("parent_id"),
            "valid": child["valid"], "fitness": child.get("fitness"),
            "eligible_rate": child.get("eligible_rate"),
            "eligible_style": child.get("eligible_style"),
        })

    def _write_checkpoint(self, state, generation, *, force=False):
        interval = self.config["population"].get("checkpoint_every", 0)
        if not force and (not interval or generation % interval != 0):
            return
        ranked = self._rank(state["population"])
        best = ranked[0] if ranked else None
        gen_summaries = state.get("generations") or []
        snapshot = {
            "generation": generation,
            "created_at": utc_now(),
            "best_candidate_id": best["id"] if best else None,
            "best_fitness": best.get("fitness") if best else None,
            "best_eligible_rate": best.get("eligible_rate") if best else None,
            "best_eligible_style": best.get("eligible_style") if best else None,
            "population": ranked,
            "generation_summary": gen_summaries[-1] if gen_summaries else {},
            "fitness_history": state.get("fitness_history", []),
            "note": f"第 {generation} 代快照；完整逐代文件在 population/gen_*.json。",
        }
        self.store.write_json(f"checkpoints/gen_{generation:03d}/snapshot.json", snapshot)
        if best:
            self.store.write_text(f"checkpoints/gen_{generation:03d}/best_prompt.txt", best.get("prompt", "") + "\n")
            rows = [
                f"# Generation {generation:03d} checkpoint",
                "",
                "| rank | candidate | eligible_rate | eligible_style | fitness | evals |",
                "|---|---|---:|---:|---:|---:|",
            ]
            for rank, candidate in enumerate(ranked, 1):
                rows.append(
                    f"| {rank} | {candidate['id']} | {candidate.get('eligible_rate')} | "
                    f"{candidate.get('eligible_style')} | {candidate.get('fitness')} | "
                    f"{candidate.get('evaluation_count')} |"
                )
            rows.append("")
            self.store.write_text(f"checkpoints/gen_{generation:03d}/leaderboard.md", "\n".join(rows))
        self.store.append_event({"event": "checkpoint", "generation": generation, "best": best.get("fitness") if best else None})

    def _pause_after_generation(self, state, generation: int, stop_after_gen: int):
        self._write_checkpoint(state, generation, force=True)
        ranked = self._rank(state["population"])
        if ranked:
            state["best_candidate_id"] = ranked[0]["id"]
            state["best_fitness"] = ranked[0].get("fitness")
        state["stopped_after_gen"] = int(stop_after_gen)
        state["status"] = "paused_after_gen"
        self.store.append_event({
            "event": "paused_after_gen",
            "generation": generation,
            "stop_after_gen": int(stop_after_gen),
            "best_candidate_id": state.get("best_candidate_id"),
            "best_fitness": state.get("best_fitness"),
        })
        self.store.update_status(state, "paused_after_gen")
        return state

    # -- confirmation and finalization --------------------------------
    def _confirm_top(self, state):
        ev = self.config["evaluation"]
        top_k = min(ev.get("confirmation_top_k", 0), self.size)
        reps = ev.get("confirmation_repetitions", 0)
        if top_k <= 0 or reps <= 0:
            return None
        target_reps = int(self.config["generation"]["repetitions"]) + int(reps)
        confirmation = state.get("confirmation")
        if not confirmation:
            shortlist = [c["id"] for c in self._rank(state["population"]) if c.get("fitness") is not None][:top_k]
            confirmation = {"completed": False, "top_k": top_k, "repetitions": reps,
                            "target_repetitions": target_reps, "shortlist": shortlist, "rows": []}
            state["confirmation"] = confirmation
            self.store.save_state(state)
        candidates = {c["id"]: c for c in state["population"]}
        confirmations = confirmation["rows"]
        done = {row["candidate_id"] for row in confirmations if row["completed"]}
        for candidate_id in confirmation["shortlist"]:
            if candidate_id in done:
                continue
            candidate = candidates[candidate_id]
            fitness_before = candidate.get("fitness")
            active_topics = self._active_topics_for_generation(int(state.get("generation", 0)))
            added = self._extend_evaluation_to_reps(candidate, target_reps, topics=active_topics)
            confirmations.append({
                "candidate_id": candidate["id"], "completed": True,
                "added_evaluations": added,
                "fitness_before": fitness_before, "fitness_after": candidate.get("fitness"),
                "eligible_rate": candidate.get("eligible_rate"),
                "eligible_style": candidate.get("eligible_style"),
                "evaluation_count": candidate.get("evaluation_count"),
            })
            self.store.append_event({
                "event": "confirmation_evaluated", "candidate_id": candidate["id"],
                "added_evaluations": added, "fitness": candidate.get("fitness"),
                "eligible_rate": candidate.get("eligible_rate"),
                "eligible_style": candidate.get("eligible_style"),
            })
            self.store.save_state(state)
        confirmation["completed"] = True
        state["population"] = self._resolve_elite_ties(state, self._rank(state["population"]))
        self.store.save_state(state)
        return state["confirmation"]

    def _finalize(self, state):
        ranked = self._rank(state["population"])
        evaluated = [c for c in ranked if c.get("fitness") is not None]
        confirmation = state.get("confirmation")
        if confirmation and "shortlist" in confirmation:
            if not confirmation["completed"]:
                raise RuntimeError("候选确认重评尚未完成")
            evaluated = [c for c in evaluated if c["id"] in confirmation["shortlist"]]
        if not evaluated:
            raise RuntimeError("最终种群没有可评估的候选")
        best = evaluated[0]
        state["best_candidate_id"] = best["id"]
        state["final_population_ids"] = [c["id"] for c in ranked]
        state["best_fitness"] = best["fitness"]
        state["final_prompt"] = {
            "prompt": best["prompt"],
            "candidate_id": best["id"],
            "fitness": best["fitness"],
            "eligible": best.get("eligible"),
            "style_score": best.get("style_score"),
            "deterministic_style_score": best.get("deterministic_style_score"),
            "judge_style_score": best.get("judge_style_score"),
            "literary_quality_score": best.get("literary_quality_score"),
            "topic_adherence": best.get("topic_adherence"),
            "originality": best.get("originality"),
            "eligible_rate": best.get("eligible_rate"),
            "eligible_style": best.get("eligible_style"),
            "pairwise_tiebreak_bonus": best.get("pairwise_tiebreak_bonus", 0.0),
            "pairwise_summary": best.get("pairwise_summary"),
            "score_std": best.get("score_std"),
            "evaluation_count": best.get("evaluation_count"),
            "prompt_length_chars": best.get("prompt_length_chars"),
            "prompt_length_penalty": best.get("prompt_length_penalty"),
            "generation": best.get("generation"),
            "parent_id": best.get("parent_id"),
            "origin": best.get("origin"),
            "rubric_version": self.config["evaluation"]["rubric_version"],
            "feature_schema": self.config["evaluation"].get("feature_schema"),
            "judge_model": getattr(self.judge_llm, "model", None),
            "same_model_as_generator": bool(getattr(self.judge_llm, "same_model_as_generator", True)),
            "is_mock": bool(getattr(self.llm, "mock", False)),
            "run_id": state["run_id"],
            "created_at": utc_now(),
            "limitations": [
                "这是通过生成实验搜索到的风格控制 Prompt，不是诗人原始创作指令。",
                "适应度包含 LLM 评审，即使切换同家族不同模型仍可能存在评测偏好。",
                "有限语料与测试题目；审美结论仍需结合人工盲评抽查。",
            ] + (["MOCK 运行：Prompt 与分数均为模拟数据，不是研究结论。"] if state.get("is_mock") else []),
        }
        self.store.write_json("final_prompt.json", state["final_prompt"])
        self.store.write_text("final_prompt.txt", best["prompt"] + "\n")
        self.store.write_json("final_population.json", {
            "candidates": ranked,
            "best_candidate_id": best["id"],
        })
        self.store.save_state(state)
        return best

    # -- main loop ----------------------------------------------------
    def reevaluate_population(self, state):
        """Re-evaluate current parents under updated metrics when resuming."""
        pop = state.get("population", [])
        if not pop:
            return state
        target_tag = (
            f"{self.config['evaluation']['rubric_version']}+"
            f"{self.config['evaluation'].get('feature_schema')}"
        )
        active_topics = self._active_topics_for_generation(int(state.get("generation", 0)))
        active_ids = [t["id"] for t in active_topics]
        state["active_topic_ids"] = active_ids
        total = len(pop)
        reevaluated_count = 0
        try:
            for idx, cand in enumerate(pop, 1):
                if (
                    cand.get("metric_tag") == target_tag
                    and cand.get("active_topic_ids") == active_ids
                    and cand.get("evaluation") is not None
                ):
                    continue
                if not cand.get("valid", True):
                    continue
                state["stage_detail"] = f"父代指标重评中（{idx}/{total}：{cand['id']}）"
                if state.get("status") != "running":
                    self.store.update_status(state, "running")
                else:
                    self.store.save_state(state)
                self._evaluate(cand, topics=active_topics)
                cand.pop("pairwise_tiebreak_bonus", None)
                cand.pop("pairwise_summary", None)
                cand["metric_tag"] = target_tag
                reevaluated_count += 1
                self.store.append_event({
                    "event": "parent_reevaluated",
                    "candidate_id": cand["id"],
                    "index": idx,
                    "total": total,
                    "metric_tag": target_tag,
                    "fitness": cand.get("fitness"),
                    "eligible_rate": cand.get("eligible_rate"),
                    "eligible_style": cand.get("eligible_style"),
                })
                self.store.save_state(state)

            if reevaluated_count > 0 or state.get("reevaluated_under_metric_tag") != target_tag:
                state["stage_detail"] = "父代重评完成，正在确认领先精英"
                self.store.save_state(state)
                self._confirm_leaders_in_run(state)
                state["population"] = self._rank(state["population"])
                if state["population"]:
                    state["best_candidate_id"] = state["population"][0]["id"]
                    state["best_fitness"] = state["population"][0].get("fitness")
                state["reevaluated_under_metric_tag"] = target_tag
                state.pop("stage_detail", None)
                self.store.append_event({
                    "event": "parents_reevaluated",
                    "metric_tag": target_tag,
                    "reevaluated_count": reevaluated_count,
                    "population_size": len(state["population"]),
                    "best_candidate_id": state.get("best_candidate_id"),
                    "best_fitness": state.get("best_fitness"),
                })
                self.store.save_state(state)
            else:
                state.pop("stage_detail", None)
            return state
        except BudgetExhausted as exc:
            state["budget_exhausted"] = {"message": str(exc), "at": utc_now()}
            self.store.update_status(state, "budget_exhausted")
            self.store.append_event({
                "event": "budget_exhausted",
                "message": str(exc),
                "during": "reevaluate_population",
            })
            if not self.config["budget"].get("stop_on_budget_exhausted", True):
                raise
            return state

    def run(self, state, *, stop_after_gen: int | None = None):
        try:
            state.pop("stopped_after_gen", None)
            state.pop("stage_detail", None)
            self._ensure_initial_population(state)
            if stop_after_gen is not None and state["generation"] >= stop_after_gen:
                return self._pause_after_generation(state, state["generation"], stop_after_gen)

            max_generations = self.config["population"]["generations"]
            patience = self.config["population"].get("patience", 0)
            min_improvement = self.config["population"].get("min_improvement", 0.0)
            history = state.get("fitness_history", [])
            last_history = history[-1] if history else None
            best_objective = (
                tuple(last_history["best_objective"]) if last_history
                else selection_objective(self._rank(state["population"])[0])
            )
            stale = int(last_history.get("stale_generations", 0)) if last_history else 0
            while state["generation"] < max_generations and not state.get("early_stopped"):
                generation = state["generation"] + 1
                summary = self._run_generation(state, generation)
                leader = self._rank(state["population"])[0]
                current = selection_objective(leader)
                if (current[0] > best_objective[0] or
                        (current[0] == best_objective[0] and current[1] > best_objective[1] + min_improvement)):
                    best_objective = current
                    stale = 0
                else:
                    stale += 1
                state.setdefault("fitness_history", []).append({
                    "generation": generation,
                    "best": leader.get("fitness"),
                    "leader_id": leader["id"],
                    "eligible_rate": current[0],
                    "eligible_style": leader.get("eligible_style"),
                    "mean": summary["statistics"]["mean"],
                    "std": summary["statistics"]["std"],
                    "best_objective": list(best_objective),
                    "stale_generations": stale,
                })
                if patience and stale >= patience:
                    state["early_stopped"] = {
                        "generation": generation, "patience": patience,
                        "min_improvement": min_improvement,
                        "reason": "连续多代合格率和合格作品风格分均未改善至阈值",
                    }
                    self.store.append_event({"event": "early_stop", **state["early_stopped"]})
                reached_stop = stop_after_gen is not None and generation >= stop_after_gen
                self._write_checkpoint(state, generation, force=reached_stop)
                self.store.save_state(state)
                self.store.append_event({
                    "event": "generation_complete", "generation": generation,
                    "leader": leader["id"], "eligible_rate": current[0],
                    "eligible_style": leader.get("eligible_style"), "survivors": summary["survivor_ids"],
                })
                if reached_stop:
                    return self._pause_after_generation(state, generation, stop_after_gen)

            self._confirm_top(state)
            self._finalize(state)
            state["status"] = "optimization_completed"
            self.store.update_status(state, "optimization_completed")
            return state
        except BudgetExhausted as exc:
            state["budget_exhausted"] = {"message": str(exc), "at": utc_now()}
            self.store.update_status(state, "budget_exhausted")
            self.store.append_event({"event": "budget_exhausted", "message": str(exc)})
            if not self.config["budget"].get("stop_on_budget_exhausted", True):
                raise
            return state
