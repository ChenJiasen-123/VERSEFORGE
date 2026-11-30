"""API-to-package integration uses a fake provider and existing upstream media."""
import json
from pathlib import Path
import tempfile
import unittest

from performance.program import build_program, file_hash, load_program, plan_project, read_json


ROOT = Path(__file__).resolve().parents[1]
SDK = Path(r"C:\Users\Linza\Documents\sdk(2)(1)\sdk")


class PlannerClient:
    model = "fake-model"
    key = "sk-this-must-never-be-saved"

    def __init__(self, *, invalid=False, fail=False):
        self.calls = []
        self.invalid, self.fail = invalid, fail

    def complete(self, system, user, **kwargs):
        self.calls.append({"context": json.loads(user), **kwargs})
        if self.fail:
            raise RuntimeError("provider is offline")
        if self.invalid:
            content = json.dumps({"body_program": {"neck_owner": "body", "clips": []}})
        else:
            context = json.loads(user)
            peaks = [{"right_1": .54, "right_3": .53}, {"left_1": .54, "left_3": .53},
                     {"left_1": .53, "right_1": .53, "left_3": .54, "right_3": .54},
                     {"right_4": .54, "right_3": .54}, {"left_4": .46, "left_3": .54},
                     {"left_4": .54, "right_4": .46}]
            count = len(context["poem"]["lines"])
            clips = [{"id": f"api-phrase-{i + 1}", "kind": "gesture",
                      "at": {"anchor": f"line.{i + 1}.start", "offset_s": -.5},
                      "prepare_s": .5, "stroke_s": .8, "hold_s": .6, "retract_s": 1,
                      "prepare": {}, "peak": peak, "retract": {}} for i, peak in enumerate(peaks[:count])]
            content = json.dumps({"body_program": {"neck_owner": "body", "clips": clips}})
        return {"content": content, "usage": {"total_tokens": 200},
                "response_metadata": {
                    "id": "request-123", "model": "fake-model", "created": 123,
                    "started_utc": "2026-11-29T00:00:00+00:00",
                    "key": self.key, "key_fingerprint_sha256": "FINGERPRINT_MUST_NOT_BE_SAVED",
                }, "request_settings": {"private_key": self.key}}


@unittest.skipUnless((SDK / "hal_gateway_dispatch/face_simulator/model.py").exists(),
                     "Local HAL SDK required for real existing-media integration")
class ProgramPlanProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory()
        cls.workspace_path = Path(cls.workspace.name)
        cls.project = ROOT / "examples/program-jianggan.json"
        cls.client = PlannerClient()
        cls.authored_project = plan_project(cls.project, cls.client, cls.workspace_path / "planned")
        cls.package = cls.workspace_path / "package"
        cls.program = build_program(cls.authored_project, cls.package)
        cls.baseline = build_program(cls.project, cls.workspace_path / "baseline")

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def test_single_api_call_produces_reusable_project(self):
        self.assertEqual(len(self.client.calls), 1)
        self.assertTrue(self.client.calls[0]["context"]["body_required"])
        self.assertEqual(self.client.calls[0]["thinking"], "disabled")
        self.assertTrue(self.authored_project.exists())
        api_plan = read_json(self.authored_project.parent / "api-plan.json")
        self.assertEqual(api_plan["api_calls"], 1)
        self.assertTrue(api_plan["reused_existing_face_timeline"])

    def test_saved_artifacts_omit_client_credentials_and_fingerprint(self):
        for path in self.authored_project.parent.rglob("*.json"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertNotIn(PlannerClient.key, text)
                self.assertNotIn("FINGERPRINT_MUST_NOT_BE_SAVED", text)
                self.assertNotIn("key_fingerprint_sha256", text)
                self.assertNotIn("private_key", text)
        api_plan = read_json(self.authored_project.parent / "api-plan.json")
        self.assertEqual(api_plan["response"]["id"], "request-123")
        self.assertEqual(api_plan["usage"]["total_tokens"], 200)

    def test_successful_plan_build_load_preserves_exact_audio_and_face(self):
        loaded = load_program(self.package)
        self.assertEqual(loaded["face"], self.baseline["face"])
        self.assertEqual(file_hash(loaded["audio"]["path"]),
                         file_hash(ROOT / "examples/jianggan/robot_16k.wav"))
        source = read_json(self.project)
        authored = read_json(self.authored_project)
        self.assertEqual(Path(authored["face_timeline"]),
                         (self.project.parent / source["face_timeline"]).resolve())
        self.assertEqual(len(loaded["body"]["events"]), 16)
        self.assertAlmostEqual(loaded["body"]["events"][0]["t"], .64)
        self.assertFalse(loaded["hardware"]["reviewed_for_hardware"])
        self.assertFalse(loaded["body"]["profile"]["reviewed_for_hardware"])

    def test_invalid_plan_retains_diagnostic_without_project_or_package(self):
        folder = self.workspace_path / "invalid-plan"
        client = PlannerClient(invalid=True)
        with self.assertRaises(ValueError):
            plan_project(self.project, client, folder)
        self.assertEqual(len(client.calls), 1)
        self.assertTrue((folder / "plan-failure.json").exists())
        self.assertFalse((folder / "project.json").exists())
        self.assertFalse((folder / "body-program.json").exists())
        self.assertFalse((folder / "program_manifest.json").exists())

    def test_provider_failure_does_not_create_partial_executable_project(self):
        folder = self.workspace_path / "provider-failure"
        client = PlannerClient(fail=True)
        with self.assertRaisesRegex(RuntimeError, "offline"):
            plan_project(self.project, client, folder)
        self.assertEqual(len(client.calls), 1)
        self.assertFalse((folder / "project.json").exists())
        failure = read_json(folder / "plan-failure.json")
        self.assertEqual(failure["status"], "invalid")
        self.assertNotIn("key", failure)

    def test_existing_nonempty_output_rejected_before_api_call(self):
        client = PlannerClient()
        before = file_hash(self.authored_project)
        with self.assertRaisesRegex(ValueError, "empty"):
            plan_project(self.project, client, self.authored_project.parent)
        self.assertEqual(client.calls, [])
        self.assertEqual(file_hash(self.authored_project), before)


if __name__ == "__main__":
    unittest.main()
