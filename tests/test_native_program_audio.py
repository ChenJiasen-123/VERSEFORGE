"""Native voice export uses real approved takes; it never contacts a model or robot."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("native_program_audio", ROOT / "recitation/scripts/produce_program_audio.py")
audio = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audio)


class NativeProgramAudioTests(unittest.TestCase):
    def test_approved_replay_preserves_master_and_exports_measured_robot_clock(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "audio"
            result = audio.produce(None, out, plan_path=ROOT / "recitation/configs/jianggan.json", replay=True)
            self.assertEqual(result["voice"], "xiamu-poetry")
            self.assertEqual(hashlib.sha256((out / "native/performance.wav").read_bytes()).digest(),
                             hashlib.sha256((ROOT / "recitation/audio/jianggan-approved.wav").read_bytes()).digest())
            timeline = json.loads((out / "face_timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(len(timeline["onsets"]), 4)
            self.assertEqual(timeline["onsets"], sorted(timeline["onsets"]))
            self.assertTrue(all(start < end < result["duration_s"]
                                for start, end in zip(timeline["onsets"], timeline["ends"])))
            self.assertEqual(timeline["cues"], [])
            self.assertAlmostEqual(result["duration_s"], 30.991125, places=5)
            self.assertEqual(result["audio_sha256"], hashlib.sha256((out / "robot_16k.wav").read_bytes()).hexdigest())

    def test_new_poem_invokes_native_synthesis_fresh_with_fixed_voice(self):
        with tempfile.TemporaryDirectory() as folder:
            poem = Path(folder) / "poem.json"
            poem.write_text(json.dumps({"title": "新诗", "lines": ["出门犹怯露"]}), encoding="utf-8")
            with patch.object(audio, "learned_plan", side_effect=lambda path, out, voice_id=None: audio.native_plan(audio.source_poem(path), voice_id)) as planner, patch.object(audio.subprocess, "run", side_effect=RuntimeError("stop before model load")) as run:
                with self.assertRaisesRegex(RuntimeError, "stop before model load"):
                    audio.produce(poem, Path(folder) / "out")
            planner.assert_called_once()
            command = run.call_args.args[0]
            self.assertEqual(Path(command[1]).name, "synthesize.py")
            self.assertIn("--fresh", command)
            plan = audio.read_json(Path(folder) / "out/native-plan.json")
            self.assertEqual(plan["voice"], "xiamu-poetry")
            self.assertEqual(plan["lines"][0]["text"], "出门犹怯露")
            self.assertNotIn("approved_audio", plan["lines"][0])

    def test_mismatched_poem_and_replay_without_approved_takes_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            poem = Path(folder) / "poem.json"
            poem.write_text(json.dumps({"title": "新诗", "lines": ["出门犹怯露"]}), encoding="utf-8")
            with patch.object(audio.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "different poem"):
                    audio.produce(poem, Path(folder) / "out", plan_path=ROOT / "recitation/configs/jianggan.json")
                with self.assertRaisesRegex(ValueError, "approved take"):
                    audio.produce(poem, Path(folder) / "out", replay=True)
            run.assert_not_called()

    def test_pipeline_selects_native_producer(self):
        from performance.live_pipeline import _ensure_audio
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            def exported(command, **kwargs):
                (out / "robot_16k.wav").touch()
                (out / "face_timeline.json").write_text("{}")
            with patch("performance.live_pipeline.subprocess.run", side_effect=exported) as run, patch("performance.cangwu_audio.enabled", return_value=False):
                _ensure_audio(out / "poem.json", out)
            self.assertEqual(Path(run.call_args.args[0][1]).name, "produce_program_audio.py")

    def test_pipeline_rejects_known_legacy_voice_cache(self):
        from performance.live_pipeline import _ensure_audio
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            (out / "robot_16k.wav").touch()
            (out / "face_timeline.json").write_text("{}")
            (out / "audio_report.json").write_text(json.dumps({"voice": "Microsoft Huihui Desktop"}))
            with patch("performance.live_pipeline.subprocess.run") as run, patch("performance.cangwu_audio.enabled", return_value=False):
                with self.assertRaisesRegex(ValueError, "legacy voice"):
                    _ensure_audio(out / "poem.json", out)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
