import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from performance import cangwu_audio
from performance.live_pipeline import _ensure_audio


class CangwuAudioTests(unittest.TestCase):
    def test_workbench_auto_uses_cangwu_without_local_fallback(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            poem = root / "poem.json"
            poem.write_text('{"title":"Test","lines":["line"]}', encoding="utf-8")
            with (patch.object(cangwu_audio, "enabled", return_value=True),
                  patch.object(cangwu_audio, "produce", side_effect=RuntimeError("SSH unavailable")) as remote,
                  patch("performance.live_pipeline.subprocess.run") as local):
                with self.assertRaisesRegex(RuntimeError, "SSH unavailable"):
                    _ensure_audio(poem, root / "audio", voice_engine="auto")
                remote.assert_called_once_with(poem, root / "audio")
                local.assert_not_called()

    def test_checks_pcm_hash_and_line_bounds(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            wav = root / "robot_16k.wav"
            with wave.open(str(wav), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                stream.writeframes(bytes(32000))
            (root / "audio_report.json").write_text(json.dumps({
                "voice": "xiamu-poetry", "engine": "IndexTTS-2.5",
                "audio_sha256": hashlib.sha256(wav.read_bytes()).hexdigest()}))
            timeline = {"audio": wav.name, "duration": 1.0, "lines": ["line"], "onsets": [0.1], "ends": [0.8]}
            meta = root / "face_timeline.json"
            meta.write_text(json.dumps(timeline))
            cangwu_audio._verify(root)
            timeline["ends"] = [1.2]
            meta.write_text(json.dumps(timeline))
            with self.assertRaises(ValueError):
                cangwu_audio._verify(root)
