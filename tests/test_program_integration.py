"""Real upstream audio/director integration, plus sealed-program validation.

The SDK directory is local tooling, not bundled with this repository. These tests
skip the real build when it is absent; no network or robot writes are performed.
"""
from pathlib import Path
import shutil
import tempfile
import unittest

from performance.program import build_program, file_hash, load_program, read_json, write_json


ROOT = Path(__file__).resolve().parents[1]
SDK = Path(r"C:\Users\Linza\Documents\sdk(2)(1)\sdk")


@unittest.skipUnless((SDK / "hal_gateway_dispatch/face_simulator/model.py").exists(),
                     "Local HAL SDK is required for upstream preset integration")
class ProgramIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory()
        cls.workspace_path = Path(cls.workspace.name)
        cls.original_package = cls.workspace_path / "original"
        source_paths = [
            ROOT / "examples/jianggan/poem.json",
            ROOT / "examples/jianggan/robot_16k.wav",
            ROOT / "examples/jianggan/face_timeline.json",
            ROOT / "recitation/scripts/face_director2.py",
            ROOT / "examples/body-program-jianggan.json",
            ROOT / "examples/body-profile-sdk.json",
        ]
        before = {str(path): file_hash(path) for path in source_paths}
        cls.compiled = build_program(ROOT / "examples/program-jianggan.json", cls.original_package)
        cls.sources_unchanged = before == {str(path): file_hash(path) for path in source_paths}

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def setUp(self):
        self.package = self.workspace_path / self._testMethodName
        shutil.copytree(self.original_package, self.package)

    def edit_asset(self, relative, mutate):
        path = self.package / relative
        data = read_json(path)
        mutate(data)
        write_json(path, data)
        manifest_path = self.package / "program_manifest.json"
        manifest = read_json(manifest_path)
        manifest["assets"][relative] = file_hash(path)
        write_json(manifest_path, manifest)

    def test_real_audio_upstream_director_and_anchored_body_compile(self):
        program = load_program(self.package)
        self.assertAlmostEqual(program["duration_s"], 30.991125, places=5)
        self.assertGreater(len(program["face"]["frames"]), 900)
        self.assertEqual(len(program["body"]["events"]), 5)
        timeline = read_json(self.package / "timeline.json")
        self.assertEqual(timeline["anchors"]["line.1.start"], 1.14)
        self.assertNotIn("line.0.start", timeline["anchors"])
        self.assertAlmostEqual(program["body"]["events"][0]["t"], .64)
        self.assertFalse(program["hardware"]["reviewed_for_hardware"])
        self.assertFalse(program["body"]["profile"]["reviewed_for_hardware"])
        self.assertTrue(self.sources_unchanged)
        self.assertTrue(all(row["positions"][26:29] == [0.5, 0.5, 0.5]
                            for row in program["face"]["frames"]))

    def test_loaded_poem_identity_matches_manifest(self):
        manifest_path = self.package / "program_manifest.json"
        manifest = read_json(manifest_path)
        manifest["body_sha256"] = "0" * 64
        write_json(manifest_path, manifest)
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_poem_change_is_not_the_original_program(self):
        self.edit_asset("poem.json", lambda poem: poem["lines"].__setitem__(0, "different poem"))
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_body_limit_violation_is_rejected(self):
        self.edit_asset("tracks/body.json", lambda body: body["events"][0]["positions"].__setitem__(0, 0.9))
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_interpolation_cannot_exceed_authored_duration(self):
        self.edit_asset("tracks/body.json", lambda body: body["events"][0].__setitem__("smooth_step", 999999))
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_velocity_violation_is_rejected(self):
        def mutate(body):
            body["profile"]["max_velocity_per_s"] = [0.00001] * 10
        self.edit_asset("tracks/body.json", mutate)
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_missing_middle_face_frames_is_rejected(self):
        def mutate(face):
            face["frames"] = [face["frames"][0], face["frames"][-1]]
        self.edit_asset("tracks/face.json", mutate)
        with self.assertRaises(ValueError):
            load_program(self.package)

    def test_rehashed_authoring_cannot_disagree_with_compiled_track(self):
        def mutate(timeline):
            timeline["body"]["clips"][0]["peak"]["right_1"] = 0.61
        self.edit_asset("timeline.json", mutate)
        with self.assertRaises(ValueError):
            load_program(self.package)


if __name__ == "__main__":
    unittest.main()
