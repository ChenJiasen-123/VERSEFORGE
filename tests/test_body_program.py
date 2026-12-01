import copy
import json
from pathlib import Path
import unittest

from performance.body_program import BODY_CHANNELS, compile_body_program, validate_body_profile


class BodyProgramTests(unittest.TestCase):
    def profile(self):
        return validate_body_profile()

    def pose(self, at=0, duration=1, **positions):
        return {"kind": "pose", "at": at, "duration_s": duration, "positions": positions}

    def compile(self, clips, **kwargs):
        return compile_body_program({"clips": clips, **kwargs.pop("program", {})},
                                    {"line.1.start": 2.5, "audio.end": 12}, 12, **kwargs)

    def test_native_order_and_no_implicit_14d_conversion(self):
        result = self.compile([self.pose(right_1=0.6)])
        self.assertEqual(result["channels"], BODY_CHANNELS)
        self.assertEqual(result["events"][0]["positions"][6], 0.6)
        self.assertEqual(result["events"][0]["positions"][0], 0.5)
        self.assertTrue(result["requires_body_neck_ownership"])
        invalid = self.pose()
        invalid["positions"] = [0.5] * 14
        with self.assertRaisesRegex(ValueError, "14-DOF"):
            self.compile([invalid])

    def test_anchor_relative_gesture_expands_all_four_phases(self):
        result = self.compile([{
            "id": "offer", "kind": "gesture", "at": {"anchor": "line.1.start", "offset_s": -0.5},
            "prepare_s": 0.5, "stroke_s": 0.8, "hold_s": 0.6, "retract_s": 1,
            "prepare": {"right_1": 0.52}, "peak": {"right_1": 0.6}, "retract": {},
        }])
        events = result["events"]
        self.assertEqual([e["phase"] for e in events], ["prepare", "stroke", "hold", "retract"])
        for actual, expected in zip([e["t"] for e in events], [2, 2.5, 3.3, 3.9]):
            self.assertAlmostEqual(actual, expected)
        self.assertEqual(events[-1]["positions"], [0.5] * 10)
        self.assertFalse(result["profile"]["reviewed_for_hardware"])

    def test_sorting_and_overlapping_action_intervals(self):
        result = self.compile([self.pose(at=4), self.pose(at=0)])
        self.assertEqual([e["t"] for e in result["events"]], [0, 4])
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.compile([self.pose(at=0, duration=2), self.pose(at=1)])

    def test_duration_bounds_and_unknown_anchors(self):
        for at, duration in [(-0.1, 1), (11.5, 1), (0, 0)]:
            with self.subTest(at=at, duration=duration), self.assertRaises(ValueError):
                self.compile([self.pose(at, duration)])
        with self.assertRaisesRegex(ValueError, "unknown timeline anchor"):
            self.compile([self.pose({"anchor": "missing"})])

    def test_neck_ownership_conflict(self):
        with self.assertRaisesRegex(ValueError, "neck conflict"):
            self.compile([self.pose(neck_yaw=0.55)])
        result = self.compile([self.pose(neck_yaw=0.55)], program={"neck_owner": "body"})
        self.assertEqual(result["neck_owner"], "body")
        self.assertEqual(result["events"][0]["positions"][4], 0.55)

    def test_velocity_limits_check_actual_interpolation_not_idle_gap(self):
        with self.assertRaisesRegex(ValueError, "velocity"):
            self.compile([self.pose(at=8, duration=0.1, left_1=0.6)])
        result = self.compile([self.pose(duration=0.333, left_1=0.58)])
        event = result["events"][0]
        self.assertEqual((event["smooth_step"], event["step_gap_ms"]), (33, 10))
        self.assertLessEqual(event["smooth_step"] * event["step_gap_ms"] / 1000, event["duration_s"])

    def test_limits_and_nonfinite_input_fail(self):
        p = self.profile()
        p["limits"][0] = [0.4, 0.55]
        with self.assertRaisesRegex(ValueError, "limit"):
            self.compile([self.pose(left_1=0.6)], profile=p)
        for value in [float("nan"), float("inf"), True]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.compile([self.pose(left_1=value)])

    def test_named_actions_require_declared_duration_and_neck_ownership(self):
        action = {"id": "welcome", "kind": "action", "at": 0, "action_name": "welcome"}
        with self.assertRaisesRegex(ValueError, "declared"):
            self.compile([action])
        p = self.profile()
        p["actions"] = {"welcome": {"duration_s": 2, "neck_safe": False}}
        with self.assertRaisesRegex(ValueError, "neck conflict"):
            self.compile([action], profile=p)
        p["actions"]["welcome"]["neck_safe"] = True
        result = self.compile([action], profile=p)
        self.assertEqual(result["events"][0], {
            "t": 0.0, "kind": "action", "duration_s": 2.0,
            "action_name": "welcome", "action_id": "welcome",
        })
        with self.assertRaisesRegex(ValueError, "match"):
            self.compile([{**action, "duration_s": 3}], profile=p)

    def test_unknown_named_action_end_pose_prevents_unchecked_transition(self):
        p = self.profile()
        p["actions"] = {"wave": {"duration_s": 2, "neck_safe": True}}
        action = {"kind": "action", "at": 0, "action_name": "wave"}
        with self.assertRaisesRegex(ValueError, "final_positions"):
            self.compile([action, self.pose(at=3)], profile=p)
        p["actions"]["wave"]["final_positions"] = [0.5] * 10
        self.assertEqual(len(self.compile([action, self.pose(at=3)], profile=p)["events"]), 2)

    def test_profile_cannot_claim_invalid_mapping_or_calibration(self):
        for changed in [{"channels": BODY_CHANNELS[::-1]}, {"reviewed_for_hardware": "yes"},
                        {"neutral": [0.5] * 14}, {"max_velocity_per_s": 0}]:
            p = {**self.profile(), **changed}
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_body_profile(p)

    def test_no_mutation_of_authoring_or_profile(self):
        p = self.profile()
        program = {"clips": [self.pose(right_3=0.6)]}
        before = copy.deepcopy((program, p))
        compile_body_program(program, {}, 10, p)
        self.assertEqual((program, p), before)

    def test_sample_program_and_profile_compile(self):
        root = Path(__file__).resolve().parents[1]
        program = json.loads((root / "examples/body-program-jianggan.json").read_text(encoding="utf-8"))
        profile = json.loads((root / "examples/body-profile-sdk.json").read_text(encoding="utf-8"))
        result = compile_body_program(program, {"line.1.start": 2.5, "audio.end": 61.87}, 61.87, profile)
        self.assertEqual(len(result["events"]), 5)
        self.assertEqual(result["neck_owner"], "body")
        self.assertFalse(result["profile"]["reviewed_for_hardware"])


if __name__ == "__main__":
    unittest.main()
