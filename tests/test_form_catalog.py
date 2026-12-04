import json
import os
from pathlib import Path
import tempfile
import unittest

from performance.form_catalog import (
    BODY_CHANNELS,
    CatalogError,
    FormCatalog,
    apply_head_offsets,
    catalog_reference_payload,
    expand_form_program,
    find_package,
    load_catalog,
    plan_forms_for_lines,
    validate_head_events,
    write_form_project,
)


def _pose(offset=0.0):
    return [round(0.5 + offset, 3) for _ in BODY_CHANNELS]


def _manifest(count=22, *, extra_form=None):
    forms = []
    for index in range(1, count + 1):
        form = {
            "id": index,
            "name": f"第{index}式",
            "duration_s": 14.0 if index == 11 else 7.0,
            "handler": f"form_{index:02d}",
            "body": [
                {"t": 0.0, "positions": _pose(0.0)},
                {"t": 1.75, "positions": _pose(0.03 if index % 2 else -0.03)},
                {"t": 3.5, "positions": _pose(0.0)},
            ],
            "head": [
                {"t": 0.0, "offset": [0.0, 0.0, 0.0]},
                {"t": 1.75, "offset": [0.1 * (1 if index % 2 else -1), 0.05, 0.02]},
                {"t": 3.5, "offset": [0.0, 0.0, 0.0]},
            ],
        }
        forms.append(form)
    if extra_form:
        forms.append(extra_form)
    return {
        "schema": "poem-action-manifest-1",
        "version": "test-fixture",
        "actions": forms,
    }


class FormCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "manifest").mkdir()
        self.manifest = self.root / "manifest" / "actions.json"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, data=None, count=22, extra_form=None):
        self.manifest.write_text(
            json.dumps(data if data is not None else _manifest(count, extra_form=extra_form),
                       ensure_ascii=False),
            encoding="utf-8",
        )

    def test_loads_22_forms_and_normalizes_keyframes(self):
        self.write()
        catalog = load_catalog(self.root)
        self.assertEqual(len(catalog), 22)
        self.assertEqual(catalog.forms[10].duration_s, 14.0)
        self.assertIn("第1式", [form.name for form in catalog.forms])
        self.assertEqual(catalog.forms[0].body[0][1][4], 0.5)
        self.assertEqual(catalog.forms[0].head_at(1.75)[0], 0.1)

    def test_requires_exactly_22_forms_by_default(self):
        self.write(count=21)
        with self.assertRaisesRegex(CatalogError, "22"):
            load_catalog(self.root)
        self.assertEqual(len(load_catalog(self.root, expected_forms=None)), 21)

    def test_drops_lip_or_mouth_channels_without_importing_them(self):
        form = _manifest(count=1)["actions"][0]
        form["lip_up_c"] = [0.1, 0.2, 0.3]
        form["mouth_track"] = [{"t": 0, "value": 0.9}]
        self.write({"actions": [form]})
        catalog = load_catalog(self.root, expected_forms=None)
        self.assertEqual(len(catalog), 1)
        self.assertTrue(catalog.dropped_lip_fields)
        self.assertTrue(all("lip" in path or "mouth" in path for path in catalog.dropped_lip_fields))

    def test_rejects_32_channel_pose(self):
        form = _manifest(count=1)["actions"][0]
        form["body"] = [{"t": 0, "positions": [0.5] * 32}]
        self.write(count=1, extra_form=form)
        with self.assertRaisesRegex(CatalogError, "10"):
            load_catalog(self.root, expected_forms=None)

    def test_expands_forms_to_pose_clips_and_head_events(self):
        self.write()
        catalog = load_catalog(self.root)
        program = {"neck_owner": "body", "clips": [
            {"id": "opening", "kind": "form", "form_id": "1", "at": 2.0, "duration_s": 3.5},
        ]}
        body, head = expand_form_program(program, catalog, {"line.1.start": 2.0}, 12.0)
        self.assertEqual(body["neck_owner"], "body")
        self.assertTrue(body["clips"])
        self.assertEqual({clip["kind"] for clip in body["clips"]}, {"pose"})
        self.assertAlmostEqual(body["clips"][0]["at"], 2.0)
        self.assertEqual(body["clips"][0]["positions"][4], 0.5)
        self.assertTrue(head)
        self.assertEqual(len(head[0]["offset"]), 3)
        self.assertAlmostEqual(head[0]["t"], 2.0)
        # Head events must stay inside the clip's program window.
        self.assertLessEqual(head[-1]["t"] + head[-1]["duration_s"], 5.5 + 1e-6)

    def test_form_beyond_program_end_is_rejected(self):
        self.write()
        catalog = load_catalog(self.root)
        program = {"clips": [{"id": "late", "kind": "form", "form_id": "1", "at": 10.0, "duration_s": 7.0}]}
        with self.assertRaisesRegex(CatalogError, "超出"):
            expand_form_program(program, catalog, {}, 12.0)

    def test_head_offsets_never_touch_mouth_or_face_channels(self):
        frames = []
        for i in range(30):
            positions = [0.5] * 32
            positions[12] = 0.31
            positions[13] = 0.42
            positions[24] = 0.73
            positions[25] = 0.21
            frames.append({"t": i / 10.0, "positions": positions})
        events = [
            {"t": 0.0, "duration_s": 1.5, "offset": [0.4, -0.2, 0.1]},
            {"t": 1.5, "duration_s": 1.5, "offset": [-0.3, 0.15, -0.05]},
        ]
        before = [list(frame["positions"]) for frame in frames]
        changed = apply_head_offsets(frames, events, gain=0.5)
        self.assertGreater(changed, 0)
        for old, frame in zip(before, frames):
            for index in range(26):
                self.assertEqual(frame["positions"][index], old[index],
                                 msg=f"channel {index} changed")
            self.assertEqual(frame["positions"][12], 0.31)
            self.assertEqual(frame["positions"][13], 0.42)
            self.assertEqual(frame["positions"][24], 0.73)
            self.assertEqual(frame["positions"][25], 0.21)
        self.assertTrue(any(frame["positions"][26] != 0.5 or frame["positions"][27] != 0.5 for frame in frames))
        self.assertTrue(all(frame["positions"][28] == 0.5 for frame in frames))

    def test_head_events_are_validated_inside_program(self):
        with self.assertRaises(CatalogError):
            validate_head_events([{"t": 9.5, "duration_s": 1.0, "offset": [0, 0, 0]}], 10.0)
        with self.assertRaises(CatalogError):
            validate_head_events([{"t": 0.0, "duration_s": 1.0, "offset": [0, 0]}], 10.0)

    def test_deterministic_plan_uses_forms_without_face_control(self):
        self.write()
        catalog = load_catalog(self.root)
        plan = plan_forms_for_lines(catalog, [0.0, 2.0, 4.0], 12.0)
        self.assertEqual(plan["neck_owner"], "body")
        self.assertTrue(plan["clips"])
        self.assertTrue(all(clip["kind"] == "form" for clip in plan["clips"]))
        self.assertNotIn("face_cues", plan)
        for clip in plan["clips"]:
            self.assertGreaterEqual(clip["at"], 0.0)
            self.assertLessEqual(clip["at"] + clip["duration_s"], 12.0 + 1e-6)

    def test_build_program_keeps_mouth_track_identical(self):
        from performance.program import build_program

        self.write()
        catalog = load_catalog(self.root)
        repo = Path(__file__).resolve().parents[1]
        source = repo / "examples" / "program-jianggan.json"
        planned = write_form_project(source, catalog, self.root / "plan")
        formed = build_program(planned, self.root / "formed", overwrite=True)
        baseline = build_program(source, self.root / "baseline", overwrite=True)
        self.assertTrue(formed["body"].get("head_offsets"))
        self.assertEqual(formed["tracks"].get("head"), "tracks/head.json")
        self.assertEqual(formed["mouth"], baseline["mouth"])
        for a, b in zip(formed["face"]["frames"], baseline["face"]["frames"]):
            for channel in range(12, 26):
                self.assertEqual(a["positions"][channel], b["positions"][channel])
        self.assertEqual(len({round(f["positions"][28], 4) for f in formed["face"]["frames"]}), 1)
        self.assertGreater(len({round(f["positions"][27], 4) for f in formed["face"]["frames"]}), 1)
        from copy import deepcopy
        from performance.program import validate_tracks
        bad = deepcopy(formed)
        bad["face"]["frames"][1]["positions"][28] += 0.01
        with self.assertRaisesRegex(ValueError, "neck_yaw fixed"):
            validate_tracks(bad)

    def test_channel_array_keyframe_format(self):
        body = {"times": [0.0, 1.0]}
        for index, channel in enumerate(BODY_CHANNELS):
            body[channel] = [0.5, 0.52 if index == 0 else 0.5]
        head = {"times": [0.0, 1.0], "yaw": [0.0, 0.0], "pitch": [0.0, 0.1], "tilt": [0.0, 0.0]}
        form = {"id": 1, "name": "阵列式", "duration_s": 2.0, "body": body, "head": head}
        self.write({"actions": [form]})
        catalog = load_catalog(self.root, expected_forms=None)
        self.assertEqual(len(catalog.forms[0].body), 2)
        self.assertAlmostEqual(catalog.forms[0].head_at(1.0)[1], 0.1)

    def test_package_root_actions_json_layout(self):
        data = _manifest()
        (self.root / "actions.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        catalog = load_catalog(self.root / "actions.json")
        self.assertEqual(len(catalog), 22)
        from performance.form_catalog import write_form_project
        repo = Path(__file__).resolve().parents[1]
        planned = write_form_project(repo / "examples" / "program-jianggan.json", catalog,
                                     self.root / "root-plan")
        project = json.loads(planned.read_text(encoding="utf-8"))
        self.assertEqual(Path(project["form_catalog"]), (self.root / "actions.json").resolve())

    def test_clips_field_is_not_mistaken_for_lip(self):
        data = _manifest(count=1)
        data["clips"] = [{"id": "x"}]
        self.write(data)
        self.assertEqual(len(load_catalog(self.root, expected_forms=None)), 1)

    def test_last_keyframe_is_emitted_even_at_form_end(self):
        form = _manifest(count=1)["actions"][0]
        form["duration_s"] = 3.0
        form["body"] = [
            {"t": 0.0, "positions": _pose(0.0)},
            {"t": 1.0, "positions": _pose(0.03)},
            {"t": 3.0, "positions": _pose(-0.03)},
        ]
        form["head"] = [
            {"t": 0.0, "offset": [0.0, 0.0, 0.0]},
            {"t": 1.0, "offset": [0.1, 0.0, 0.0]},
            {"t": 3.0, "offset": [0.0, 0.0, 0.0]},
        ]
        self.write({"actions": [form]})
        catalog = load_catalog(self.root, expected_forms=None)
        body, _ = expand_form_program({"neck_owner": "body", "clips": [
            {"id": "f", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 3.0},
        ]}, catalog, {}, 5.0)
        last = body["clips"][-1]
        self.assertAlmostEqual(last["at"] + last["duration_s"], 3.0, places=6)
        self.assertNotAlmostEqual(last["positions"][0], 0.5)

    def test_head_sampling_stays_neutral_before_first_event(self):
        from performance.form_catalog import _sample_head
        events = [{"t": 5.0, "duration_s": 1.0, "offset": [0.4, 0.2, 0.1]}]
        self.assertEqual(_sample_head(events, 0.0), [0.0, 0.0, 0.0])
        self.assertEqual(_sample_head(events, 5.0), [0.0, 0.0, 0.0])
        self.assertAlmostEqual(_sample_head(events, 5.5)[0], 0.2)

    def test_rejects_non_body_neck_owner_for_forms(self):
        self.write()
        catalog = load_catalog(self.root)
        with self.assertRaisesRegex(CatalogError, "neck_owner"):
            expand_form_program({"neck_owner": "face", "clips": [
                {"id": "f", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 3.0},
            ]}, catalog, {}, 5.0)

    def test_head_events_are_sorted_after_reverse_clips(self):
        self.write()
        catalog = load_catalog(self.root)
        _, head = expand_form_program({"neck_owner": "body", "clips": [
            {"id": "late", "kind": "form", "form_id": "2", "at": 6.0, "duration_s": 3.0},
            {"id": "early", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 3.0},
        ]}, catalog, {}, 12.0)
        self.assertEqual([row["t"] for row in head], sorted(row["t"] for row in head))

    def test_env_package_discovery(self):
        self.write()
        old = os.environ.get("VF_POEM_ACTION_PACKAGE")
        os.environ["VF_POEM_ACTION_PACKAGE"] = str(self.root)
        try:
            self.assertEqual(find_package(), self.root)
        finally:
            if old is None:
                os.environ.pop("VF_POEM_ACTION_PACKAGE", None)
            else:
                os.environ["VF_POEM_ACTION_PACKAGE"] = old

    def test_loads_real_poem_action_package_22_forms(self):
        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        if not real_pkg.is_dir():
            self.skipTest("real poem_action_package directory not present")
        catalog = load_catalog(real_pkg)
        self.assertEqual(len(catalog), 22)
        self.assertEqual(catalog.get(11).duration_s, 14.0)
        self.assertEqual(catalog.get("OPEN").index, 4)
        self.assertFalse(catalog.dropped_lip_fields)
        for form in catalog.forms:
            self.assertGreaterEqual(len(form.body), 2)
            self.assertGreaterEqual(len(form.head), 2)
        ref = catalog_reference_payload(catalog)
        self.assertEqual(ref["count"], 22)
        self.assertTrue(ref["continuous_required"])
        self.assertTrue(ref["lip_track_excluded"])
        self.assertEqual(len(ref["forms"]), 22)
        self.assertNotIn("body", ref["forms"][0])
        self.assertNotIn("lip", json.dumps(ref, ensure_ascii=False).lower().replace("lip_track_excluded", ""))

    def test_continuous_choreography_has_zero_gaps_across_full_duration(self):
        self.write()
        catalog = load_catalog(self.root)
        for dur, starts in [
            (5.0, [0.0, 2.5]),
            (20.0, [0.0, 4.2, 8.8, 14.0]),
            (65.0, [0.0, 6.0, 12.0, 18.0, 25.0, 32.0, 40.0, 48.0, 56.0]),
        ]:
            plan = plan_forms_for_lines(catalog, starts, dur, poem_lines=["山雪", "松风"])
            clips = plan["clips"]
            self.assertTrue(clips)
            self.assertAlmostEqual(clips[0]["at"], 0.0, places=6)
            for a, b in zip(clips, clips[1:]):
                self.assertAlmostEqual(b["at"], a["at"] + a["duration_s"], places=5)
            self.assertAlmostEqual(clips[-1]["at"] + clips[-1]["duration_s"], dur, places=5)
            if dur >= 15.0:
                self.assertGreaterEqual(len({c["form_id"] for c in clips}), 3)

    def test_agent_propose_plan_uses_22_forms_and_fills_missing_timing(self):
        from performance.body_program import validate_body_profile
        from performance.program_planner import propose_plan

        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        if not real_pkg.is_dir():
            self.skipTest("real poem_action_package directory not present")
        catalog = load_catalog(real_pkg)
        ref = catalog_reference_payload(catalog)
        profile = validate_body_profile(json.loads((repo / "examples" / "body-profile-sdk.json").read_text(encoding="utf-8")))
        duration = 20.0
        captured_prompts = []

        class PartialAgentClient:
            def complete(self, system, user, **kwargs):
                captured_prompts.append((system, json.loads(user)))
                # Agent picks forms by ID and key, omits some at/duration_s, and stops early at ~7s.
                return {
                    "content": json.dumps({
                        "body_program": {
                            "neck_owner": "body",
                            "clips": [
                                {"id": "intro", "kind": "form", "form_id": "1"},
                                {"id": "mid", "kind": "form", "form_id": "OPEN", "duration_s": 4.0},
                            ],
                        },
                        "face_cues": [
                            {"kind": "preset", "name": "自然", "at": 0.0, "duration": 0.8, "intensity": 0.3, "note": "起"},
                            {"kind": "preset", "name": "微笑", "at": 10.0, "duration": 1.0, "intensity": 0.4, "note": "承"},
                        ],
                    }, ensure_ascii=False),
                    "usage": {"total_tokens": 50},
                }

        context = {
            "title": "雪夜行",
            "poem": {"title": "雪夜行", "lines": ["雪落松枝静", "风回石径寒", "孤灯照远水", "清夜独凭栏"]},
            "duration_s": duration,
            "anchors": {
                "program.start": 0.0, "line.1.start": 1.0, "line.2.start": 6.0,
                "line.3.start": 11.0, "line.4.start": 16.0, "poem.end": 19.0, "audio.end": 20.0,
            },
            "body_profile": profile,
            "preset_names": ["自然", "微笑"],
            "existing_face_timeline": {"duration": duration, "lines": ["雪落松枝静", "风回石径寒", "孤灯照远水", "清夜独凭栏"], "onsets": [1.0, 6.0, 11.0, 16.0], "cues": []},
            "body_required": True,
            "form_catalog": ref,
        }
        plan = propose_plan(context, PartialAgentClient(), max_attempts=1, sanitize=True)
        self.assertEqual(len(captured_prompts), 1)
        sys_prompt, payload = captured_prompts[0]
        self.assertIn("22 式动作参考集", sys_prompt)
        self.assertEqual(payload["form_catalog"]["count"], 22)
        self.assertTrue(payload["form_catalog"]["lip_track_excluded"])

        clips = plan["body_program"]["clips"]
        self.assertEqual(clips[0]["form_id"], "1")
        self.assertEqual(clips[0]["duration_s"], 7.0)
        self.assertEqual(clips[1]["form_id"], "4")
        self.assertEqual(clips[1]["duration_s"], 7.0)
        self.assertEqual(clips[-1]["form_id"], "12")
        self.assertLess(clips[-1]["duration_s"], 7.0)
        self.assertAlmostEqual(clips[0]["at"], 0.0, places=5)
        for a, b in zip(clips, clips[1:]):
            self.assertAlmostEqual(b["at"], a["at"] + a["duration_s"], places=5)
        self.assertAlmostEqual(clips[-1]["at"] + clips[-1]["duration_s"], duration, places=5)
        self.assertEqual(len(plan["face_cues"]), 2)
        self.assertEqual(plan["face_cues"][0]["t"], 0.0)

        class ChoppedAgentClient:
            def complete(self, system, user, **kwargs):
                return {
                    "content": json.dumps({
                        "body_program": {
                            "neck_owner": "body",
                            "clips": [
                                {"id": "f1", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 3.5},
                                {"id": "f2", "kind": "form", "form_id": "2", "at": 3.5, "duration_s": 7.0},
                                {"id": "f3", "kind": "form", "form_id": "3", "at": 10.5, "duration_s": 7.0},
                                {"id": "f4", "kind": "form", "form_id": "12", "at": 17.5, "duration_s": 2.5},
                            ],
                        },
                        "face_cues": [
                            {"kind": "preset", "name": "自然", "at": 0.0, "duration": 0.8, "intensity": 0.3, "note": "起"},
                        ],
                    }, ensure_ascii=False)
                }

        with self.assertRaisesRegex(ValueError, "complete uncut forms"):
            propose_plan(context, ChoppedAgentClient(), max_attempts=1, sanitize=False)

        class GappedAgentClient:
            def complete(self, system, user, **kwargs):
                return {
                    "content": json.dumps({
                        "body_program": {
                            "neck_owner": "body",
                            "clips": [
                                {"id": "f1", "kind": "form", "form_id": "1", "at": 2.0, "duration_s": 5.0},
                            ],
                        },
                        "face_cues": [
                            {"kind": "preset", "name": "自然", "at": 0.0, "duration": 0.8, "intensity": 0.3, "note": "起"},
                        ],
                    }, ensure_ascii=False)
                }

        with self.assertRaisesRegex(ValueError, "continuously at t=0.0"):
            propose_plan(context, GappedAgentClient(), max_attempts=1, sanitize=False)

    def test_real_package_build_program_continuous_and_mouth_bit_identical(self):
        from performance.program import build_program, plan_project, validate_tracks
        from performance.robot_runtime import DryRunTransport, play_program

        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        if not real_pkg.is_dir():
            self.skipTest("real poem_action_package directory not present")
        source = repo / "examples" / "program-jianggan.json"
        project = json.loads(source.read_text(encoding="utf-8-sig"))
        for key in ("poem", "audio", "face_timeline", "text_timeline", "sdk_root", "body_profile"):
            if project.get(key):
                project[key] = str((source.parent / project[key]).resolve())
        project["form_catalog"] = str(real_pkg.resolve())
        project_file = self.root / "project-real-forms.json"
        project_file.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")

        class AgentClient:
            model = "test-22-form-agent"

            def complete(self, system, user, **kwargs):
                ctx = json.loads(user)
                dur = float(ctx["duration_s"])
                return {
                    "content": json.dumps({
                        "body_program": {
                            "neck_owner": "body",
                            "clips": [
                                {"id": "a1", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 4.0},
                                {"id": "a2", "kind": "form", "form_id": "OPEN", "duration_s": min(5.0, max(1.0, dur - 4.0))},
                            ],
                        }
                    }, ensure_ascii=False),
                    "usage": {"total_tokens": 42},
                }

        planned = plan_project(project_file, AgentClient(), self.root / "plan-real", overwrite=True, sanitize=True)
        formed = build_program(planned, self.root / "formed-real", overwrite=True)
        baseline = build_program(source, self.root / "baseline-real", overwrite=True)

        validate_tracks(formed)
        events = formed["body"]["events"]
        self.assertTrue(events)
        self.assertTrue(all(ev.get("form_group") and ev.get("form_id") and ev.get("form_name") for ev in events))
        self.assertAlmostEqual(events[0]["t"], 0.0, places=5)
        for a, b in zip(events, events[1:]):
            self.assertAlmostEqual(b["t"], a["t"] + a["duration_s"], places=5)
        self.assertAlmostEqual(events[-1]["t"] + events[-1]["duration_s"], formed["duration_s"], places=5)

        self.assertEqual(formed["mouth"], baseline["mouth"])
        for a, b in zip(formed["face"]["frames"], baseline["face"]["frames"]):
            for channel in range(12, 26):
                self.assertEqual(a["positions"][channel], b["positions"][channel])
        self.assertEqual(len({round(f["positions"][28], 4) for f in formed["face"]["frames"]}), 1)
        self.assertGreater(len({round(f["positions"][27], 4) for f in formed["face"]["frames"]}), 1)

        dry_report = play_program(formed, DryRunTransport(), realtime=False, allow_unreviewed_safe=True)
        self.assertEqual(dry_report["status"], "dispatched")

    def test_write_form_project_handles_empty_face_cues(self):
        from performance.program import build_program

        self.write()
        catalog = load_catalog(self.root)
        repo = Path(__file__).resolve().parents[1]
        src_project = json.loads((repo / "examples" / "program-jianggan.json").read_text(encoding="utf-8-sig"))
        src_base = repo / "examples"
        tl = json.loads((src_base / src_project["face_timeline"]).read_text(encoding="utf-8-sig"))
        tl["cues"] = []
        empty_tl = self.root / "empty_cues_timeline.json"
        empty_tl.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
        for key in ("poem", "audio", "text_timeline", "sdk_root", "body_profile"):
            if src_project.get(key):
                src_project[key] = str((src_base / src_project[key]).resolve())
        src_project["face_timeline"] = str(empty_tl)
        proj_path = self.root / "empty-cues-project.json"
        proj_path.write_text(json.dumps(src_project, ensure_ascii=False, indent=2), encoding="utf-8")

        planned = write_form_project(proj_path, catalog, self.root / "plan-empty")
        built = build_program(planned, self.root / "built-empty", overwrite=True)
        self.assertTrue(built["body"]["events"])
        self.assertTrue(built["face"]["frames"])
        self.assertIsNotNone(built.get("mouth"))

    def test_fractional_wav_duration_never_overflows_timeline(self):
        from performance.body_program import compile_body_program, validate_body_profile
        from performance.form_catalog import validate_head_events
        from performance.program_planner import _sanitize_form_plan

        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        if not real_pkg.is_dir():
            self.skipTest("real poem_action_package directory not present")
        catalog = load_catalog(real_pkg)
        profile = validate_body_profile(json.loads((repo / "examples" / "body-profile-sdk.json").read_text(encoding="utf-8")))
        duration = 107.7373125
        anchors = {"program.start": 0.0, "line.1.start": 0.5, "audio.end": duration}

        planned_body = plan_forms_for_lines(catalog, [0.5], duration, poem_lines=["回答"])
        expanded_body, head_events = expand_form_program(
            planned_body,
            catalog,
            anchors,
            duration,
            neutral=profile["neutral"],
            max_amplitude=0.05,
            max_velocity_per_s=profile["max_velocity_per_s"],
            limits=profile["limits"],
        )
        compiled = compile_body_program(expanded_body, anchors, duration, profile)
        validated_head = validate_head_events(head_events, duration)
        self.assertTrue(all(ev["t"] + ev["duration_s"] <= duration for ev in compiled["events"]))
        self.assertTrue(all(ev["t"] + ev["duration_s"] <= duration for ev in validated_head))

        sanitized = _sanitize_form_plan(
            {"body_program": {"neck_owner": "body", "clips": [{"id": "c1", "kind": "form", "form_id": "1"}]}},
            anchors,
            duration,
            catalog,
            ["自然"],
            poem_lines=["回答"],
            face_cues_required=True,
        )
        expanded2, _ = expand_form_program(
            sanitized["body_program"],
            catalog,
            anchors,
            duration,
            neutral=profile["neutral"],
            max_amplitude=0.05,
            max_velocity_per_s=profile["max_velocity_per_s"],
            limits=profile["limits"],
        )
        compiled2 = compile_body_program(expanded2, anchors, duration, profile)
        self.assertTrue(all(ev["t"] + ev["duration_s"] <= duration for ev in compiled2["events"]))
        self.assertTrue(sanitized["face_cues"])

    def test_planner_sanitizes_trailing_brace_fence_and_missing_face_cues(self):
        from performance.body_program import validate_body_profile
        from performance.program_planner import propose_plan

        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        if not real_pkg.is_dir():
            self.skipTest("real poem_action_package directory not present")
        catalog = load_catalog(real_pkg)
        ref = catalog_reference_payload(catalog)
        profile = validate_body_profile(json.loads((repo / "examples" / "body-profile-sdk.json").read_text(encoding="utf-8")))
        duration = 14.0

        class ExtraDataClient:
            def complete(self, system, user, **kwargs):
                payload = {
                    "body_program": {
                        "neck_owner": "body",
                        "clips": [
                            {"id": "f1", "kind": "form", "form_id": "1", "at": 0.0, "duration_s": 7.0},
                            {"id": "f2", "kind": "form", "form_id": "10", "at": 7.0, "duration_s": 7.0},
                        ],
                    },
                    "explanation": "extra comment",
                }
                return {"content": "```json\n" + json.dumps(payload, ensure_ascii=False) + "}\n```"}

        context = {
            "title": "测试",
            "poem": {"title": "测试", "lines": ["第一句"]},
            "duration_s": duration,
            "anchors": {"program.start": 0.0, "line.1.start": 0.5, "audio.end": duration},
            "body_profile": profile,
            "preset_names": ["自然", "微笑"],
            "existing_face_timeline": {"duration": duration, "lines": ["第一句"], "onsets": [0.5], "cues": []},
            "body_required": True,
            "form_catalog": ref,
        }
        plan = propose_plan(context, ExtraDataClient(), max_attempts=1, sanitize=True)
        self.assertEqual(len(plan["body_program"]["clips"]), 2)
        self.assertEqual(plan["face_cues"][0]["t"], 0.0)
        with self.assertRaises(ValueError):
            propose_plan(context, ExtraDataClient(), max_attempts=1, sanitize=False)

    def test_calibrated_poem22_profile_preserves_full_motion_and_mouth_identity(self):
        from performance.program import build_program, validate_tracks
        from performance.robot_runtime import DryRunTransport, play_program

        repo = Path(__file__).resolve().parents[1]
        real_pkg = repo / "poem_action_package"
        poem22_profile = repo / "examples" / "body-profile-poem22.json"
        if not real_pkg.is_dir() or not poem22_profile.is_file():
            self.skipTest("real poem_action_package or body-profile-poem22.json not present")

        source = repo / "examples" / "program-jianggan.json"
        project = json.loads(source.read_text(encoding="utf-8-sig"))
        for key in ("poem", "audio", "face_timeline", "text_timeline", "sdk_root"):
            if project.get(key):
                project[key] = str((source.parent / project[key]).resolve())
        project["body_profile"] = str(poem22_profile.resolve())
        project["form_catalog"] = str(real_pkg.resolve())
        project["hardware"] = {"reviewed_for_hardware": True}

        tl = json.loads(Path(project["face_timeline"]).read_text(encoding="utf-8-sig"))
        dur = float(tl["duration"])
        clips = [
            {"id": "c1", "kind": "form", "form_id": "3", "at": 0.0, "duration_s": 7.0},
            {"id": "c2", "kind": "form", "form_id": "4", "at": 7.0, "duration_s": 7.0},
        ]
        cur = 14.0
        idx_num = 3
        while dur - cur >= 7.0 - 1e-6:
            clips.append({"id": f"c{idx_num}", "kind": "form", "form_id": "12", "at": cur, "duration_s": 7.0})
            cur += 7.0
            idx_num += 1
        if dur - cur > 0.02:
            clips.append({"id": f"c{idx_num}", "kind": "form", "form_id": "12", "at": cur, "duration_s": round(dur - cur, 6)})
        body_path = self.root / "body-full-22.json"
        body_path.write_text(json.dumps({
            "neck_owner": "body",
            "clips": clips,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        project["body_program"] = str(body_path)

        project_file = self.root / "project-poem22-full.json"
        project_file.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")

        formed = build_program(project_file, self.root / "formed-poem22", overwrite=True)
        baseline = build_program(source, self.root / "baseline-poem22", overwrite=True)
        validate_tracks(formed)

        from performance.preview_server import PreviewSnapshot
        public = PreviewSnapshot(self.root / "formed-poem22").payload['program']['provenance']
        self.assertEqual(set(public), {'motion_reference'})
        self.assertEqual(public['motion_reference']['catalog_forms'], 22)
        self.assertEqual(public['motion_reference']['body_gain'], 1.0)
        self.assertFalse(public['motion_reference']['amplitude_limited'])

        events = formed["body"]["events"]
        right_arm_max = max(ev["positions"][6] for ev in events)
        neck_values = {round(ev["positions"][4], 4) for ev in events}
        self.assertGreater(right_arm_max, 0.95)
        self.assertGreater(len(neck_values), 1)
        self.assertEqual(len({round(f["positions"][28], 4) for f in formed["face"]["frames"]}), 1)
        self.assertAlmostEqual(formed["face"]["frames"][0]["positions"][28], 0.5, places=5)
        self.assertEqual(formed["mouth"], baseline["mouth"])
        for a, b in zip(formed["face"]["frames"], baseline["face"]["frames"]):
            for channel in range(12, 26):
                self.assertEqual(a["positions"][channel], b["positions"][channel])

        dry_report = play_program(formed, DryRunTransport(), realtime=False, allow_unreviewed_safe=False)
        self.assertEqual(dry_report["status"], "dispatched")


if __name__ == "__main__":
    unittest.main()
