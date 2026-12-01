import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import wave
from types import SimpleNamespace

from performance.robot_runtime import BODY_CHANNELS, DryRunTransport, RosHalTransport, TelemetryJournal, play_program, validate_runtime_program


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Transport(DryRunTransport):
    def __init__(self, clock):
        super().__init__()
        self.clock = clock
        self.timed = []
        self.reject_disable = False
        self.fail_frame = False
        self.reject_restore = False
        self.flushed = False

    def flush(self, timeout=.5):
        self.flushed = True

    def call(self, cmd, **kwargs):
        super().call(cmd, **kwargs)
        if cmd == "head_command":
            last = kwargs["str_args"][-1]
            if last == "False" and self.reject_disable:
                return {"success": False}
            if last == "True" and self.reject_restore:
                return {"success": False}
        return {"success": True}

    def publish(self, payload):
        if payload["msg_type"] == "servo_command" and self.fail_frame:
            raise RuntimeError("failed face publish")
        self.timed.append((self.clock(), copy.deepcopy(payload)))
        super().publish(payload)


class RobotRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "audio.wav"
        pcm = b"\1\0" * 16000
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
        self.program = {"title": "test", "duration_s": 1.0, "fps": 30,
                        "audio": {"path": str(path), "sample_rate": 16000,
                                  "pcm_sha256": hashlib.sha256(pcm).hexdigest(), "duration_s": 1},
                        "face": {"frames": [{"t": 0, "positions": [.5] * 32},
                                            {"t": .5, "positions": [.6] * 32}]},
                        "body": {"channels": BODY_CHANNELS, "neck_owner": "face", "profile": {},
                                 "events": [{"t": .2, "kind": "pose", "positions": [.5] * 10,
                                             "duration_s": .2, "action_id": "pose-1", "smooth_step": 20, "step_gap_ms": 10}]}}
        self.clock = Clock()
        self.tx = Transport(self.clock)

    def play(self, **kw):
        return play_program(self.program, self.tx, clock=self.clock, sleep=self.clock.sleep, **kw)

    def test_sdk_audio_protocol_timing_and_exact_pcm(self):
        result = self.play()
        audio = [(t, m) for t, m in self.tx.timed if m["msg_type"] == "audio_play"]
        self.assertEqual(result["status"], "dispatched")
        self.assertEqual(audio[0][1]["play_state"], 1)
        self.assertEqual(len(audio[0][1]["audio_bytes"]), 3200)
        self.assertEqual(audio[-1][1]["play_state"], 3)
        processing = [(t, m) for t, m in audio if m["play_state"] == 2]
        self.assertEqual(b"".join(bytes(m["audio_bytes"]) for _, m in processing), b"\1\0" * 16000)
        self.assertGreaterEqual(audio[-1][0], processing[0][0] + 1.3 - 1e-6)
        self.assertEqual(len({m["session_id"] for _, m in audio}), 1)
        self.assertFalse(result["physical_execution_verified"])
        self.assertTrue(self.tx.flushed)
        body = next(m for _, m in self.tx.timed if m["msg_type"] == "servo_action")
        self.assertEqual(body["str_args"], [result["session_id"] + ":pose-1", ""])
        self.assertEqual(body["int_args"], [1, 20, 10])
        self.assertEqual([k[1]["str_args"][-1] for k in self.tx.calls if k[0] == "head_command"], ["False", "True"])

    def test_face_failure_interrupts_audio_stops_body_restores_head(self):
        self.tx.fail_frame = True
        result = self.play()
        self.assertEqual(result["status"], "failed")
        states = [m["play_state"] for m in self.tx.messages if m["msg_type"] == "audio_play"]
        self.assertIn(4, states)
        self.assertNotIn(3, states)
        self.assertFalse(any(c == "servo_action" for c, kw in self.tx.calls))
        self.assertEqual(self.tx.calls[-1][1]["str_args"][-1], "True")

    def test_disable_rejection_still_restores_and_sends_no_audio(self):
        self.tx.reject_disable = True
        result = self.play()
        self.assertEqual(result["status"], "failed")
        self.assertFalse(self.tx.messages)
        self.assertEqual(self.tx.calls[-1][1]["str_args"][-1], "True")

    def test_restore_rejection_is_failure(self):
        self.tx.reject_restore = True
        result = self.play()
        self.assertEqual(result["status"], "failed")
        self.assertIn("head restore", result["cleanup_errors"][0])

    def test_stop_during_playback_interrupts_and_does_not_finish(self):
        result = self.play(stop_requested=lambda: self.clock() >= .4)
        self.assertEqual(result["status"], "stopped")
        self.assertTrue(any(m.get("play_state") == 4 for m in self.tx.messages))
        self.assertFalse(any(m.get("play_state") == 3 for m in self.tx.messages))
        self.assertLess(self.clock(), .43)

    def test_hash_mismatch_is_rejected_before_device_calls(self):
        self.program["audio"]["pcm_sha256"] = "bad"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.play()
        self.assertFalse(self.tx.calls)
        self.assertFalse(self.tx.messages)

    def test_live_requires_profile_review_and_native_action_availability(self):
        self.tx.is_live = True
        self.program["hardware"] = {"reviewed_for_hardware": True}
        with self.assertRaisesRegex(ValueError, "calibrated"):
            self.play()
        self.program["body"]["profile"]["reviewed_for_hardware"] = True
        self.program["body"]["neck_owner"] = "body"
        for f in self.program["face"]["frames"]:
            f["positions"][26:29] = [.5] * 3
        self.program["body"]["events"] = [{"t": 0, "kind": "action", "duration_s": .4,
                                          "action_id": "named", "action_name": "not-on-device"}]
        with self.assertRaisesRegex(ValueError, "not present"):
            self.play()

    def test_live_missing_servo_end_is_not_reported_as_confirmed(self):
        self.tx.is_live = True
        self.program["hardware"] = {"reviewed_for_hardware": True}
        self.program["body"]["profile"]["reviewed_for_hardware"] = True
        self.program["body"]["neck_owner"] = "body"
        for f in self.program["face"]["frames"]:
            f["positions"][26:29] = [.5] * 3
        original = self.tx.publish
        def publish(payload):
            original(payload)
            self.tx.servo_states.clear()
        self.tx.publish = publish
        result = self.play()
        self.assertEqual(result["status"], "dispatched_unconfirmed")
        self.assertEqual(result["unconfirmed_body_actions"], ["pose-1"])
        self.assertTrue(any(c == "servo_action" and kw["int_args"] == [2] for c, kw in self.tx.calls))

    def test_body_owner_suppresses_face_neck(self):
        self.program["body"]["neck_owner"] = "body"
        for f in self.program["face"]["frames"]:
            f["positions"][26:29] = [.45, .46, .47]
        self.play()
        frames = [m for m in self.tx.messages if m["msg_type"] == "servo_command"]
        self.assertTrue(all(m["positions"][26:29] == [.45, .46, .47] for m in frames))

    def test_runtime_rejects_overlapping_body_events_and_nonfinite_frames(self):
        self.program["body"]["events"].append({"t": .3, "kind": "pose", "positions": [.5] * 10,
                                                "duration_s": .2, "action_id": "overlap"})
        with self.assertRaisesRegex(ValueError, "interval"):
            validate_runtime_program(self.program)
        self.program["body"]["events"].pop()
        self.program["face"]["frames"][0]["positions"][0] = float("nan")
        with self.assertRaisesRegex(ValueError, "position"):
            validate_runtime_program(self.program)

    def test_stop_after_body_dispatch_sends_stop(self):
        result = self.play(stop_requested=lambda: self.clock() >= .4)
        self.assertEqual(result["status"], "stopped")
        self.assertTrue(any(c == "servo_action" and kw["int_args"] == [2] for c, kw in self.tx.calls))

    def test_live_requires_reviewed_head_mapping(self):
        self.tx.is_live = True
        with self.assertRaisesRegex(ValueError, "head-channel"):
            self.play()
        self.assertFalse(self.tx.calls)

    def test_rejects_tampered_interpolation_duration(self):
        self.program["body"]["events"][0]["smooth_step"] = 1000
        with self.assertRaisesRegex(ValueError, "interpolation duration"):
            self.play()
        self.assertFalse(self.tx.calls)

    def test_body_timestamps_are_not_quantized_to_face_fps(self):
        self.program["body"]["events"] = [
            {"t": .015, "kind": "pose", "positions": [.5] * 10, "duration_s": .02,
             "action_id": "a", "smooth_step": 2, "step_gap_ms": 10},
            {"t": .045, "kind": "pose", "positions": [.51] * 10, "duration_s": .02,
             "action_id": "b", "smooth_step": 2, "step_gap_ms": 10}]
        self.play()
        origin = next(t for t, m in self.tx.timed if m.get("play_state") == 2)
        actual = [t - origin for t, m in self.tx.timed if m["msg_type"] == "servo_action"]
        self.assertAlmostEqual(actual[0], .015)
        self.assertAlmostEqual(actual[1], .045)

    def test_preflight_recognizes_documented_real_gateway_node(self):
        tx = object.__new__(RosHalTransport)
        tx.events = []
        tx.node = SimpleNamespace(get_node_names=lambda: ["hal_unified_gateway_node", "head_node"],
                                 get_publishers_info_by_topic=lambda _: [SimpleNamespace(node_name='hal_unified_gateway_node')])
        tx.publisher = SimpleNamespace(get_subscription_count=lambda: 1)
        tx.call = lambda *a, **kw: {"str_results": []}
        import time
        tx.poll = lambda timeout: tx.events.append({"msg_type": "head_status", "received_at": time.monotonic()})
        self.assertTrue(tx.preflight()["ready"])
        # The connected robot's live graph uses this shorter deployed name.
        tx.node.get_node_names = lambda: ["hal_unified_gateway", "head_node"]
        self.assertTrue(tx.preflight()["ready"])
        tx.node.get_publishers_info_by_topic = lambda _: []
        legacy = tx.preflight()
        self.assertFalse(legacy['ready'])
        self.assertFalse(legacy['face_command_forwarder'])
        self.assertIn('servo_command forwarder', legacy['reason'])
        tx.node.get_node_names = lambda: ["hal_unified_gateway_node", "face_simulator"]
        self.assertFalse(tx.preflight()["ready"])

    def test_servo_failure_filter_ignores_unrelated_and_old_sessions(self):
        tx = object.__new__(RosHalTransport)
        tx.node = None
        tx.rclpy = SimpleNamespace(spin_once=lambda *a, **kw: None)
        tx.servo_states = {"previous-session:pose-1": 5, "unrelated": 5}
        tx.watched_action_ids = {"current-session:pose-1"}
        tx.poll()
        tx.servo_states["current-session:pose-1"] = 5
        with self.assertRaisesRegex(RuntimeError, "current-session"):
            tx.poll()

    def test_stale_end_does_not_confirm_new_dispatch(self):
        self.tx.is_live = True
        self.program["hardware"] = {"reviewed_for_hardware": True}
        self.program["body"]["profile"]["reviewed_for_hardware"] = True
        self.program["body"]["neck_owner"] = "body"
        for f in self.program["face"]["frames"]:
            f["positions"][26:29] = [.5] * 3
        self.tx.servo_states["previous-session:pose-1"] = 4
        original = self.tx.publish
        def publish(payload):
            original(payload)
            if payload["msg_type"] == "servo_action":
                self.tx.servo_states.pop(payload["str_args"][0], None)
        self.tx.publish = publish
        result = self.play()
        self.assertEqual(result["status"], "dispatched_unconfirmed")
        self.assertEqual(result["unconfirmed_body_actions"], ["pose-1"])
        self.assertNotIn("previous-session:pose-1", self.tx.watched_action_ids)

    def test_broken_logging_does_not_skip_cleanup_or_lose_return_report(self):
        def fail_emit(event):
            raise BrokenPipeError("SSH disconnected")
        result = self.play(emit=fail_emit)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["logging_error"], "SSH disconnected")
        self.assertTrue(any(m.get("play_state") == 4 for m in self.tx.messages))
        self.assertTrue(self.tx.flushed)
        self.assertEqual(self.tx.calls[-1][1]["str_args"][-1], "True")

    def test_live_body_must_match_fixed_face_neck_even_with_body_ownership(self):
        self.tx.is_live = True
        self.program["hardware"] = {"reviewed_for_hardware": True}
        self.program["body"]["profile"]["reviewed_for_hardware"] = True
        self.program["body"]["neck_owner"] = "body"
        for frame in self.program["face"]["frames"]:
            frame["positions"][26:29] = [.5] * 3
        self.program["body"]["events"][0]["positions"][4] = .6
        with self.assertRaisesRegex(ValueError, "neck yaw conflicts"):
            self.play()
        self.assertFalse(self.tx.calls)

    def test_live_named_action_must_be_neck_safe(self):
        self.tx.is_live = True
        self.tx.preflight = lambda: {"ready": True, "actions": ["wave"]}
        self.program["hardware"] = {"reviewed_for_hardware": True}
        self.program["body"]["profile"]["reviewed_for_hardware"] = True
        self.program["body"]["neck_owner"] = "body"
        for frame in self.program["face"]["frames"]:
            frame["positions"][26:29] = [.5] * 3
        self.program["body"]["events"] = [{"t": .1, "kind": "action", "duration_s": .5,
                                           "action_id": "wave", "action_name": "wave"}]
        with self.assertRaisesRegex(ValueError, "neck_safe"):
            self.play()
        self.assertFalse(self.tx.calls)

    def test_progress_identifies_program_and_session_and_separates_targets(self):
        folder = Path(self.tmp.name)
        manifest = folder / 'program_manifest.json'
        manifest.write_text('{"title":"test"}', encoding='utf-8')
        self.program['directory'] = str(folder)
        events = []
        result = self.play(emit=events.append)
        identity = hashlib.sha256(manifest.read_bytes()).hexdigest()
        for event in events:
            self.assertEqual(event['schema'], 'vf-runtime-event-1')
            self.assertEqual(event['program_id'], identity)
            self.assertEqual(event['session_id'], result['session_id'])
            self.assertEqual(event['mode'], 'dry_run')
            self.assertTrue(event['time_utc'].endswith('Z'))
            self.assertFalse(event['physical_execution_verified'])
        progress = next(e for e in events if e['event'] == 'progress')
        self.assertIn('face_positions', progress['targets'])
        self.assertFalse(progress['target_positions_are_measured'])
        self.assertEqual(events[-1]['event'], 'finished')
        self.assertEqual(events[-1]['elapsed_s'], 1.0)

    def test_journal_appends_valid_jsonl_visible_immediately(self):
        path = Path(self.tmp.name) / 'events.jsonl'
        journal = TelemetryJournal(path)
        journal.append({'event': 'started', 'session_id': 'one'})
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['event'], 'started')
        journal.append({'event': 'finished', 'session_id': 'one'})
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertIn('received_utc', rows[-1])


if __name__ == "__main__":
    unittest.main()
