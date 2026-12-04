"""Per-character timeline positions travel with the authored program package."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import wave

from performance.program import (build_program, character_timeline, file_hash, load_program,
                                 read_json, write_json, write_preview)


ROOT = Path(__file__).resolve().parents[1]
SDK = Path(r"C:\Users\Linza\Documents\sdk(2)(1)\sdk")


def distribute(lines, onsets, ends):
    rows = []
    for line, start, end in zip(lines, onsets, ends):
        text = [ch for ch in line if ch.isalnum()]
        step = (end - start) / len(text)
        rows += [{"char": ch, "start_s": round(start + i * step, 6),
                  "end_s": round(start + (i + 1) * step, 6)} for i, ch in enumerate(text)]
    return rows


class CharacterTimelineUnitTests(unittest.TestCase):
    def test_sidecar_is_validated_and_indexed(self):
        rows = distribute(["春眠"], [1.0], [2.0])
        text = character_timeline({"chars": rows, "confidence": "asr_estimate"}, ["春眠"], 3.0)
        self.assertEqual([row["char"] for row in text["chars"]], ["春", "眠"])
        self.assertEqual([row["char_index"] for row in text["chars"]], [0, 1])
        self.assertEqual(text["chars"][0]["line_index"], 0)
        self.assertEqual(text["confidence"], "asr_estimate")

    def test_mismatched_or_unordered_characters_are_rejected(self):
        rows = distribute(["春眠"], [1.0], [2.0])
        with self.assertRaisesRegex(ValueError, "does not match"):
            character_timeline({"chars": rows}, ["春晓"], 3.0)
        rows[1]["start_s"] = 0.5
        with self.assertRaisesRegex(ValueError, "increase"):
            character_timeline({"chars": rows}, ["春眠"], 3.0)

    def test_character_timeline_from_other_audio_take_is_rejected(self):
        rows = distribute(["春眠"], [1.0], [2.0])
        with self.assertRaisesRegex(ValueError, "different audio"):
            character_timeline({"chars": rows, "audio_sha256": "0" * 64}, ["春眠"], 3.0,
                               audio_sha256="1" * 64)


@unittest.skipUnless((SDK / "hal_gateway_dispatch/face_simulator/model.py").exists(),
                     "Local HAL SDK required for real existing-media integration")
class CharacterTimelinePackageTests(unittest.TestCase):
    def make_project(self, work):
        for name in ("poem.json", "robot_16k.wav", "face_timeline.json"):
            shutil.copyfile(ROOT / "examples/jianggan" / name, work / name)
        timeline = read_json(work / "face_timeline.json")
        poem = read_json(work / "poem.json")
        rows = distribute(poem["lines"], timeline["onsets"], timeline["ends"])
        write_json(work / "text_timeline.json", {
            "audio_sha256": file_hash(work / "robot_16k.wav"), "duration": timeline["duration"],
            "confidence": "asr_estimate", "chars": rows})
        project = read_json(ROOT / "examples/program-jianggan.json")
        project.update(poem="poem.json", audio="robot_16k.wav", face_timeline="face_timeline.json",
                       body_program=str(ROOT / "examples/body-program-jianggan.json"),
                       body_profile=str(ROOT / "examples/body-profile-sdk.json"))
        write_json(work / "project.json", project)
        return project

    def test_sibling_text_timeline_reaches_package_program_and_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.make_project(work)
            package = work / "package"
            program = build_program(work / "project.json", package)
            poem = read_json(work / "poem.json")
            expected = [ch for line in poem["lines"] for ch in line if ch.isalnum()]
            authored = read_json(package / "timeline.json")
            self.assertEqual([row["char"] for row in authored["text"]["chars"]], expected)
            self.assertEqual(authored["text"]["confidence"], "asr_estimate")
            self.assertEqual([row["char"] for row in program["text"]["chars"]], expected)
            self.assertAlmostEqual(program["text"]["chars"][0]["start_s"],
                                   read_json(work / "face_timeline.json")["onsets"][0], places=6)
            write_preview(program, work / "preview.html")
            page = (work / "preview.html").read_text(encoding="utf-8")
            self.assertIn('id="caption"', page)
            self.assertIn('"text": {"confidence": "asr_estimate"', page)

    def test_character_timeline_for_other_audio_never_enters_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.make_project(work)
            sidecar = read_json(work / "text_timeline.json")
            sidecar["audio_sha256"] = "0" * 64
            write_json(work / "text_timeline.json", sidecar)
            with self.assertRaisesRegex(ValueError, "different audio"):
                build_program(work / "project.json", work / "package")
            self.assertFalse((work / "package").exists())

    def test_tampered_character_positions_are_rejected_on_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.make_project(work)
            package = work / "package"
            build_program(work / "project.json", package)
            authored = read_json(package / "timeline.json")
            authored["text"]["chars"][1]["start_s"] = 0.0
            write_json(package / "timeline.json", authored)
            manifest = read_json(package / "program_manifest.json")
            manifest["assets"]["timeline.json"] = file_hash(package / "timeline.json")
            write_json(package / "program_manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "increase"):
                load_program(package)

    def test_planner_context_offers_character_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.make_project(work)
            from performance.program import planning_context
            context = planning_context(work / "project.json")
            rows = context["text_timeline"]["chars"]
            self.assertTrue(rows)
            self.assertEqual(rows[0]["char_index"], 0)
            self.assertLessEqual(rows[-1]["end_s"], context["duration_s"])


if __name__ == "__main__":
    unittest.main()
