import copy
import json
import unittest

from performance.body_program import validate_body_profile
from performance.program_planner import propose_plan, resolve_body_choreography


class Client:
    def __init__(self, plan=None, content=None, error=None):
        self.plan, self.content, self.error = plan, content, error
        self.calls = []

    def complete(self, system, user, **kwargs):
        self.calls.append({"system": system, "user": json.loads(user), **kwargs})
        if self.error:
            raise self.error
        return {"content": self.content if self.content is not None else json.dumps(self.plan)}


class ProgramPlannerTests(unittest.TestCase):
    def setUp(self):
        self.context = {
            "title": "sample", "poem": {"title": "sample", "lines": ["first", "last"]},
            "duration_s": 12,
            "anchors": {"program.start": 0, "line.1.start": 2.5, "line.2.start": 7, "audio.end": 12},
            "body_profile": validate_body_profile(),
            "existing_face_timeline": {"cues": [{"t": 0, "kind": "preset", "name": "natural", "duration": 1}]},
            "preset_names": ["natural", "sad"],
        }
        self.plan = {"body_program": {"neck_owner": "body", "clips": [{
            "id": "offer", "kind": "gesture", "at": {"anchor": "line.1.start", "offset_s": -0.5},
            "prepare_s": 0.5, "stroke_s": 0.8, "hold_s": 0.6, "retract_s": 1,
            "prepare": {"right_1": 0.52}, "peak": {"right_1": 0.54}, "retract": {},
        }]}}

    def test_single_api_call_and_preserve_existing_face_by_default(self):
        client = Client(self.plan)
        before = copy.deepcopy(self.context)
        result = propose_plan(self.context, client)
        self.assertEqual(result, self.plan)
        self.assertNotIn("face_cues", result)
        self.assertEqual(self.context, before)
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual((call["timeout"], call["max_tokens"], call["thinking"]), (90, 8192, "disabled"))
        self.assertEqual(call["user"]["anchors"]["line.1.start"], 2.5)
        self.assertEqual(call["user"]["existing_face_timeline"], self.context["existing_face_timeline"])

    def test_valid_preset_plan_resolves_anchors(self):
        self.plan["face_cues"] = [
            {"kind": "preset", "name": "natural", "at": {"anchor": "program.start"}, "duration": 1, "intensity": 0.2},
            {"kind": "preset", "name": "sad", "at": {"anchor": "line.2.start", "offset_s": -0.4}, "duration": 1, "intensity": 0.4},
        ]
        result = propose_plan(self.context, Client(self.plan))
        self.assertEqual(result["face_cues"][0]["t"], 0)
        self.assertAlmostEqual(result["face_cues"][1]["t"], 6.6)

    def test_api_failure_has_no_retry(self):
        client = Client(error=RuntimeError("provider offline"))
        with self.assertRaisesRegex(RuntimeError, "provider offline"):
            propose_plan(self.context, client)
        self.assertEqual(len(client.calls), 1)

    def test_invalid_output_strict_json_without_retries(self):
        for content in ["not JSON", "```json\n{}\n```", "[]", '{"body_program":NaN}',
                        '{"body_program":{},"body_program":{}}']:
            client = Client(content=content)
            with self.subTest(content=content), self.assertRaises(ValueError):
                propose_plan(self.context, client)
            self.assertEqual(len(client.calls), 1)

    def test_model_cannot_set_calibration_or_extra_top_level_fields(self):
        for location in ("top", "body", "clip"):
            plan = copy.deepcopy(self.plan)
            target = plan if location == "top" else plan["body_program"] if location == "body" else plan["body_program"]["clips"][0]
            target["reviewed_for_hardware"] = True
            with self.subTest(location=location), self.assertRaisesRegex(ValueError, "unsupported"):
                propose_plan(self.context, Client(plan))

    def test_body_velocity_range_and_unknown_anchor_fail(self):
        modifications = [
            {"peak": {"right_1": 2}},
            {"stroke_s": 0.02},
            {"at": {"anchor": "missing"}},
            {"at": 11},
            {"peak": [0.5] * 14},
        ]
        for changes in modifications:
            plan = copy.deepcopy(self.plan)
            plan["body_program"]["clips"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                propose_plan(self.context, Client(plan))

    def test_face_neck_ownership_not_allowed_for_planned_body_events(self):
        self.plan["body_program"]["neck_owner"] = "face"
        with self.assertRaisesRegex(ValueError, "neck ownership"):
            propose_plan(self.context, Client(self.plan))

    def test_named_action_must_be_configured_with_known_duration(self):
        self.plan["body_program"]["clips"] = [{"id": "wave", "kind": "action", "at": 0, "action_name": "wave"}]
        with self.assertRaisesRegex(ValueError, "declared"):
            propose_plan(self.context, Client(self.plan))
        self.context["body_profile"]["actions"] = {"wave": {"duration_s": 2, "neck_safe": False}}
        with self.assertRaisesRegex(ValueError, "neck_safe"):
            propose_plan(self.context, Client(self.plan))
        self.context["body_profile"]["actions"]["wave"]["neck_safe"] = True
        self.assertEqual(propose_plan(self.context, Client(self.plan)), self.plan)

    def test_required_body_must_generate_complete_modest_gesture(self):
        self.context["body_required"] = True
        self.plan["body_program"]["clips"][0]["peak"] = {"right_1": 0.54}
        self.assertEqual(propose_plan(self.context, Client(self.plan)), self.plan)
        for changes in [{"peak": {"right_1": 0.6}}, {"hold_s": 0.2}, {"stroke_s": "slow"}]:
            plan = copy.deepcopy(self.plan)
            plan["body_program"]["clips"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                propose_plan(self.context, Client(plan))
        self.plan["body_program"]["clips"] = []
        with self.assertRaisesRegex(ValueError, "body_required"):
            propose_plan(self.context, Client(self.plan))

    def test_api_cannot_move_neck_even_when_body_owns_it(self):
        self.plan["body_program"]["clips"][0]["peak"]["neck_yaw"] = 0.53
        with self.assertRaisesRegex(ValueError, "neutral neck_yaw"):
            propose_plan(self.context, Client(self.plan))

    def test_face_cue_whitelist_and_bounds(self):
        good = {"kind": "preset", "name": "natural", "t": 0, "duration": 1, "intensity": 0.4}
        invalid = [
            {**good, "name": "invented"},
            {**good, "positions": [0.5] * 32},
            {**good, "intensity": 2},
            {**good, "t": 1},
            {**good, "duration": 13},
            {**good, "at": {"anchor": "program.start"}},
        ]
        for cue in invalid:
            plan = {**self.plan, "face_cues": [cue]}
            with self.subTest(cue=cue), self.assertRaises(ValueError):
                propose_plan(self.context, Client(plan))

    def test_invalid_context_rejected_before_api(self):
        for changes in [{"duration_s": float("inf")}, {"anchors": {"bad": -1}},
                        {"preset_names": [True]}, {"body_profile": {"channels": ["fake"]}}]:
            client = Client(self.plan)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                propose_plan({**self.context, **changes}, client)
            self.assertEqual(client.calls, [])

    def test_empty_face_replacement_and_duplicate_times_rejected(self):
        for cues in [[], [
            {"kind": "preset", "name": "natural", "t": 0, "duration": 1},
            {"kind": "preset", "name": "sad", "t": 0, "duration": 1},
        ]]:
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                propose_plan(self.context, Client({**self.plan, "face_cues": cues}))

    def long_context_and_plan(self):
        context = copy.deepcopy(self.context)
        context.update(duration_s=60, body_required=True,
                       anchors={"program.start": 0, "audio.end": 60,
                                **{f"line.{i + 1}.start": 2 + i * 7 for i in range(8)}})
        peaks = [{"right_1": .54, "right_3": .53}, {"left_1": .54, "left_3": .53},
                 {"left_1": .53, "right_1": .53, "left_3": .54, "right_3": .54},
                 {"right_4": .54, "right_3": .54}, {"left_4": .46, "left_3": .54},
                 {"left_4": .54, "right_4": .46}]
        clips = [{"id": f"phrase-{i + 1}", "kind": "gesture",
                  "at": {"anchor": f"line.{i + 1}.start", "offset_s": -.5},
                  "prepare_s": .5, "stroke_s": .8, "hold_s": .6, "retract_s": 1,
                  "prepare": {}, "peak": peak, "retract": {}} for i, peak in enumerate(peaks)]
        return context, {"body_program": {"neck_owner": "body", "clips": clips}}

    def test_duration_aware_budget_replaces_three_clip_ceiling(self):
        context, plan = self.long_context_and_plan()
        client = Client(plan)
        self.assertEqual(propose_plan(context, client), plan)
        policy = client.calls[0]["user"]["body_choreography"]
        self.assertEqual((policy["min_phrases"], policy["max_phrases"], policy["line_count"]), (6, 10, 8))
        short = resolve_body_choreography(self.context, self.context["body_profile"], 12)
        self.assertEqual((short["min_phrases"], short["max_phrases"]), (1, 2))

    def test_configurable_phrase_budget_is_forwarded_and_enforced(self):
        context, plan = self.long_context_and_plan()
        context["body_choreography"] = {"min_phrases": 4, "max_phrases": 8, "min_distinct_gestures": 2}
        plan["body_program"]["clips"] = plan["body_program"]["clips"][:4]
        self.assertEqual(propose_plan(context, Client(plan)), plan)
        plan["body_program"]["clips"] = plan["body_program"]["clips"][:3]
        with self.assertRaisesRegex(ValueError, "4..8"):
            propose_plan(context, Client(plan))

    def test_default_minimum_cannot_be_filled_with_static_or_identical_phrases(self):
        context, plan = self.long_context_and_plan()
        for stationary in (True, False):
            repeated = copy.deepcopy(plan)
            for clip in repeated["body_program"]["clips"]:
                clip["peak"] = {"right_1": .54}
                clip["prepare"] = {"right_1": .54} if stationary else {}
                clip["retract"] = {"right_1": .54} if stationary else {}
            with self.subTest(stationary=stationary), self.assertRaisesRegex(ValueError, "effective|variation"):
                propose_plan(context, Client(repeated))

    def test_neutral_or_waist_only_gestures_do_not_count_as_upper_limb_phrases(self):
        for peak in ({}, {"waist": .54}):
            plan = copy.deepcopy(self.plan)
            self.context["body_required"] = True
            plan["body_program"]["clips"][0].update(prepare={}, peak=peak, retract={})
            with self.subTest(peak=peak), self.assertRaisesRegex(ValueError, "non-neutral arm"):
                propose_plan(self.context, Client(plan))

    def test_policy_rejected_before_payment_when_invalid_or_unfit(self):
        for policy in [{"min_phrases": 3, "max_phrases": 2}, {"max_phrases": 64},
                       {"max_amplitude": .06}, {"min_phase_s": .1}, {"min_phase_s": 20},
                       {"min_phrases": True}, {"min_effective_delta": 0},
                       {"unknown": "ignored"}, {"min_distinct_gestures": 9}]:
            context = {**self.context, "body_required": True, "body_choreography": policy}
            client = Client(self.plan)
            with self.subTest(policy=policy), self.assertRaises(ValueError):
                propose_plan(context, client)
            self.assertEqual(client.calls, [])

    def test_review_flag_alone_never_expands_default_amplitude(self):
        self.context["body_profile"]["reviewed_for_hardware"] = True
        plan = copy.deepcopy(self.plan)
        plan["body_program"]["clips"][0]["peak"] = {"right_1": .57}
        with self.assertRaisesRegex(ValueError, "amplitude"):
            propose_plan(self.context, Client(plan))
        self.context["body_choreography"] = {"max_amplitude": .08}
        self.assertEqual(propose_plan(self.context, Client(plan)), plan)


if __name__ == "__main__":
    unittest.main()
