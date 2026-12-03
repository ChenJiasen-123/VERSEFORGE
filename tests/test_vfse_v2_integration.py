"""Offline integration tests for vfse_v2 across core, main CLI, and studio."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main as cli_main
from experiments.vfse_v2_ga.metrics import FEATURE_SCHEMA
from poetry_agent import studio
from poetry_agent.core import (
    VFSE_V2_STYLE_PROMPT_PATH,
    load_vfse_v2_expansion_prompt,
    load_vfse_v2_style_prompt,
)


class _StudioFixtureClient:
    model = "fixture"
    mock = True

    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.requests = []

    def complete(self, system, user, **kwargs):
        self.requests.append((system, json.loads(user), kwargs))
        return {"content": json.dumps(next(self.outputs), ensure_ascii=False)}


def _modern_brief(**updates):
    value = {
        "genre": "modern",
        "topic": "柠檬灯",
        "max_lines": 12,
        "requirements": ["不超过12行"],
        "examples": [],
        "required_words": [],
        "forbidden_words": [],
        "directions": ["掌心一颗酸亮柠檬", "桌面未拧紧的玻璃瓶", "走廊尽头微弱夜灯"],
        "selected_direction": 0,
        "pattern": None,
        "unsupported_reason": "",
    }
    value.update(updates)
    return value


def _checked(evidence="柠檬是桌角微小的灯"):
    return {
        "checks": [
            {
                "id": "r1",
                "status": "satisfied",
                "source_quote": "不超过12行",
                "evidence": evidence,
                "reason": "正文未超过行数上限。",
            }
        ]
    }


class VfseV2IntegrationTests(unittest.TestCase):
    def test_load_vfse_v2_style_prompt(self):
        self.assertTrue(VFSE_V2_STYLE_PROMPT_PATH.exists())
        prompt = load_vfse_v2_style_prompt()
        self.assertGreaterEqual(len(prompt), 120)
        self.assertNotIn("海子", prompt)

    def test_main_cli_vfse_v2_mock_modern(self):
        prompt_text = load_vfse_v2_style_prompt()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            with (
                patch.object(cli_main, "ROOT", tmp_root),
                patch.object(
                    sys,
                    "argv",
                    ["main.py", "--topic", "桌上的柠檬", "--style-mode", "vfse_v2", "--mock"],
                ),
            ):
                rc = cli_main.main()
            self.assertEqual(rc, 0)
            run_files = list((tmp_root / "runs").glob("*.json"))
            self.assertEqual(len(run_files), 1)
            saved = json.loads(run_files[0].read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "constraints_passed")
            self.assertEqual(saved["generation_thinking"], "enabled")
            self.assertEqual(saved["mode"], "mock")
            self.assertGreater(len(prompt_text), 100)

    def test_main_cli_vfse_v2_mock_classical_skips_modern_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            with (
                patch.object(cli_main, "ROOT", tmp_root),
                patch.object(
                    sys,
                    "argv",
                    [
                        "main.py",
                        "--topic", "秋雨",
                        "--genre", "qijue",
                        "--qijue-pattern", "ping_rhyme",
                        "--style-mode", "vfse_v2",
                        "--mock",
                    ],
                ),
            ):
                rc = cli_main.main()
            self.assertIn(rc, (0, 2))
            run_files = list((tmp_root / "runs").glob("*.json"))
            self.assertEqual(len(run_files), 1)
            saved = json.loads(run_files[0].read_text(encoding="utf-8"))
            self.assertNotEqual(saved["prompt_version"], "rpe-ga-v6-optimal")
            self.assertEqual(saved["generation_thinking"], "service_default")

    def test_studio_vfse_v2_mode_injects_prompt_and_scores_diagnostics(self):
        vfse_prompt = load_vfse_v2_style_prompt()
        poem_payload = {
            "title": "柠檬灯",
            "lines": [
                "天黑以后，桌子是沉默的岸",
                "柠檬是一盏，不需要开关的灯",
                "剥开微酸的雾气，夜就亮了一寸",
            ],
        }
        client = _StudioFixtureClient([_modern_brief(), poem_payload, _checked()])
        result = studio.run_studio(
            "写桌上的柠檬，不超过12行。",
            client=client,
            style_mode="vfse_v2",
        )
        writer_system = client.requests[1][0]
        writer_payload = client.requests[1][1]
        writer_kwargs = client.requests[1][2]

        self.assertIn(vfse_prompt, writer_system)
        self.assertNotIn("12—20行，分3—4节", writer_payload["task"]["extra_requirements"])
        self.assertEqual(writer_kwargs.get("thinking"), "enabled")
        self.assertEqual(writer_kwargs.get("max_tokens"), 65536)

        se = result["style_engine"]
        self.assertEqual(se["mode"], "vfse_v2")
        self.assertEqual(se["prompt_id"], "vfse-v2-optimal")
        self.assertEqual(se["prompt_version"], "vfse-v2-v1")
        self.assertEqual(se["generation_thinking"], "enabled")

        diag = se["final_diagnostics"]
        self.assertEqual(diag["feature_schema"], FEATURE_SCHEMA)
        self.assertGreater(diag["score"], 0.0)
        for key in (
            "corpus_band_score",
            "tfidf_lexical_score",
            "pairwise_profile_score",
            "anti_slop_penalty",
            "anti_slop_flags",
            "line_count",
            "stanza_count",
            "copula_equation_rate",
            "everyday_object_per_100",
            "metapoetic_per_100",
        ):
            self.assertIn(key, diag)

    def test_studio_vfse_v2_missing_baseline_corpora_does_not_crash(self):
        studio._vfse_v2_reference_bundle.cache_clear()
        poem = {
            "title": "橡皮",
            "lines": ["橡皮是桌面微小的雪", "擦去错误，也留下碎屑"],
        }
        try:
            with patch(
                "experiments.vfse_v2_ga.audit_corpus.resolve_baseline_root",
                side_effect=FileNotFoundError("no baseline"),
            ):
                diag = studio._style_vfse_v2_diagnostics(poem)
            self.assertEqual(diag["feature_schema"], FEATURE_SCHEMA)
            self.assertGreater(diag["score"], 0.0)
            self.assertIsNone(diag["attribution"])
        finally:
            studio._vfse_v2_reference_bundle.cache_clear()

    def test_studio_vfse_v2_uses_vfse_v2_expansion_prompt_with_expand_v1(self):
        exp_prompt = load_vfse_v2_expansion_prompt()
        self.assertIn("双向立意路由", exp_prompt)
        anchor_payload = {
            "anchors": [
                {
                    "entry_anchor": "天台边缘的泡沫箱绿芽",
                    "world_scale": "水泥高空里的生命孤独与悄悄蔓延的春天",
                    "stance_and_relation": "温和欣喜的平行守望",
                    "arc_turn": "从独处的高台翻转为照亮邻近夜空的微光生机",
                    "avoid": "静态蔬菜说明与鸡汤口号",
                },
                {
                    "entry_anchor": "浇水壶落下的微光",
                    "world_scale": "城市砖缝中未熄灭的生长欲望",
                    "stance_and_relation": "轻巧童趣的呼应",
                    "arc_turn": "从细小芽尖推开整个季节的松弛",
                    "avoid": "沉重苦情",
                },
                {
                    "entry_anchor": "风吹动的菜叶",
                    "world_scale": "高空孤独与自我陪伴的和解",
                    "stance_and_relation": "平视轻声自白",
                    "arc_turn": "从独白翻出同频共振",
                    "avoid": "平铺描写",
                },
            ],
            "selected_anchor": 0,
        }
        client = _StudioFixtureClient([
            {
                "genre": "modern",
                "topic": "天台菜园",
                "max_lines": 12,
                "requirements": [],
                "examples": [],
                "required_words": [],
                "forbidden_words": [],
                "pattern": None,
                "unsupported_reason": "",
            },
            anchor_payload,
            {"title": "天台", "lines": ["楼顶水泥地上", "绿芽悄悄给春天递了个信"]},
            _checked("绿芽"),
        ])
        result = studio.run_studio(
            "天台菜园",
            client=client,
            style_mode="vfse_v2",
            expansion_mode="expand_v1",
        )
        expand_system = client.requests[1][0]
        self.assertIn(exp_prompt, expand_system)
        self.assertEqual(result["style_engine"]["mode"], "vfse_v2")

    def test_studio_vfse_v2_classical_fallback(self):
        client = _StudioFixtureClient([
            _modern_brief(genre="qijue", topic="秋夜", max_lines=4, pattern="ping_rhyme", requirements=[]),
            {"title": "秋夜", "lines": ["细雨初收山色新", "溪桥流水过前村", "东风吹绿田间草", "燕子归来又一春"]},
            _checked("细雨"),
        ])
        result = studio.run_studio(
            "写一首七绝",
            client=client,
            style_mode="vfse_v2",
        )
        self.assertEqual(result["style_engine"]["mode"], "classical_fallback")


if __name__ == "__main__":
    unittest.main()
