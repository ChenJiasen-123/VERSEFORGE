import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.vfse_v2_ga.judge_v3_calibration import judge_signature


class JudgeSignatureTests(unittest.TestCase):
    def test_reference_selection_and_contents_invalidate_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus = root / "corpus.jsonl"
            corpus.write_text("first corpus", encoding="utf-8")
            config = {"evaluation": {"judge_mode": "calibrated_v2", "acceptance_path": "a"},
                      "corpus": {"path": "corpus.jsonl", "reference_count": 24},
                      "population": {"generations": 1}}
            with patch("experiments.vfse_v2_ga.judge_v3_calibration.ROOT", root):
                first = judge_signature(config)
                config["population"]["generations"] = 2
                self.assertEqual(first, judge_signature(config))
                changed = copy.deepcopy(config)
                changed["corpus"]["reference_count"] = 15
                self.assertNotEqual(first, judge_signature(changed))
                corpus.write_text("different corpus", encoding="utf-8")
                self.assertNotEqual(first, judge_signature(config))
