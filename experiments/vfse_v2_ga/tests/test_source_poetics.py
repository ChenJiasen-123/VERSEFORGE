import unittest
from pathlib import Path

from experiments.vfse_v2_ga.config import load_config, validate_config
from experiments.vfse_v2_ga.generator import GENERATOR_SYSTEM, generate_poem
from experiments.vfse_v2_ga.initializer import INIT_SYSTEM
from experiments.vfse_v2_ga.analyzer import ANALYZER_SYSTEM
from experiments.vfse_v2_ga.mutator import (
    MUTATOR_SYSTEM, CROSSOVER_SYSTEM, CLAUSE_DROPOUT_SYSTEM, DISRUPTIVE_REFRAME_SYSTEM,
)
from experiments.vfse_v2_ga.source_poetics import COMMON, system_for


class SourcePoeticsTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(Path(__file__).resolve().parents[1] / "config_gen7.yaml")
        self.config["generation"]["expansion_mode"] = "none"

    def test_legacy_prompt_bytes_unchanged_and_source_roles_keep_output_contracts(self):
        for role, original in (("generate", GENERATOR_SYSTEM), ("initialize", INIT_SYSTEM),
                               ("analyze", ANALYZER_SYSTEM), ("mutate", MUTATOR_SYSTEM),
                               ("mutate", CLAUSE_DROPOUT_SYSTEM), ("mutate", DISRUPTIVE_REFRAME_SYSTEM),
                               ("crossover", CROSSOVER_SYSTEM)):
            with self.subTest(role=role):
                self.assertEqual(system_for(self.config, role, original), original)
                source = system_for({"generation":{"poetics_profile":"source_led"}}, role, original)
                self.assertTrue(source.startswith(COMMON))
                self.assertIn(original.split("JSON 结构：", 1)[1], source)

    def test_generation_dispatch_uses_selected_profile_without_reference_leak(self):
        class Spy:
            mock = True
            def call_json(self, **kwargs):
                self.request = kwargs
                data = {"title":"等候", "lines":["风停在窗外", "纸页翻过去"]}
                assert not kwargs["validator"](data)
                return data, {"model":"mock", "mock":True}
        self.config["generation"]["poetics_profile"] = "source_led"
        llm = Spy()
        result = generate_poem(llm, self.config, "保持准确的关系与清楚的语气", {
            "id":"profile-test", "topic":"等候", "genre":"modern", "max_lines":12, "requirements":"2—12行"},
            cache_variant="source-profile-test")
        self.assertTrue(result["ok"])
        self.assertTrue(llm.request["system"].startswith(COMMON))
        self.assertNotIn('"reference_poems"', llm.request["user"])

    def test_fixed_scale_expansion_cannot_silently_reenter_source_profile(self):
        self.config["generation"].update(poetics_profile="source_led", expansion_mode="vfse_v2_expand")
        with self.assertRaises(ValueError):
            validate_config(self.config)
