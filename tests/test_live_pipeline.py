import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import wave
import threading
from unittest.mock import patch,MagicMock

from performance.live_pipeline import run_live_pipeline
from performance.program_planner import propose_plan
from performance.robot_connection import DEFAULT_LOCAL_SDK
from performance.robot_runtime import BODY_CHANNELS, DryRunTransport, play_program


class MouthCacheVersionTests(unittest.TestCase):
    def test_local_mode_is_required_for_new_program_reuse(self):
        from performance.live_pipeline import _uses_current_mouth
        from performance.mouth_program import BILABIAL_CLOSURE_MODE
        self.assertTrue(_uses_current_mouth({"mouth": None}))
        self.assertFalse(_uses_current_mouth({"mouth": {"bilabial_closure": True}}))
        self.assertFalse(_uses_current_mouth({"mouth": {"bilabial_closure_mode": "old-mode"}}))
        self.assertTrue(_uses_current_mouth({"mouth": {
            "bilabial_closure": True, "bilabial_closure_mode": BILABIAL_CLOSURE_MODE}}))


def _make_wav(path: Path, seconds: float = 30.0, rate: int = 16000) -> str:
    pcm = b"\0\0" * int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return hashlib.sha256(pcm).hexdigest()


def _valid_body_plan(duration: float = 30.0, preset_names: list[str] | None = None) -> dict:
    p0 = (preset_names or ["neutral", "happy"])[0]
    p1 = (preset_names or ["neutral", "happy"])[-1]
    return {
        "body_program": {
            "neck_owner": "body",
            "clips": [
                {
                    "id": "open-left",
                    "kind": "gesture",
                    "at": {"anchor": "line.1.start", "offset_s": 0.0},
                    "prepare_s": 0.6, "stroke_s": 0.8, "hold_s": 0.8, "retract_s": 0.8,
                    "prepare": {"left_1": 0.52},
                    "peak": {"left_1": 0.54, "left_3": 0.52},
                    "retract": {"left_1": 0.51},
                },
                {
                    "id": "turn-right",
                    "kind": "gesture",
                    "at": {"anchor": "line.2.start", "offset_s": 0.0},
                    "prepare_s": 0.6, "stroke_s": 0.8, "hold_s": 0.8, "retract_s": 0.8,
                    "prepare": {"right_1": 0.52},
                    "peak": {"right_1": 0.54, "right_2": 0.52},
                    "retract": {"right_1": 0.51},
                },
                {
                    "id": "close-both",
                    "kind": "gesture",
                    "at": {"anchor": "line.3.start", "offset_s": 0.0},
                    "prepare_s": 0.6, "stroke_s": 0.8, "hold_s": 0.8, "retract_s": 0.8,
                    "prepare": {"left_1": 0.52, "right_1": 0.52},
                    "peak": {"left_1": 0.54, "right_1": 0.53, "right_4": 0.52},
                    "retract": {"left_1": 0.5, "right_1": 0.5},
                },
            ],
        },
        "face_cues": [
            {"kind": "preset", "name": p0, "at": {"anchor": "program.start", "offset_s": 0.0}, "duration": 0.8, "intensity": 0.2, "note": "开场"},
            {"kind": "preset", "name": p1, "at": {"anchor": "line.2.start", "offset_s": 0.0}, "duration": 1.0, "intensity": 0.35, "note": "舒展"},
        ],
    }


class NonBlockingWorkflowTests(unittest.TestCase):
    def test_cancelled_console_play_never_uploads_or_starts_and_keeps_shared_ssh_open(self):
        cancel=threading.Event();cancel.set();runner=MagicMock()
        with tempfile.TemporaryDirectory() as folder,patch('performance.live_pipeline.RobotDeployer') as deployer:
            with self.assertRaises(InterruptedError):
                run_live_pipeline(work_dir=Path(folder)/'cancelled',mode='live',host='192.0.2.1',
                    existing_program_dir=Path(folder)/'not-loaded',ssh_runner=runner,cancel_event=cancel)
            deployer.assert_not_called();runner.close.assert_not_called()

    def test_allow_unreviewed_safe_permits_safe_bounds_and_rejects_excess_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "audio.wav"
            digest = _make_wav(wav_path, seconds=1.0)
            program = {
                "title": "safe-live",
                "duration_s": 1.0,
                "fps": 30,
                "hardware": {"reviewed_for_hardware": False},
                "audio": {"path": str(wav_path), "sample_rate": 16000, "pcm_sha256": digest, "duration_s": 1.0},
                "face": {"frames": [{"t": 0.0, "positions": [0.5] * 32}, {"t": 0.5, "positions": [0.52] * 32}]},
                "body": {
                    "channels": BODY_CHANNELS,
                    "neck_owner": "body",
                    "profile": {"reviewed_for_hardware": False, "neutral": [0.5] * 10},
                    "events": [{
                        "t": 0.2, "kind": "pose",
                        "positions": [0.54, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
                        "duration_s": 0.3, "action_id": "pose-1", "smooth_step": 30, "step_gap_ms": 10,
                    }],
                },
            }
            for f in program["face"]["frames"]:
                f["positions"][26:29] = [0.5, 0.5, 0.5]

            tx = DryRunTransport()
            tx.is_live = True
            # Strict mode still rejects unreviewed profiles.
            with self.assertRaisesRegex(ValueError, "head-channel"):
                play_program(program, tx, realtime=False, allow_unreviewed_safe=False)

            # Safe unreviewed mode succeeds within ±0.05 neutral bounds.
            res = play_program(program, tx, realtime=False, allow_unreviewed_safe=True)
            self.assertEqual(res["status"], "dispatched")
            self.assertEqual(res["hardware_review_mode"], "unreviewed_safe_bounds")

            # Exceeding ±0.05 is still rejected even when allow_unreviewed_safe=True.
            program["body"]["events"][0]["positions"][0] = 0.62
            with self.assertRaisesRegex(ValueError, "offset > 0.05"):
                play_program(program, tx, realtime=False, allow_unreviewed_safe=True)

    def test_propose_plan_retries_and_enforces_face_cues_when_existing_empty(self):
        calls = []

        class FlakyClient:
            def complete(self, system, user, **kwargs):
                calls.append(json.loads(user))
                if len(calls) == 1:
                    # First attempt omits face_cues even though existing_face_timeline has empty cues.
                    bad = _valid_body_plan(30.0)
                    del bad["face_cues"]
                    return {"content": json.dumps(bad, ensure_ascii=False)}
                return {"content": json.dumps(_valid_body_plan(30.0), ensure_ascii=False)}

        profile = {
            "id": "test-safe-profile",
            "channels": BODY_CHANNELS,
            "neutral": [0.5] * 10,
            "limits": [[0.35, 0.65]] * 10,
            "max_velocity_per_s": 0.2,
            "reviewed_for_hardware": False,
            "actions": {},
        }
        context = {
            "title": "山晓独行",
            "duration_s": 30.0,
            "anchors": {
                "program.start": 0.0,
                "line.1.start": 2.0,
                "line.2.start": 10.0,
                "line.3.start": 18.0,
                "poem.end": 26.0,
                "audio.end": 30.0,
            },
            "body_profile": profile,
            "preset_names": ["neutral", "happy"],
            "existing_face_timeline": {"duration": 30.0, "lines": ["一", "二", "三"], "onsets": [2.0, 10.0, 18.0], "cues": []},
            "body_required": True,
        }
        plan = propose_plan(context, FlakyClient(), max_attempts=3)
        self.assertEqual(len(calls), 2)
        self.assertIn("_retry_feedback", calls[1])
        self.assertIn("face_cues", plan)

    def test_end_to_end_live_pipeline_runs_without_prompts_and_writes_status_txt(self):
        if not DEFAULT_LOCAL_SDK.is_dir():
            self.skipTest("Local HAL SDK directory not present")
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "live-run-01"
            creation = work_dir / "creation"
            audio_dir = work_dir / "audio"
            program_out = Path(tmp) / "programs" / "live-run-01"
            creation.mkdir(parents=True)
            audio_dir.mkdir(parents=True)

            poem_path = creation / "poem.json"
            poem_path.write_text(
                json.dumps({"title": "山晓独行", "lines": ["出门犹怯露", "窄径入清晨", "溪声忽到耳"]}, ensure_ascii=False),
                encoding="utf-8",
            )
            _make_wav(audio_dir / "robot_16k.wav", seconds=30.0)
            (audio_dir / "face_timeline.json").write_text(
                json.dumps({
                    "audio": "robot_16k.wav",
                    "duration": 30.0,
                    "onsets": [2.0, 10.0, 18.0],
                    "lines": ["出门犹怯露", "窄径入清晨", "溪声忽到耳"],
                    "line_end": 24.0,
                    "cues": [],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            class StubClient:
                model = "stub-flash"

                def complete(self, system, user, **kwargs):
                    payload = json.loads(user)
                    presets = payload.get("preset_names") or ["neutral", "happy"]
                    return {"content": json.dumps(_valid_body_plan(30.0, presets), ensure_ascii=False), "usage": {"total_tokens": 123}}

            res = run_live_pipeline(
                work_dir=work_dir,
                program_out=program_out,
                mode="simulate",
                fast_simulate=True,
                telemetry=work_dir / "telemetry.jsonl",
                client_factory=StubClient,
            )
            self.assertEqual(res["status"], "completed")
            status_path = work_dir / "status.txt"
            self.assertTrue(status_path.is_file())
            status_text = status_path.read_text(encoding="utf-8")
            self.assertIn("status: completed", status_text)
            self.assertIn("poem_title: 山晓独行", status_text)
            self.assertIn("execution_status: dispatched", status_text)
            self.assertTrue((program_out / "program_manifest.json").is_file())
            self.assertTrue(Path(res["preview_html"]).is_file())

            # Second run without overwrite reuses verified program without calling client_factory again.
            def fail_factory():
                raise AssertionError("should not call API when verified program already exists")

            res2 = run_live_pipeline(
                work_dir=work_dir,
                program_out=program_out,
                mode="build-only",
                client_factory=fail_factory,
            )
            self.assertEqual(res2["status"], "completed")

    def test_pipeline_writes_failed_status_txt_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "live-fail"
            with self.assertRaises(FileNotFoundError):
                run_live_pipeline(work_dir=work_dir, mode="build-only")
            text = (work_dir / "status.txt").read_text(encoding="utf-8")
            self.assertIn("status: failed", text)
            self.assertIn("FileNotFoundError", text)

    def test_topic_from_scratch_creates_gushi_poem_json(self):
        from performance.live_pipeline import _create_poem_from_topic

        class StubPoemClient:
            def complete(self, system, user, **kwargs):
                return {
                    "content": json.dumps({
                        "poem": {
                            "title": "雪霁过旧街",
                            "lines": [
                                "宿雪明檐瓦", "寒风净石阶", "早烟生旧肆", "孤影入深街",
                                "竹折声犹静", "梅开色渐佳", "忽闻钟磬远", "步履自舒怀",
                            ],
                        }
                    }, ensure_ascii=False)
                }

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "creation" / "poem.json"
            created = _create_poem_from_topic(
                topic="冬日雪后独自穿过老街",
                genre="gushi",
                max_lines=8,
                extra_requirements="",
                aesthetic=False,
                out_path=out,
                client=StubPoemClient(),
            )
            data = json.loads(created.read_text(encoding="utf-8"))
            self.assertEqual(data["title"], "雪霁过旧街")
            self.assertEqual(len(data["lines"]), 8)

    def test_sanitize_clamps_excess_amplitude_and_velocity(self):
        over_speed = _valid_body_plan(30.0)
        # Exceed both ±0.05 amplitude and 0.2/s velocity on left_4
        over_speed["body_program"]["clips"][0]["prepare"]["left_4"] = 0.58
        over_speed["body_program"]["clips"][0]["peak"]["left_4"] = 0.42
        over_speed["body_program"]["clips"][0]["stroke_s"] = 0.5

        class OverClient:
            def complete(self, system, user, **kwargs):
                return {"content": json.dumps(over_speed, ensure_ascii=False)}

        profile = {
            "id": "test-safe-profile",
            "channels": BODY_CHANNELS,
            "neutral": [0.5] * 10,
            "limits": [[0.35, 0.65]] * 10,
            "max_velocity_per_s": 0.2,
            "reviewed_for_hardware": False,
            "actions": {},
        }
        context = {
            "title": "渔火满江",
            "duration_s": 30.0,
            "anchors": {
                "program.start": 0.0, "line.1.start": 2.0, "line.2.start": 10.0,
                "line.3.start": 18.0, "poem.end": 26.0, "audio.end": 30.0,
            },
            "body_profile": profile,
            "preset_names": ["neutral", "happy"],
            "existing_face_timeline": {"duration": 30.0, "lines": ["一", "二", "三"], "onsets": [2.0, 10.0, 18.0], "cues": []},
            "body_required": True,
        }
        # Strict mode rejects it
        with self.assertRaisesRegex(ValueError, "velocity"):
            propose_plan(context, OverClient(), max_attempts=1, sanitize=False)
        # Sanitize mode deterministically clamps into safe kinematic bounds and passes strict validation
        sanitized = propose_plan(context, OverClient(), max_attempts=1, sanitize=True)
        self.assertEqual(len(sanitized["body_program"]["clips"]), 3)
        self.assertEqual(len(sanitized["face_cues"]), 2)

    def test_native_motion_transport_drives_head_control_face_and_interpolated_body(self):
        from performance.robot_connection import RobotConnection, environment_script

        class FakeNativeTransport(DryRunTransport):
            is_live = True
            uses_native_motion = True

            def __init__(self):
                super().__init__()
                self.head_controls = []
                self.face_frames = []
                self.body_frames = []

            def set_head_control(self, active: bool):
                self.head_controls.append(active)
                return {"success": True, "activate_control": str(active)}

            def publish_face(self, positions):
                self.face_frames.append(list(positions))

            def publish_body_frame(self, positions):
                self.body_frames.append(list(positions))

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "audio.wav"
            digest = _make_wav(wav_path, seconds=1.0)
            program = {
                "title": "native-live",
                "duration_s": 1.0,
                "fps": 30,
                "hardware": {"reviewed_for_hardware": False},
                "audio": {"path": str(wav_path), "sample_rate": 16000, "pcm_sha256": digest, "duration_s": 1.0},
                "face": {"frames": [
                    {"t": 0.0, "positions": [0.5] * 32},
                    {"t": 0.3, "positions": [0.55] * 32},
                    {"t": 0.6, "positions": [0.52] * 32},
                ]},
                "body": {
                    "channels": BODY_CHANNELS,
                    "neck_owner": "body",
                    "profile": {"reviewed_for_hardware": False, "neutral": [0.5] * 10},
                    "events": [{
                        "t": 0.2, "kind": "pose",
                        "positions": [0.54, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
                        "duration_s": 0.4, "action_id": "pose-1", "smooth_step": 40, "step_gap_ms": 10,
                    }],
                },
            }
            for f in program["face"]["frames"]:
                f["positions"][26:29] = [0.5, 0.5, 0.5]

            tx = FakeNativeTransport()
            res = play_program(program, tx, realtime=False, allow_unreviewed_safe=True)
            self.assertEqual(res["status"], "dispatched")
            self.assertEqual(res["transport"], "native_ros2")
            self.assertEqual(tx.head_controls, [False, True])
            self.assertEqual(len(tx.face_frames), 3)
            self.assertEqual(len(tx.body_frames), 3)
            # At t=0.6 (end of 0.4s pose starting at 0.2s), left_1 reaches 0.54
            self.assertAlmostEqual(tx.body_frames[-1][0], 0.54, places=4)

        script = environment_script(
            RobotConnection("192.168.65.123", dds_profile="/data/program/b1/environment/fastdds_eth1.xml"),
            "0123456789abcdef01234567",
            ["play", "--program", "package", "--transport", "auto"],
        )
        self.assertIn("/data/program/em/ros2/install/local_setup.bash", script)
        self.assertIn("head_msgs", script)
        self.assertIn("--transport auto", script)

        # Verify NativeRosHalTransport.preflight() succeeds even when legacy gateway lacks face_command_forwarder
        from types import SimpleNamespace
        from performance.robot_runtime import NativeRosHalTransport
        ntx = object.__new__(NativeRosHalTransport)
        ntx.events = []
        ntx.node = SimpleNamespace(
            get_node_names=lambda: ["hal_unified_gateway", "head_node"],
            get_publishers_info_by_topic=lambda topic: [],
        )
        sub_pub = SimpleNamespace(get_subscription_count=lambda: 1)
        ntx.publisher = sub_pub
        ntx.head_control_pub = sub_pub
        ntx.face_pub = sub_pub
        ntx.body_pub = sub_pub
        ntx.call = lambda *a, **kw: {"str_results": []}
        import time as _time
        ntx.poll = lambda timeout=0.0: ntx.events.append({"msg_type": "head_status", "received_at": _time.monotonic()})
        pf = ntx.preflight(timeout=0.2)
        self.assertTrue(pf["ready"])
        self.assertEqual(pf["transport"], "native_ros2")
        self.assertFalse(pf["face_command_forwarder"])

    def test_voice_engine_auto_prefers_xiamu_and_falls_back_to_sapi(self):
        from unittest.mock import patch
        from performance.live_pipeline import _ensure_audio

        with tempfile.TemporaryDirectory() as tmp:
            out_ready = Path(tmp) / "ready"
            out_ready.mkdir()
            def fake_run(cmd, **kwargs):
                out_dir = Path(cmd[cmd.index("--out") + 1])
                (out_dir / "robot_16k.wav").touch()
                (out_dir / "face_timeline.json").write_text("{}", encoding="utf-8")
            with patch("performance.live_pipeline._check_native_voice_ready", return_value={"ready": True, "missing": []}), \
                 patch("performance.live_pipeline.subprocess.run", side_effect=fake_run) as run:
                _, _, label = _ensure_audio(out_ready / "poem.json", out_ready, voice_engine="auto")
            self.assertEqual(Path(run.call_args.args[0][1]).name, "produce_program_audio.py")
            self.assertIn("xiamu-poetry", label)

            out_fallback = Path(tmp) / "fallback"
            out_fallback.mkdir()
            with patch("performance.live_pipeline._check_native_voice_ready", return_value={"ready": False, "missing": ["weights"]}), \
                 patch("performance.live_pipeline.subprocess.run", side_effect=fake_run) as run:
                _, _, label = _ensure_audio(out_fallback / "poem.json", out_fallback, voice_engine="auto")
            self.assertEqual(Path(run.call_args.args[0][1]).name, "produce_sapi_program.py")
            self.assertIn("fallback", label)


if __name__ == "__main__":
    unittest.main()
