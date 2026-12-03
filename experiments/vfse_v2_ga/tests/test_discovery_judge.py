"""Contract tests for grounded judging, eligibility and legacy isolation."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from experiments.vfse_v2_ga.config import load_config
from experiments.vfse_v2_ga.discovery_judge import CRAFT_DIMS, SUBSTANCE_DIMS, validate_result
from experiments.vfse_v2_ga.evaluator import _per_poem_fitness, judge_poem

BASE = Path(__file__).resolve().parents[1]


def response(dims, score=4):
    reading = dict(discovery="颜色与照明关系", grounding=["黄与光的感官联系"], topic_relation="回应题目", substitution_test="替换会失去颜色联系") if dims == SUBSTANCE_DIMS else dict(
        strongest_line="柠檬", deletion_test="删除失去物象", ending_function="完成联系", style_relation="短制判断")
    return dict(reading=reading, dimensions={k: dict(score=score, evidence=["柠檬"], rationale="词义关系成立", uncertainty="low") for k in dims}, overall_notes="test", confidence="high")


class StubLLM:
    def __init__(self):
        self.calls = []

    def call_json(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["purpose"].endswith("critic"):
            data = dict(risk_level="none", risk_type="none", evidence=["柠檬"], rationale="感官关系成立", valid_part="命名")
        else:
            data = response(SUBSTANCE_DIMS if kwargs["purpose"].endswith("substance") else CRAFT_DIMS)
        assert kwargs["validator"](data) == []
        return data, {"mock": True}


class DiscoveryJudgeTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(BASE / "config_gen7.yaml")
        self.config["evaluation"].update(judge_mode="discovery_v1", judge_layout="split",
            style_dimension_weights={"discovery_validity": .45, "expression_necessity": .35, "style_fidelity": .20})
        self.poem = dict(title="柠檬", text="手中一个柠檬\n照亮夜晚")

    def test_fabricated_or_reference_only_quotes_rejected(self):
        data = response(SUBSTANCE_DIMS)
        data["dimensions"]["discovery_validity"]["evidence"] = ["诗中不存在的引用"]
        self.assertTrue(any("引文" in s for s in validate_result(data, SUBSTANCE_DIMS, self.poem)))

    def test_unsupported_reading_and_uncertainty_rejected(self):
        data = response(SUBSTANCE_DIMS)
        data["reading"]["grounding"] = []
        data["dimensions"]["discovery_validity"]["uncertainty"] = "certain"
        self.assertEqual(len(validate_result(data, SUBSTANCE_DIMS, self.poem)), 2)

    def test_title_preserved_target_removed_labels_not_sent(self):
        import json
        llm = StubLLM()
        selection = {"references": [dict(title="柠檬", text=self.poem["text"], poem_id="self"), dict(title="别的标题", text="别的正文", poem_id="other")]}
        judge, _ = judge_poem(llm, self.config, selection, {"topic": "灯"}, self.poem)
        self.assertEqual(len(llm.calls), 3)
        for call in llm.calls:
            data = json.loads(call["user"])
            self.assertEqual(data["poem"]["title"], "柠檬")
            if not call["purpose"].endswith("critic"):
                self.assertEqual(len(data["reference_poems"]), 1)
                self.assertEqual(data["reference_poems"][0]["title"], "别的标题")
            else:
                self.assertNotIn("reference_poems", data)
            self.assertNotIn("human_score", data)
        self.assertIn("reading", judge["raw"])

    def test_surface_score_cannot_rescue_invalid_discovery(self):
        dims = {**response(SUBSTANCE_DIMS)["dimensions"], **response(CRAFT_DIMS)["dimensions"]}
        dims["discovery_validity"]["score"] = 2.75
        judge = {"dimensions": dims}
        score = _per_poem_fitness(self.config, {"score": 100}, judge, True, {"copy_flag": False})
        self.assertFalse(score["eligible"])
        dims["discovery_validity"]["score"] = 3
        self.assertTrue(_per_poem_fitness(self.config, {"score": 100}, judge, True, {"copy_flag": False})["eligible"])

    def test_legacy_config_unchanged(self):
        legacy = load_config(BASE / "config_gen7.yaml")
        self.assertEqual(legacy["evaluation"]["judge_mode"], "panel_v2")
        self.assertEqual(legacy["corpus"]["reference_count"], 15)

    def test_live_evolution_blocked_before_api_without_human_acceptance(self):
        import tempfile
        from experiments.vfse_v2_ga.run import run_experiment
        with tempfile.TemporaryDirectory() as tmp, patch("experiments.vfse_v2_ga.run.make_live_llms") as live:
            with self.assertRaisesRegex(ValueError, "验收"):
                run_experiment(self.config, "live", authorized=True, project_root=Path(tmp))
            live.assert_not_called()

    def test_double_escaped_linebreak_allowed_without_rewriting_words(self):
        data = response(SUBSTANCE_DIMS)
        poem = dict(title="柠檬", text="手中一个柠檬\n照亮夜晚")
        data["dimensions"]["discovery_validity"]["evidence"] = ["手中一个柠檬\\n照亮夜晚"]
        self.assertEqual(validate_result(data, SUBSTANCE_DIMS, poem), [])
        data["dimensions"]["discovery_validity"]["evidence"] = ["手中一个橘子\\n照亮夜晚"]
        self.assertTrue(validate_result(data, SUBSTANCE_DIMS, poem))

    def test_critic_cannot_use_fabricated_evidence_or_conflicting_labels(self):
        from experiments.vfse_v2_ga.discovery_judge import validate_critic
        data = dict(risk_level="none", risk_type="generic_moral", evidence=["不存在"], rationale="x", valid_part="y")
        self.assertEqual(len(validate_critic(data, self.poem)), 2)

    def test_semantic_cap_is_explicit_and_uncapped_scores_preserved(self):
        class CriticalLLM(StubLLM):
            def call_json(self, **kwargs):
                if not kwargs["purpose"].endswith("critic"):
                    return super().call_json(**kwargs)
                data = dict(risk_level="severe", risk_type="generic_moral", evidence=["柠檬"], rationale="mock仅测试限分传递", valid_part="无")
                return data, {"mock": True}
        judge, _ = judge_poem(CriticalLLM(), self.config, {"references": []}, {"topic": "柠檬"}, self.poem)
        self.assertEqual(judge["dimensions"]["literary_quality"]["score"], 2.5)
        self.assertEqual(judge["raw"]["uncapped_scores"]["literary_quality"], 4)
        self.assertEqual(judge["raw"]["critic"]["risk_level"], "severe")

    def test_actual_mock_transport_supports_three_independent_calls(self):
        import tempfile
        from experiments.vfse_v2_ga.mock import make_mock_llm
        with tempfile.TemporaryDirectory() as tmp:
            llm = make_mock_llm(self.config, Path(tmp))
            judge, _ = judge_poem(llm, self.config, {"references": []}, {"topic": "柠檬"}, self.poem)
            self.assertEqual(llm.budget.calls, 3)
            self.assertEqual(judge["dimensions"]["literary_quality"]["score"], 3.5)

    def test_invalid_critic_backend_cannot_silently_fallback(self):
        from experiments.vfse_v2_ga.config import validate_config
        config = copy.deepcopy(self.config)
        config["evaluation"]["critic_backend"] = "unknown_service"
        with self.assertRaisesRegex(ValueError, "critic_backend"):
            validate_config(config)

    def test_holistic_layout_has_one_full_judgment_and_independent_critic(self):
        import tempfile
        from experiments.vfse_v2_ga.mock import make_mock_llm
        self.config["evaluation"]["judge_layout"] = "holistic"
        with tempfile.TemporaryDirectory() as tmp:
            llm = make_mock_llm(self.config, Path(tmp))
            judge, _ = judge_poem(llm, self.config, {"references": []}, {"topic": "柠檬"}, self.poem)
            self.assertEqual(llm.budget.calls, 2)
            self.assertIn("holistic", judge["raw"]["reading"])
            self.assertEqual(set(judge["dimensions"]), set(SUBSTANCE_DIMS + CRAFT_DIMS))


if __name__ == "__main__":
    unittest.main()
