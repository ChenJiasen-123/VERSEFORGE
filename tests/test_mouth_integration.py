"""Mouth track integration: build_program -> tracks/mouth.json -> load_program.

The fixture uses a synthetic WAV and a two-line face timeline, so the bundled
face-preset snapshot is enough. No local HAL SDK, robot or network is involved.
"""
import copy
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

from performance import mouth_program as mouth_module
from performance.mouth_program import (FINALS, MOUTH_CHANNELS, PRESERVED_CHANNELS,
                                       compile_mouth_program)
from performance.program import (build_program, file_hash, load_program, read_json,
                                 validate_tracks, write_json)


ROOT = Path(__file__).resolve().parents[1]
LINES = ["春眠不觉晓", "处处闻啼鸟"]
DURATION = 6.0
RATE = 16000
ONSETS = [0.5, 3.0]
ENDS = [2.2, 4.7]
NEUTRAL = [.5] * 32
# Channels the mouth layer must never write: eyes/brows, the smile axes, neck/head.
PROTECTED = tuple(range(0, 12)) + tuple(PRESERVED_CHANNELS) + (26, 27, 28, 29, 30, 31)


def write_audio(path):
    """6 s mono 16-bit PCM: a 220 Hz tone exactly under the two speech windows."""
    pcm = bytearray()
    for index in range(int(RATE * DURATION)):
        t = index / RATE
        voiced = (ONSETS[0] <= t < ENDS[0]) or (ONSETS[1] <= t < ENDS[1])
        value = int(.35 * 32767 * math.sin(2 * math.pi * 220 * t)) if voiced else 0
        pcm += struct.pack("<h", value)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(bytes(pcm))


def write_timeline(path, lines, *, onsets=ONSETS, ends=ENDS, measurement=True):
    timeline = {"audio": "robot_16k.wav", "duration": DURATION, "onsets": list(onsets),
                "ends": list(ends), "lines": list(lines), "line_end": ends[-1],
                "cues": [{"t": 0, "duration": .8, "positions": list(NEUTRAL)}]}
    if measurement:
        timeline["measurement"] = {"method": "synthetic test tone", "lines": [
            {"line": line, "start_s": start, "end_s": end}
            for line, start, end in zip(lines, onsets, ends)]}
    write_json(path, timeline)


def write_project(directory, lines, *, poem_lines=None, extra=None, measurement=True,
                  onsets=ONSETS, ends=ENDS):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    write_audio(directory / "robot_16k.wav")
    write_json(directory / "poem.json", {"title": "口型测试", "lines": poem_lines or lines})
    write_timeline(directory / "face_timeline.json", lines, onsets=onsets, ends=ends,
                   measurement=measurement)
    project = {"schema": "vf-program-project-1", "title": "口型测试", "poem": "poem.json",
               "audio": "robot_16k.wav", "face_timeline": "face_timeline.json"}
    project.update(extra or {})
    write_json(directory / "project.json", project)
    return directory


class MouthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.workspace = Path(cls.temp.name)
        cls.original = cls.workspace / "original"
        source = write_project(cls.workspace / "source", LINES)
        cls.overlay_before = []
        real_overlay = mouth_module.overlay_mouth_frames

        def capture(frames, mouth):
            cls.overlay_before = copy.deepcopy(frames)
            cls.overlay_program = copy.deepcopy(mouth)
            return real_overlay(frames, mouth)

        with patch("performance.mouth_program.overlay_mouth_frames", side_effect=capture):
            cls.compiled = build_program(source / "project.json", cls.original)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        import shutil
        self.package = self.workspace / self._testMethodName
        shutil.copytree(self.original, self.package)

    def edit_asset(self, relative, mutate, *, rehash=True):
        path = self.package / relative
        data = read_json(path)
        mutate(data)
        write_json(path, data)
        if rehash:
            manifest_path = self.package / "program_manifest.json"
            manifest = read_json(manifest_path)
            manifest["assets"][relative] = file_hash(path)
            write_json(manifest_path, manifest)

    def build_variant(self, name, lines, *, extra=None, measurement=True,
                      onsets=ONSETS, ends=ENDS):
        source = write_project(self.workspace / ("src-" + name), lines,
                               extra=extra, measurement=measurement,
                               onsets=onsets, ends=ends)
        return build_program(source / "project.json", self.workspace / ("out-" + name))

    def test_loaded_package_carries_authored_and_compiled_mouth_tracks(self):
        program = load_program(self.package)
        mouth = program["mouth"]
        self.assertEqual(mouth["schema_version"], "vf-mouth-program-1")
        self.assertEqual(mouth["source"], "oralmotion")
        self.assertEqual(mouth["fps"], program["fps"])
        self.assertAlmostEqual(mouth["duration_s"], DURATION)
        self.assertEqual(mouth["channels"], [12, 15, 17, 18, 21, 23, 24, 25])
        events = mouth["events"]
        self.assertEqual(len(events), sum(1 for line in LINES for char in line if char.isalnum()))
        self.assertEqual("".join(event["char"] for event in events),
                         "".join(line for line in LINES))
        for earlier, later in zip(events, events[1:]):
            self.assertLessEqual(earlier["t"] + earlier["duration_s"], later["t"] + 1e-6)
        for event in events:
            self.assertIn(event["final"], FINALS)
            for key in ("open", "round", "spread"):
                self.assertGreaterEqual(event[key], 0.0)
                self.assertLessEqual(event[key], 1.0)
        # Per-line measurement ends, not the even split, close each line.
        self.assertAlmostEqual(events[4]["t"] + events[4]["duration_s"], ENDS[0], places=5)
        self.assertAlmostEqual(events[-1]["t"] + events[-1]["duration_s"], ENDS[1], places=5)

        manifest = read_json(self.package / "program_manifest.json")
        self.assertEqual(manifest["tracks"]["mouth"], "tracks/mouth.json")
        self.assertIn("tracks/mouth.json", manifest["assets"])
        self.assertNotIn("mouth", manifest)  # events live in the hashed track only
        self.assertEqual(manifest["provenance"]["mouth_model"], "performance/mouth_program.py")
        self.assertEqual(manifest["provenance"]["mouth_sha256"],
                         file_hash(ROOT / "performance/mouth_program.py"))
        timeline = read_json(self.package / "timeline.json")
        self.assertEqual(timeline["mouth"]["schema"], "vf-mouth-authoring-1")
        self.assertEqual(timeline["mouth"]["clips"][0]["char"], "春")
        self.assertEqual(compile_mouth_program(timeline["mouth"], DURATION, program["fps"]), mouth)

    def test_overlay_moves_only_mouth_channels_and_leaves_silence_neutral(self):
        loaded = load_program(self.package)
        frames = loaded["face"]["frames"]
        self.assertEqual(len(frames), len(self.overlay_before))
        self.assertEqual(self.overlay_program, loaded["mouth"])
        changed = 0
        for before, after in zip(self.overlay_before, frames):
            self.assertEqual(before["t"], after["t"])
            for channel in PROTECTED:
                self.assertEqual(before["positions"][channel], after["positions"][channel],
                                 f"channel {channel} changed at t={before['t']}")
            if before["positions"] != after["positions"]:
                changed += 1
            for channel in after["positions"]:
                self.assertGreaterEqual(channel, 0.0)
                self.assertLessEqual(channel, 1.0)
        self.assertGreater(changed, 10)
        self.assertTrue(any(before["positions"][24] != after["positions"][24]
                            for before, after in zip(self.overlay_before, frames)))
        for moment in (0.2, 2.6, 5.5):  # silence: no clip owns these frames
            row = min(frames, key=lambda item: abs(item["t"] - moment))
            self.assertEqual(row["positions"][24], NEUTRAL[24])
            self.assertEqual(row["positions"][25], NEUTRAL[25])
            self.assertEqual(row["positions"][12], NEUTRAL[12])

    def test_rehashed_mouth_track_that_disagrees_is_rejected(self):
        def mutate(mouth):
            # Still ordered and in bounds, so only the recompile check can catch it.
            mouth["events"][0]["open"] = .99
        self.edit_asset("tracks/mouth.json", mutate)
        with self.assertRaisesRegex(ValueError, "differs from authored timeline"):
            load_program(self.package)

    def test_tampered_mouth_track_without_rehash_is_rejected(self):
        def mutate(mouth):
            mouth["events"][0]["char"] = "秋"
        self.edit_asset("tracks/mouth.json", mutate, rehash=False)
        with self.assertRaisesRegex(ValueError, "checksum"):
            load_program(self.package)

    def test_manifest_and_authored_timeline_must_agree(self):
        self.edit_asset("timeline.json", lambda timeline: timeline.pop("mouth"))
        with self.assertRaisesRegex(ValueError, "disagree"):
            load_program(self.package)

    def test_old_package_without_mouth_still_loads(self):
        timeline = read_json(self.package / "timeline.json")
        timeline.pop("mouth")
        write_json(self.package / "timeline.json", timeline)
        manifest = read_json(self.package / "program_manifest.json")
        self.assertIn("mouth", manifest["tracks"])
        del manifest["tracks"]["mouth"]
        del manifest["assets"]["tracks/mouth.json"]
        del manifest["provenance"]["mouth_model"]
        del manifest["provenance"]["mouth_sha256"]
        manifest["assets"]["timeline.json"] = file_hash(self.package / "timeline.json")
        write_json(self.package / "program_manifest.json", manifest)
        (self.package / "tracks/mouth.json").unlink()
        program = load_program(self.package)
        self.assertNotIn("mouth", program)
        self.assertNotIn("mouth", program["tracks"])

    def test_validate_tracks_rejects_bad_mouth_events(self):
        program = load_program(self.package)
        beyond = copy.deepcopy(program)
        beyond["mouth"]["events"][-1]["duration_s"] = DURATION
        with self.assertRaisesRegex(ValueError, "exceeds"):
            validate_tracks(beyond)
        overlap = copy.deepcopy(program)
        overlap["mouth"]["events"][1]["t"] = overlap["mouth"]["events"][0]["t"]
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_tracks(overlap)
        expression = copy.deepcopy(program)
        expression["mouth"]["channels"] = [20]
        with self.assertRaisesRegex(ValueError, "expression channels"):
            validate_tracks(expression)
        wrong_fps = copy.deepcopy(program)
        wrong_fps["mouth"]["fps"] = 24
        with self.assertRaisesRegex(ValueError, "fps"):
            validate_tracks(wrong_fps)

    def test_polyphones_calibration_and_intensity_reach_the_program(self):
        program = self.build_variant(
            "polyphone", ["行长"], extra={"mouth_polyphones": {"行": "hang2"},
                                          "mouth_calibrated": True,
                                          "mouth_intensity": .6},
            measurement=False, onsets=[.5], ends=[4.7])
        mouth = program["mouth"]
        self.assertEqual(mouth["events"][0]["pinyin"], "hang2")
        self.assertEqual(mouth["events"][0]["final"], "ang")
        self.assertEqual(mouth["intensity"], .6)
        self.assertIn(13, mouth["channels"])
        self.assertIn(19, mouth["channels"])
        self.assertFalse(set(mouth["channels"]) & set(PRESERVED_CHANNELS))
        self.assertTrue(set(mouth["channels"]) <= set(MOUTH_CHANNELS))
        loaded = load_program(self.workspace / "out-polyphone")
        self.assertEqual(loaded["mouth"], mouth)

    def test_invalid_polyphones_are_rejected(self):
        source = write_project(self.workspace / "src-bad-polyphones", LINES,
                               extra={"mouth_polyphones": ["行"]})
        with self.assertRaisesRegex(ValueError, "mouth_polyphones"):
            build_program(source / "project.json", self.workspace / "out-bad-polyphones")

    def test_poem_without_han_characters_compiles_empty_events(self):
        program = self.build_variant("no-han", ["——"], measurement=False,
                                     onsets=[.5], ends=[4.7])
        self.assertEqual(program["mouth"]["events"], [])
        self.assertEqual(program["mouth"]["channels"], [12, 15, 17, 18, 21, 23, 24, 25])
        self.assertTrue(program["face"]["frames"])
        loaded = load_program(self.workspace / "out-no-han")
        self.assertEqual(loaded["mouth"]["events"], [])
        self.assertEqual(len(loaded["face"]["frames"]), len(program["face"]["frames"]))


if __name__ == "__main__":
    unittest.main()
