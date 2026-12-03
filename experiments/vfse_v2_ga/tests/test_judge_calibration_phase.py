import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from experiments.vfse_v2_ga import judge_calibration_phase as phase


class CalibrationPhaseTests(unittest.TestCase):
    def test_waiting_window_makes_no_model_or_balance_request(self):
        with tempfile.TemporaryDirectory() as directory:
            lab = Path(directory)
            with patch.object(phase.calibration, "LAB", lab), \
                 patch.object(phase.calibration, "load_config", return_value={"evaluation":{"judge_backend":"deepseek"}}), \
                 patch.object(phase.calibration, "rubric_hash", return_value="rubric"), \
                 patch.object(phase.calibration, "judge_signature", return_value="signature"), \
                 patch.object(phase.calibration, "score") as score, \
                 patch.object(phase.urllib.request, "build_opener") as opener, \
                 patch("sys.argv", ["phase", "human24", "--not-before", "2099-01-01T00:00:00+00:00"]), \
                 contextlib.redirect_stdout(io.StringIO()):
                phase.main()
            score.assert_not_called()
            opener.assert_not_called()
            self.assertEqual(json.loads((lab/"workflow_state.json").read_text())["stage"], "waiting_for_lower_price_window")

    def test_balance_reserve_prevents_forwarding_inference(self):
        with tempfile.TemporaryDirectory() as directory:
            lab = Path(directory)
            (lab/"live").mkdir()
            (lab/"live/ledger.jsonl").write_text("", encoding="utf-8")
            fake = SimpleNamespace(client=SimpleNamespace(base="https://api.deepseek.com", key="test-not-secret"),
                                   budget=SimpleNamespace(total_tokens=0, _inflight_tokens=100))
            response = contextlib.nullcontext(io.StringIO('{"is_available":true,"balance_infos":[{"currency":"CNY","total_balance":"2.99"}]}'))
            with patch.object(phase.calibration, "LAB", lab), \
                 patch.object(phase.calibration, "load_config", return_value={"evaluation":{"judge_backend":"deepseek"}}), \
                 patch.object(phase.calibration, "rubric_hash", return_value="rubric"), \
                 patch.object(phase.calibration, "judge_signature", return_value="signature"), \
                 patch.object(phase.LLM, "_complete_live") as inference, \
                 patch.object(phase.calibration, "score", side_effect=lambda **kw: phase.LLM._complete_live(fake, max_tokens=100)), \
                 patch.object(phase.urllib.request, "build_opener") as opener, \
                 patch("sys.argv", ["phase", "human24"]):
                opener.return_value.open.return_value = response
                with self.assertRaisesRegex(RuntimeError, "Balance reserve"):
                    phase.main()
                inference.assert_not_called()
