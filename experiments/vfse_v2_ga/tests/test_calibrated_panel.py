import json
from pathlib import Path
import unittest

from experiments.vfse_v2_ga.config import load_config
from experiments.vfse_v2_ga.evaluator import judge_poem, _per_poem_fitness
from experiments.vfse_v2_ga.validation import PANEL_V2_SUBSTANCE_DIMS, PANEL_V2_CRAFT_DIMS


class PanelStub:
    mock = True
    def __init__(self, insight=4.5, flag=False):
        self.insight, self.flag, self.payloads = insight, flag, []
    def call_json(self, **kwargs):
        payload = json.loads(kwargs["user"])
        self.payloads.append(payload)
        substance = payload["kind"].endswith("substance")
        dims = PANEL_V2_SUBSTANCE_DIMS if substance else PANEL_V2_CRAFT_DIMS
        data = dict(dimensions={k: dict(score=self.insight if k == "original_macro_insight" else 4.5,
                    evidence=["T" if "candidate_evidence_spans" in payload else "树"],
                    rationale="模拟输入，只测试协议", uncertainty="low") for k in dims},
                    overall_notes="模拟", confidence="high")
        if substance:
            data["clarity_depth_gap_flag"] = self.flag
        if "user_preference_examples" in payload:
            examples = payload["user_preference_examples"]
            data["preference_comparison"] = dict(
                high_anchor=next(a["label"] for a in examples if a["user_rating"] >= 4),
                low_anchor=next(a["label"] for a in examples if a["user_rating"] <= 2),
                explanation="模拟对照，只验证结构，不作为文学判断的证据")
        assert kwargs["validator"](data) == []
        return data, {"mock": True}


class CalibratedPanelTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(Path(__file__).resolve().parents[1]/"config_judge_v3.yaml")
        self.assertEqual(self.config["evaluation"]["judge_mode"], "calibrated_v2")
        self.poem = dict(title="树", text="树站在地上\n我在风里")
    def test_insight_failure_cannot_be_rescued_by_polished_surface(self):
        judge, _ = judge_poem(PanelStub(2), self.config, {"references": []}, {"topic":"树"}, self.poem)
        result = _per_poem_fitness(self.config, {"score":100}, judge, True, {"copy_flag":False})
        self.assertFalse(result["eligible"])
        self.assertLessEqual(result["judge_style_score"], 50)
    def test_semantic_failure_flag_remains_an_actual_gate(self):
        judge, _ = judge_poem(PanelStub(4.5, True), self.config, {"references": []}, {"topic":"树"}, self.poem)
        self.assertFalse(_per_poem_fitness(self.config, {"score":100}, judge, True, {"copy_flag":False})["eligible"])
    def test_titles_passed_self_reference_removed_without_source_labels(self):
        llm = PanelStub()
        selection = {"references":[self.poem,dict(title="另一首",text="另一行")]}
        judge_poem(llm, self.config, selection, {"topic":"树"}, self.poem)
        self.assertEqual(len(llm.payloads), 2)
        for payload in llm.payloads:
            self.assertEqual(payload["reference_poems"], [{"label":"参考作品1","text":"另一行","title":"另一首"}])
            self.assertNotIn("human_score", payload)

    def test_id_evidence_and_personal_preference_survive_full_judge_path(self):
        self.config["evaluation"].update(evidence_format="line_ids", use_preference_examples=True)
        llm = PanelStub()
        judge, _ = judge_poem(llm, self.config, {"references": []}, {"topic":"树"}, self.poem)
        for dim in judge["dimensions"].values():
            self.assertEqual(dim["evidence"], ["树"])
            self.assertEqual(dim["evidence_ids"], ["T"])
        self.assertIn("偏好对照", judge["reading"]["substance"])
        self.assertIn("user_preference_examples", llm.payloads[0])

    def test_pairwise_uses_same_preference_examples_and_excludes_both_targets(self):
        from experiments.vfse_v2_ga.calibrated_panel import prepare_pairwise, preference_examples
        self.config["evaluation"]["use_preference_examples"] = True
        examples = preference_examples(self.config, {}, self.poem)
        first, second = examples[0], examples[1]
        payload, system = prepare_pairwise(self.config, {}, dict(poem_1=first, poem_2=second))
        remaining = [a["text"] for a in payload["user_preference_examples"]]
        self.assertNotIn(first["text"], remaining)
        self.assertNotIn(second["text"], remaining)
        self.assertIn("实际人工偏好优先", system)

    def test_cost_estimate_includes_preference_examples_without_extra_call_claims(self):
        from experiments.vfse_v2_ga.run import estimate_experiment
        selection = {"references": [], "held_out": []}
        self.config["evaluation"]["use_preference_examples"] = False
        without = estimate_experiment(self.config, selection)
        self.config["evaluation"]["use_preference_examples"] = True
        with_examples = estimate_experiment(self.config, selection)
        self.assertGreater(with_examples["tokens"]["input_estimate"], without["tokens"]["input_estimate"])
        self.assertEqual(with_examples["expected_api_calls"], without["expected_api_calls"])


if __name__ == "__main__":
    unittest.main()
