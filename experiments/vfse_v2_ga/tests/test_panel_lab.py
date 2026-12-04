"""Unit & integration tests for VFSE-V2 panel_lab exploration & human blind UI."""
from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from experiments.vfse_v2_ga.panel_lab.build_sample_pack import build_pack
from experiments.vfse_v2_ga.panel_lab.calibrate_with_human import calibrate
from experiments.vfse_v2_ga.panel_lab.serve_blind_ui import make_handler


class PanelLabTests(unittest.TestCase):
    def test_blind_pack_has_no_source_or_score_leaks(self) -> None:
        blind_pack, gt = build_pack()
        self.assertEqual(blind_pack["poem_count"], 24)
        self.assertEqual(blind_pack["pair_count"], 10)
        self.assertEqual(len(gt["poems"]), 24)
        self.assertEqual(len(gt["pairs"]), 10)

        serialized = json.dumps(blind_pack, ensure_ascii=False)
        for forbidden in (
            "Human_Corpus",
            "gen6_",
            "gen5_",
            "gen4_",
            "old_style_score",
            "source_group",
            "corpus.jsonl",
            "deepseek",
        ):
            self.assertNotIn(forbidden, serialized)

        # Ensure every pair references valid blind IDs from poems
        poem_ids = {p["blind_id"] for p in blind_pack["poems"]}
        for pair in blind_pack["pairs"]:
            self.assertIn(pair["left"]["blind_id"], poem_ids)
            self.assertIn(pair["right"]["blind_id"], poem_ids)
            self.assertNotEqual(pair["left"]["blind_id"], pair["right"]["blind_id"])

    def test_blind_ui_html_semantics_and_no_plaintext_leaks(self) -> None:
        html_path = Path(__file__).resolve().parents[1] / "panel_lab" / "blind_ui.html"
        self.assertTrue(html_path.exists(), f"Missing {html_path}")
        html = html_path.read_text(encoding="utf-8")
        for required in (
            '<html lang="zh-CN">',
            '<form id="blind-eval-form"',
            'role="tablist"',
            'role="tab"',
            'role="tabpanel"',
            'aria-live="polite"',
            "fieldset",
            "legend",
            "isComposing",
            "/api/submit",
        ):
            self.assertIn(required, html)
        self.assertNotIn("onclick=", html.lower())
        for leak in ("Human_Corpus", "gen6_C", "gen5_C", "gen4_C"):
            self.assertNotIn(leak, html)

    def test_stats_digest_and_pilot_comparison_schemas(self) -> None:
        panel_dir = Path(__file__).resolve().parents[1] / "panel_lab"
        stats = json.loads((panel_dir / "stats_digest.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["schema_version"], "vfse-v2-panel-stats-v1")
        self.assertIn("loo_corpus_vs_ai_9_core_features", stats["deterministic_audit"])
        self.assertIn("pca_halo_diagnostic", stats["judge_audit"])

        pilot = json.loads((panel_dir / "pilot_comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(pilot["schema_version"], "vfse-v2-pilot-comparison-v1")
        self.assertEqual(len(pilot["poems"]), 24)
        self.assertEqual(pilot["pairwise_summary"]["total_pairs"], 10)
        self.assertIn("Human_vs_All_AI", pilot["separations"])
        self.assertIn("Gen6C_vs_Gen6AB", pilot["separations"])

    def test_local_http_submit_and_calibration(self) -> None:
        panel_dir = Path(__file__).resolve().parents[1] / "panel_lab"
        html_src = panel_dir / "blind_ui.html"
        self.assertTrue(html_src.exists())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            shutil.copy2(html_src, tmp_dir / "blind_ui.html")
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_dir))
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                gt = json.loads((panel_dir / "ground_truth_key.json").read_text(encoding="utf-8"))
                sample_poems = {}
                for bid, info in list(gt["poems"].items())[:8]:
                    is_good = info["source_group"] in ("Human_Corpus", "gen6_C", "gen4_C")
                    sample_poems[bid] = {
                        "overall_score": 5 if is_good else 2,
                        "source_intuition": "human" if info["source_group"] == "Human_Corpus" else "ai",
                        "tags": ["更有灵气"] if is_good else ["像AI套路"],
                    }
                sample_pairs = {}
                for pid in list(gt["pairs"].keys())[:4]:
                    sample_pairs[pid] = {"winner": "left", "tags": ["更有灵气"]}
                payload = json.dumps({
                    "evaluator": "unit_test",
                    "pair_votes": sample_pairs,
                    "poem_ratings": sample_poems,
                }).encode("utf-8")

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/submit",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res["ok"])
                self.assertTrue((tmp_dir / "human_labels.json").exists())
                calib = res["calibration"]
                self.assertEqual(calib["rated_poem_count"], 8)
                self.assertEqual(calib["pair_vote_count"], 4)
                self.assertIn("human_vs_metrics_spearman", calib)

                # Also verify standalone calibrate(..., write_report=False)
                direct = calibrate(tmp_dir / "human_labels.json", write_report=False)
                self.assertEqual(direct["rated_poem_count"], 8)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
