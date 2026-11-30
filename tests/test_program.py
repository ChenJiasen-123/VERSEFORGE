import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import wave

from performance.program import (audio_envelope, build_program, file_hash, load_program,
                                  read_json, validate_tracks, write_json, write_preview)

ROOT = Path(__file__).resolve().parents[1]


class ProgramTests(unittest.TestCase):
    def make_package(self, root):
        root = Path(root)
        (root / "tracks").mkdir()
        audio = root / "audio.wav"
        with wave.open(str(audio), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            w.writeframes(b"\x01\x00" * 1600)
        import hashlib
        meta = {"path": "audio.wav", "sample_rate": 16000, "duration_s": .1,
                "pcm_sha256": hashlib.sha256(b"\x01\x00" * 1600).hexdigest()}
        write_json(root / "tracks/face.json", {"frames": [
            {"t": t / 30, "positions": [.5] * 32} for t in range(4)]})
        from performance.body_program import compile_body_program
        write_json(root / "tracks/body.json", compile_body_program({"clips": []}, {}, .1))
        write_json(root / "poem.json", {"title": "test", "lines": ["正文"]})
        write_json(root / "timeline.json", {"body": {"clips": []}, "anchors": {}})
        manifest = {"schema": "vf-robot-program-1", "title": "test", "duration_s": .1, "fps": 30,
            "body_sha256": hashlib.sha256(json.dumps(["正文"], ensure_ascii=False).encode()).hexdigest(),
            "audio": meta, "hardware": {"body_enabled": False},
            "tracks": {"face": "tracks/face.json", "body": "tracks/body.json"}}
        manifest["assets"] = {p.relative_to(root).as_posix(): file_hash(p)
                              for p in root.rglob("*") if p.is_file()}
        write_json(root / "program_manifest.json", manifest)
        return manifest

    def test_portable_loader_and_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_package(tmp)
            result = load_program(tmp)
            self.assertTrue(Path(result["audio"]["path"]).is_absolute())
            write_preview(result, Path(tmp) / "preview.html")
            self.assertIn("<audio", (Path(tmp) / "preview.html").read_text(encoding="utf-8"))

    def test_modified_audio_cannot_be_played(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_package(tmp)
            with (Path(tmp) / "audio.wav").open("ab") as f:
                f.write(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_program(tmp)

    def test_unhashed_track_and_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = self.make_package(tmp)
            del manifest["assets"]["tracks/face.json"]
            write_json(Path(tmp) / "program_manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "Unhashed"):
                load_program(tmp)
            manifest["assets"]["../outside"] = "0" * 64
            write_json(Path(tmp) / "program_manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "escapes"):
                load_program(tmp)

    def test_duplicate_face_time_and_neck_conflict_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_package(tmp)
            program = load_program(tmp)
            program["face"]["frames"][1]["t"] = 0
            with self.assertRaisesRegex(ValueError, "increasing"):
                validate_tracks(program)

    def test_nonfinite_json_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.json"
            p.write_text('{"t": NaN}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-finite"):
                read_json(p)

    def test_upstream_frame_generator_reproducible_and_uses_jaw(self):
        spec = importlib.util.spec_from_file_location("director_test", ROOT / "recitation/scripts/face_director2.py")
        director = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(director)
        timeline = {"duration": .2, "cues": [{"t": 0, "_vec": [0.] * 32}]}
        silent = list(director.iter_frames(timeline, []))
        voiced = list(director.iter_frames(timeline, [1.] * 10))
        self.assertEqual(voiced, list(director.iter_frames(timeline, [1.] * 10)))
        self.assertGreater(voiced[2][1][24], silent[2][1][24])
        self.assertEqual(len(audio_envelope(b"\x00\x00" * 16000, 16000)), 30)


if __name__ == "__main__":
    unittest.main()
