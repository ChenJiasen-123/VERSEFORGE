"""Robot-local HAL player. ROS2 is imported only for a real connection.

The software clock schedules PCM and the already compiled tracks. It does not
claim a DAC start acknowledgment or independently verified physical motion.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4
import wave


CMD_TOPIC = "/hal/unified/cmd"
EVENT_TOPIC = "/hal/unified/event"
CALL_SERVICE = "/hal/unified/call"
AUTONOMOUS_HEAD_MODE = "autonomous_mouth_v1"
MOUTH_CHANNEL_INDICES = (12, 13, 14, 15, 16, 17, 18, 19, 21, 23, 24, 25)
BODY_WITHOUT_NECK = (0, 1, 2, 3, 5, 6, 7, 8, 9)

BODY_CHANNELS = ["left_1", "left_2", "left_3", "left_4", "neck_yaw", "waist",
                 "right_1", "right_2", "right_3", "right_4"]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def program_identity(program):
    if program and program.get("directory"):
        manifest = Path(program["directory"]) / "program_manifest.json"
        if manifest.is_file():
            return hashlib.sha256(manifest.read_bytes()).hexdigest()
    return ""


class TelemetryJournal:
    """One complete UTF-8 JSONL append per event, visible to local readers now."""

    def __init__(self, path):
        self.path = Path(path)

    def append(self, event):
        row = dict(event)
        row.setdefault("received_utc", utc_now())
        line = (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # A single O_APPEND write prevents overlapping seeks across local senders.
        fd = os.open(str(self.path), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            if os.write(fd, line) != len(line):
                raise OSError("partial telemetry journal write")
        finally:
            os.close(fd)
        return row


def _finite(value, label, minimum=0.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
        raise ValueError(f"invalid {label}")
    return float(value)


def _positions(values, size):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError(f"expected {size} normalized channels")
    if any(_finite(v, "position") > 1 for v in values):
        raise ValueError("normalized position exceeds 1")
    return list(values)


def read_pcm(path):
    with wave.open(str(path), "rb") as wav:
        rate, channels, width, frames = wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()
        if rate not in (16000, 24000) or channels != 1 or width != 2 or wav.getcomptype() != "NONE":
            raise ValueError("HAL audio requires 16/24kHz mono 16-bit PCM WAV")
        if not 0 < frames <= 180 * rate:
            raise ValueError("audio must be between 0 and 180 seconds")
        pcm = wav.readframes(frames)
        if len(pcm) != frames * 2:
            raise ValueError("truncated PCM WAV")
    return pcm, rate, frames / rate


def validate_runtime_program(program):
    duration = _finite(program["duration_s"], "program duration", .001)
    audio = program["audio"]
    pcm, rate, audio_duration = read_pcm(audio["path"])
    if hashlib.sha256(pcm).hexdigest() != audio["pcm_sha256"]:
        raise ValueError("audio PCM hash mismatch")
    if rate != audio["sample_rate"] or abs(audio_duration - duration) > .05:
        raise ValueError("audio duration/rate does not match program")
    _finite(program["fps"], "fps", 1)
    if program["fps"] > 60:
        raise ValueError("fps exceeds 60")
    frames = program.get("face", {}).get("frames", [])
    previous = -1.0
    for frame in frames:
        stamp = _finite(frame["t"], "face timestamp")
        if stamp <= previous or stamp > duration + .001:
            raise ValueError("face frame timestamps must increase within duration")
        previous = stamp
        _positions(frame["positions"], 32)
    body = program.get("body") or {"events": []}
    head_offsets = body.get("head_offsets")
    if head_offsets:
        from .form_catalog import validate_head_events
        validate_head_events(head_offsets, duration)
    if body.get("events") and body.get("neck_owner") == "body" and frames and not head_offsets:
        neck = frames[0]["positions"][26:29]
        if any(frame["positions"][26:29] != neck for frame in frames):
            raise ValueError("face neck channels must be fixed when body owns neck")
    if body.get("events") and body.get("neck_owner") == "body" and frames and head_offsets:
        if any(frame["positions"][28] != frames[0]["positions"][28] for frame in frames):
            raise ValueError("head-offset programs must keep face neck_yaw fixed")
        neutral = (body.get("profile", {}).get("neutral") or [.5] * 10)
        if abs(frames[0]["positions"][28] - neutral[4]) > 1e-6:
            raise ValueError("frozen face neck_yaw differs from body neutral")
    if body.get("events") and body.get("channels") != BODY_CHANNELS:
        raise ValueError("body channel order differs from SDK body10")
    previous = -1.0
    ids = set()
    profile = body.get("profile", {})
    previous_positions = profile.get("neutral", [.5] * 10)
    for event in body.get("events", []):
        stamp = _finite(event["t"], "body timestamp")
        length = _finite(event["duration_s"], "body duration", .001)
        if stamp < previous or stamp + length > duration + .001:
            raise ValueError("invalid body event interval")
        previous = stamp + length
        identity = event["action_id"]
        if not isinstance(identity, str) or not identity or identity in ids:
            raise ValueError("body action IDs must be unique")
        ids.add(identity)
        if event["kind"] == "pose":
            _positions(event["positions"], 10)
            if head_offsets and not bool(profile.get("reviewed_for_hardware", False)):
                neutral = profile.get("neutral") or [.5] * 10
                if abs(event["positions"][4] - neutral[4]) > 1e-6:
                    raise ValueError("head-offset programs must keep body neck_yaw neutral")
            gap = event.get("step_gap_ms", 20)
            if type(gap) is not int or not 1 <= gap <= 1000:
                raise ValueError("invalid body interpolation parameters")
            steps = event.get("smooth_step", max(1, int(round(length * 1000 / gap))))
            if type(steps) is not int or not 1 <= steps <= 100000:
                raise ValueError("invalid body interpolation parameters")
            actual_duration = gap * steps / 1000
            if actual_duration > length + .001 or actual_duration < .02:
                raise ValueError("body interpolation duration differs from checked event")
            if "limits" in profile:
                for value, (low, high) in zip(event["positions"], profile["limits"]):
                    if not low <= value <= high:
                        raise ValueError("body pose exceeds hardware limit")
            if "max_velocity_per_s" in profile:
                limits = profile["max_velocity_per_s"]
                limits = limits if isinstance(limits, list) else [limits] * 10
                if previous_positions is None:
                    raise ValueError("body transition starts from unknown named-action pose")
                if any(abs(new - old) / actual_duration > maximum + 1e-8
                       for new, old, maximum in zip(event["positions"], previous_positions, limits)):
                    raise ValueError("body transition exceeds hardware velocity")
            previous_positions = event["positions"]
        elif event["kind"] == "action":
            if not isinstance(event.get("action_name"), str) or not event["action_name"].strip():
                raise ValueError("empty SDK action name")
            previous_positions = profile.get("actions", {}).get(event["action_name"], {}).get("final_positions")
        else:
            raise ValueError("unknown body event kind")
    return pcm, rate, audio_duration


class RosHalTransport:
    """Thin mapping to the supplied SDK's HalUnifiedMsg and HalUnifiedCall."""

    is_live = True

    def __init__(self, *, domain_id=100, dds_profile=None):
        if type(domain_id) is not int or not 0 <= domain_id <= 232:
            raise ValueError("ROS domain ID must be in 0..232")
        os.environ["ROS_DOMAIN_ID"] = str(domain_id)
        os.environ["ROS_LOCALHOST_ONLY"] = "0"
        if dds_profile:
            profile = Path(dds_profile).resolve(strict=True)
            os.environ["FASTRTPS_DEFAULT_PROFILES_FILE"] = str(profile)
        try:
            import rclpy
            from hal_interfaces.msg import HalUnifiedMsg
            from hal_interfaces.srv import HalUnifiedCall
        except ImportError as error:
            raise RuntimeError("ROS2 Humble / hal_interfaces unavailable; source ROS2 and SDK ros2_install/local_setup.bash") from error
        self.rclpy, self.message_type, self.service_type = rclpy, HalUnifiedMsg, HalUnifiedCall
        self.owns_context = not rclpy.ok()
        if self.owns_context:
            rclpy.init(args=[])
        self.node = rclpy.create_node("verseforge_player_" + uuid4().hex[:8])
        self.publisher = self.node.create_publisher(HalUnifiedMsg, CMD_TOPIC, 50)
        self.client = self.node.create_client(HalUnifiedCall, CALL_SERVICE)
        self.events = []
        self.servo_states = {}
        self.watched_action_ids = set()
        self.feedback_sink = None
        self.node.create_subscription(HalUnifiedMsg, EVENT_TOPIC, self._event, 100)

    def _event(self, message):
        item = {"msg_type": message.msg_type, "received_at": time.monotonic()}
        if message.msg_type == "servo_status":
            item.update(action_id=message.action_id, status=int(message.status))
            self.servo_states[message.action_id] = int(message.status)
        if message.msg_type == "head_status":
            item.update(state=message.head_current_state, speaking=bool(message.head_is_speaking))
        self.events.append(item)
        self.events = self.events[-200:]
        if self.feedback_sink and message.msg_type in ("head_status", "servo_status", "heartbeat"):
            feedback = {k: v for k, v in item.items() if k != "received_at"}
            if message.msg_type == "heartbeat":
                feedback["node_name"] = message.node_name
            self.feedback_sink({"event": "hal_feedback", "feedback_kind": "ros_event",
                                "feedback": feedback, "feedback_is_measured_pose": False})

    def poll(self, timeout=0.0):
        self.rclpy.spin_once(self.node, timeout_sec=timeout)
        failed = [identity for identity, state in self.servo_states.items()
                  if identity in self.watched_action_ids and state == 5]
        if failed:
            raise RuntimeError("HAL servo_status FAIL: " + ", ".join(failed))

    def publish(self, payload):
        message = self.message_type()
        for key, value in payload.items():
            setattr(message, key, value)
        message.stamp_ms = int(time.time() * 1000)
        self.publisher.publish(message)

    def flush(self, timeout=.5):
        """Wait for DDS delivery acknowledgments, never a physical-motion claim."""
        wait_for_acks = getattr(self.publisher, "wait_for_all_acked", None)
        if wait_for_acks:
            from rclpy.duration import Duration
            if not wait_for_acks(Duration(seconds=timeout)):
                raise RuntimeError("HAL reliable publish acknowledgment timed out")
        else:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                self.rclpy.spin_once(self.node, timeout_sec=.02)

    def call(self, cmd, *, int_args=(), str_args=(), float_args=(), timeout=5.0):
        if not self.client.wait_for_service(timeout_sec=timeout):
            raise RuntimeError("HAL unified service unavailable")
        request = self.service_type.Request()
        request.cmd = cmd
        request.int_args, request.str_args, request.float_args = list(int_args), list(str_args), list(float_args)
        future = self.client.call_async(request)
        self.rclpy.spin_until_future_complete(self.node, future, timeout_sec=timeout)
        if not future.done():
            self.client.remove_pending_request(future)
            raise RuntimeError(f"HAL {cmd} service timeout")
        result = future.result()
        if result is None or not result.success:
            raise RuntimeError(f"HAL {cmd} rejected: {getattr(result, 'message', 'no response')}")
        receipt = {"success": True, "message": result.message,
                   "int_results": list(result.int_results), "str_results": list(result.str_results)}
        if getattr(self, "feedback_sink", None):
            self.feedback_sink({"event": "hal_feedback", "feedback_kind": "service_receipt",
                                "command": cmd, "feedback": receipt, "feedback_is_measured_pose": False})
        return receipt

    def preflight(self, timeout=5.0):
        since = time.monotonic()
        actions = self.call("get_action_list", timeout=timeout)["str_results"]
        expressions = self.call("get_expression_list", timeout=timeout)["str_results"]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.poll(.05)
            fresh_head = any(e["msg_type"] == "head_status" and e["received_at"] >= since for e in self.events)
            if fresh_head and self.publisher.get_subscription_count():
                break
        nodes = self.node.get_node_names()
        gateway = any(name in ("hal_unified_gateway_node", "hal_unified_gateway") or "hal_gateway" in name for name in nodes)
        simulator = any("simulator" in name.lower() or "mock" in name.lower() for name in nodes)
        fresh = sorted({e["msg_type"] for e in self.events if e["received_at"] >= since})
        subscribers = self.publisher.get_subscription_count()
        # Legacy gateways can play audio while silently ignoring servo_command.
        forwarders = self.node.get_publishers_info_by_topic('/head_node/servo_command')
        face_forwarder = any('hal_gateway' in info.node_name or 'hal_unified_gateway' in info.node_name
                             for info in forwarders)
        ready = gateway and not simulator and subscribers > 0 and "head_status" in fresh and face_forwarder
        return {"ready": ready, "mode": "live_ros2", "gateway_discovered": gateway,
                "simulator_discovered": simulator, "command_subscribers": subscribers,
                "face_command_forwarder": face_forwarder,
                "fresh_event_types": fresh, "actions": actions, "expressions": expressions,
                "physical_execution_verified": False,
                "reason": "ready for command dispatch" if ready else (
                    "gateway has no servo_command forwarder; use the verified native comparison transport or upgrade gateway"
                    if gateway and not face_forwarder else
                    "need real HAL gateway, command subscriber, and fresh head_status; isolated simulator is not a robot")}

    def close(self):
        self.node.destroy_node()
        if self.owns_context and self.rclpy.ok():
            self.rclpy.shutdown()


class NativeRosHalTransport(RosHalTransport):
    """Native ROS2 head/body publishers + HAL gateway audio.

    On robots whose deployed hal_unified_gateway drops servo_command and
    head_command.activate_control (and does not forward normals to /body_action),
    this transport publishes directly to /head_node/head_command,
    /head_node/servo_command, and /body_action while keeping HAL audio_play.
    """

    uses_native_motion = True

    def __init__(self, *, domain_id=100, dds_profile=None):
        try:
            from head_msgs.msg import HeadControl, ServoControl
            from em_msgs.msg import MotorAction
        except ImportError as error:
            raise RuntimeError(
                "Native robot motion requires head_msgs and em_msgs in ROS2 environment"
            ) from error
        super().__init__(domain_id=domain_id, dds_profile=dds_profile)
        self._head_control_type = HeadControl
        self._servo_control_type = ServoControl
        self._motor_action_type = MotorAction
        self.head_control_pub = self.node.create_publisher(HeadControl, "/head_node/head_command", 5)
        self.face_pub = self.node.create_publisher(ServoControl, "/head_node/servo_command", 1)
        self.body_pub = self.node.create_publisher(MotorAction, "/body_action", 1)
        from std_msgs.msg import Float64MultiArray
        self._overlay_type = Float64MultiArray
        self.autonomous_mouth = True
        self._default_head_seen_at = 0.0
        self.default_head_sub = self.node.create_subscription(
            MotorAction, "/head_action", self._on_default_head_frame, 1)
        self.mouth_only_pub = self.node.create_publisher(Float64MultiArray, "/verseforge/mouth_only_v1", 1)
        self.body_only_pub = self.node.create_publisher(Float64MultiArray, "/verseforge/body_without_neck_v1", 1)

    def _on_default_head_frame(self, message):
        if len(message.data) == 32 and all(math.isfinite(v) and 0 <= v <= 1 for v in message.data):
            self._default_head_seen_at = time.monotonic()

    def preflight(self, timeout=5.0):
        if getattr(self, "autonomous_mouth", False):
            # These paths use neither named SDK actions nor HAL head commands.
            # Verify the actual mouth/body receivers and fresh default head frames.
            since = time.monotonic()
            deadline = since + timeout
            pubs = {"mouth_only": self.mouth_only_pub, "body_without_neck": self.body_only_pub}
            while time.monotonic() < deadline:
                self.poll(.05)
                if (all(p.get_subscription_count() > 0 for p in pubs.values())
                        and self._default_head_seen_at >= since):
                    break
            receivers = {k: p.get_subscription_count() for k, p in pubs.items()}
            nodes = self.node.get_node_names()
            simulator = any("simulator" in n.lower() or "mock" in n.lower() for n in nodes)
            fresh_head = self._default_head_seen_at >= since
            ready = all(receivers.values()) and fresh_head and not simulator
            return {"ready": ready, "transport": "native_ros2", "native_receivers": receivers,
                    "fresh_default_head": fresh_head, "simulator_discovered": simulator,
                    "actions": [], "expressions": [], "hal_catalog_required": False,
                    "reason": "native mouth/body + default head ready" if ready else
                              "missing mouth/body receiver or fresh default head frames"}
        base = super().preflight(timeout=timeout)
        deadline = time.monotonic() + timeout
        pubs = [
            ("head_control", self.head_control_pub),
            ("face", self.face_pub),
            ("body", self.body_pub),
            ("audio_gateway", self.publisher),
        ]
        if getattr(self, "autonomous_mouth", False):
            pubs = [("mouth_only", self.mouth_only_pub), ("body_without_neck", self.body_only_pub)]
        while time.monotonic() < deadline and not all(p.get_subscription_count() > 0 for _, p in pubs):
            self.poll(0.05)
        receivers = {name: p.get_subscription_count() for name, p in pubs}
        native_ready = all(receivers.values())
        gateway_core_ready = bool(
            base.get("gateway_discovered")
            and not base.get("simulator_discovered")
            and base.get("command_subscribers", 0) > 0
            and "head_status" in (base.get("fresh_event_types") or [])
        )
        base["transport"] = "native_ros2"
        base["native_receivers"] = receivers
        base["ready"] = bool(gateway_core_ready and native_ready)
        if base["ready"]:
            base["reason"] = "ready for native head/body + HAL audio dispatch"
        elif not native_ready:
            base["reason"] = "missing native ROS2 receiver(s): " + str(receivers)
        return base

    def set_head_control(self, active: bool):
        msg = self._head_control_type()
        msg.activate_control = "True" if active else "False"
        msg.interrupt_level = "LOCAL"
        self.head_control_pub.publish(msg)
        # Allow DDS delivery to head_node before streaming external frames.
        self.poll(0.15)
        return {"success": True, "activate_control": msg.activate_control, "transport": "native_ros2"}

    def publish_mouth_only(self, positions):
        msg = self._overlay_type()
        msg.data = [float(positions[i]) for i in MOUTH_CHANNEL_INDICES]
        self.mouth_only_pub.publish(msg)

    def publish_body_without_neck(self, positions):
        msg = self._overlay_type()
        msg.data = [float(positions[i]) for i in BODY_WITHOUT_NECK]
        self.body_only_pub.publish(msg)

    def release_mouth_body(self):
        for pub in (self.mouth_only_pub, self.body_only_pub):
            pub.publish(self._overlay_type())
        self.poll(.05)

    def publish_face(self, positions):
        msg = self._servo_control_type()
        msg.positions = [float(x) for x in positions]
        self.face_pub.publish(msg)

    def publish_body_frame(self, positions):
        msg = self._motor_action_type()
        msg.convert = False
        msg.data = [float(x) for x in positions]
        self.body_pub.publish(msg)

    def flush(self, timeout=1.0):
        from rclpy.duration import Duration
        for pub in (self.publisher, self.face_pub, self.body_pub, self.mouth_only_pub, self.body_only_pub):
            wait_for_acks = getattr(pub, "wait_for_all_acked", None)
            if wait_for_acks:
                wait_for_acks(Duration(seconds=timeout))


def sample_body_positions(body, t):
    """Smoothly interpolate 10-channel body positions at timestamp t."""
    neutral = list((body.get("profile") or {}).get("neutral") or [0.5] * 10)
    positions = list(neutral)
    for event in sorted(body.get("events", []), key=lambda e: e["t"]):
        if event.get("kind") != "pose":
            continue
        if t < event["t"]:
            break
        span = max(1e-6, float(event.get("smooth_step", 1)) * float(event.get("step_gap_ms", 20)) / 1000.0)
        k = max(0.0, min(1.0, (t - event["t"]) / span))
        positions = [a + (b - a) * k for a, b in zip(positions, event["positions"])]
        if t < event["t"] + float(event.get("duration_s", span)):
            break
    return positions


class DryRunTransport:
    """Recorder; never imports ROS2 or contacts a device."""

    is_live = False

    def __init__(self):
        self.messages, self.calls, self.servo_states = [], [], {}
        self.watched_action_ids = set()

    def preflight(self, timeout=5.0):
        return {"ready": True, "mode": "dry_run", "actions": [], "expressions": [],
                "physical_execution_verified": False}

    def call(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        return {"success": True, "str_results": [], "int_results": [], "message": "simulated"}

    def publish(self, payload):
        self.messages.append(payload)
        if payload["msg_type"] == "servo_action":
            self.servo_states[payload["str_args"][0]] = 4

    def poll(self, timeout=0.0):
        pass

    def close(self):
        pass

    def flush(self, timeout=.5):
        pass


SAFE_UNREVIEWED_MAX_AMPLITUDE = 0.05


def _verify_unreviewed_body_safe_bounds(body):
    profile = body.get("profile") or {}
    neutral = profile.get("neutral") or [0.5] * 10
    if len(neutral) != 10:
        raise ValueError("unreviewed safe mode requires a 10-channel neutral baseline")
    for event in body.get("events", []):
        if event["kind"] == "pose":
            for idx, (target, base) in enumerate(zip(event["positions"], neutral)):
                if abs(target - base) > SAFE_UNREVIEWED_MAX_AMPLITUDE + 1e-6:
                    raise ValueError(
                        f"unreviewed safe mode rejects body channel {BODY_CHANNELS[idx]} "
                        f"offset > {SAFE_UNREVIEWED_MAX_AMPLITUDE} from neutral"
                    )


class LocalAudioPlayer:
    """Robot-host PulseAudio playback; never sends PCM to HAL or Audio2Face."""

    def __init__(self):
        self.process = None
        self.stderr = None
        self.sink = None

    def preflight(self):
        if not shutil.which("paplay") or not shutil.which("pactl"):
            raise RuntimeError("Robot-local audio requires paplay and pactl")
        result = subprocess.run(["pactl", "list", "short", "sinks"],
                                capture_output=True, text=True, check=True, timeout=5)
        sinks = [line.split()[1] for line in result.stdout.splitlines() if len(line.split()) > 1]
        self.sink = next((name for name in sinks if "hw_APE" in name), None)
        if not self.sink:
            raise RuntimeError("Robot APE audio sink not found; refusing HDMI/default fallback")
        return {"backend": "local_paplay", "sink": self.sink, "volume_percent": 80,
                "dac_start_verified": False}

    def start(self, path):
        # Use the host user's PulseAudio, not the HAL container's PCM streamer.
        subprocess.run(["pactl", "set-sink-mute", self.sink, "0"], check=True, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        subprocess.run(["pactl", "set-sink-volume", self.sink, "80%"], check=True, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.stderr = tempfile.TemporaryFile()
        self.process = subprocess.Popen(["paplay", "--device=" + self.sink, str(path)],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=self.stderr)

    def poll(self, elapsed, duration):
        if self.process is None:
            return
        code = self.process.poll()
        if code is not None and (code != 0 or elapsed < duration - .25):
            self.stderr.seek(0)
            detail = self.stderr.read(2000).decode("utf-8", errors="replace")
            raise RuntimeError(f"paplay exited early/failed ({code}): {detail}")

    def finished(self):
        return self.process is not None and self.process.poll() is not None

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        if self.stderr is not None:
            self.stderr.close()


def play_program(program, transport, *, clock=time.monotonic, sleep=time.sleep,
                 stop_requested=lambda: False, emit=lambda event: None, realtime=True,
                 allow_unreviewed_safe=False, local_audio=None):
    """Dispatch one validated package; always interrupt on failure and restore head control."""
    pcm, rate, duration = validate_runtime_program(program)
    body = program.get("body") or {"events": []}
    faces = program.get("face", {}).get("frames", [])
    body_events = body.get("events", [])
    autonomous_head = (program.get("head_control_mode") == AUTONOMOUS_HEAD_MODE
                       or bool(getattr(transport, "autonomous_mouth", False)))
    native_motion = bool(getattr(transport, "uses_native_motion", False))
    if autonomous_head and not native_motion:
        raise RuntimeError("mouth-only playback requires the dedicated native overlay receivers; full-head fallback is disabled")
    session_id = "vf-" + uuid4().hex
    program_id = program_identity(program)
    mode = "live_ros2" if transport.is_live else "dry_run"
    origin = None
    playhead = [0.0]
    targets = {}
    outer_emit = emit

    def emit(event):
        elapsed = max(0.0, clock() - origin) if realtime and origin is not None else playhead[0]
        stamp = utc_now()
        row = {"schema": "vf-runtime-event-1", "session_id": session_id,
               "program_id": program_id, "program_manifest_sha256": program_id,
               "title": program.get("title", ""), "mode": mode, "time_utc": stamp,
               "emitted_utc": stamp, "elapsed_s": min(duration, elapsed), "duration_s": duration,
               "source": "robot_runtime", "physical_execution_verified": False, **event}
        outer_emit(row)

    transport.feedback_sink = emit
    transport.watched_action_ids = set()
    preflight = transport.preflight()
    if not preflight.get("ready"):
        raise RuntimeError("robot preflight failed: " + preflight.get("reason", "not ready"))
    audio_preflight = local_audio.preflight() if local_audio is not None else {}
    head_reviewed = bool(program.get("hardware", {}).get("reviewed_for_hardware", False))
    body_reviewed = bool(body.get("profile", {}).get("reviewed_for_hardware", False))
    hardware_review_mode = "reviewed"
    if transport.is_live and faces and not head_reviewed:
        if not allow_unreviewed_safe:
            raise ValueError("face playback requires a reviewed hardware head-channel profile")
        hardware_review_mode = "unreviewed_safe_bounds"
    if transport.is_live and body_events:
        if not body_reviewed:
            if not allow_unreviewed_safe:
                raise ValueError("body playback requires an explicitly calibrated hardware profile")
            _verify_unreviewed_body_safe_bounds(body)
            hardware_review_mode = "unreviewed_safe_bounds"
        if body.get("neck_owner") != "body":
            raise ValueError("live body playback requires body neck ownership; neutral is still a neck command")
        unknown = {e["action_name"] for e in body_events if e["kind"] == "action"} - set(preflight.get("actions", []))
        if unknown:
            raise ValueError("SDK actions not present on robot: " + ", ".join(sorted(unknown)))
        if faces and not autonomous_head:
            # Neither HAL command supports a per-frame neck mask. Even a fixed
            # face yaw still writes a motor position, so body must agree with it.
            # With a form head track the face gimbals move by design; body keeps
            # its own neck_yaw neutral and never fights the head channels.
            face_yaw = faces[0]["positions"][28]
            head_track = bool(body.get("head_offsets"))
            neutral = body.get("profile", {}).get("neutral") or [.5] * 10
            actions = body.get("profile", {}).get("actions", {})
            for event in body_events:
                if event["kind"] == "pose":
                    if not body_reviewed or not head_track:
                        target = neutral[4] if head_track else face_yaw
                        if abs(event["positions"][4] - target) > 1e-6:
                            raise ValueError("body neck yaw conflicts with the face/head track")
                if event["kind"] == "action":
                    action = actions.get(event["action_name"], {})
                    if not action.get("neck_safe", False):
                        raise ValueError("named action must be reviewed neck_safe during face playback")
                    final = action.get("final_positions")
                    if final is not None and not head_track and abs(final[4] - face_yaw) > 1e-6:
                        raise ValueError("named action final neck yaw conflicts with face")
    dispatch_ids = {event["action_id"]: session_id + ":" + event["action_id"] for event in body_events}
    transport.watched_action_ids = set(dispatch_ids.values())
    head_attempted = audio_started = False
    success = False
    unconfirmed_body = False
    cleanup_errors = []
    native_motion = bool(getattr(transport, "uses_native_motion", False))
    sent = {"face": 0, "body": 0, "body_frames": 0, "audio_chunks": 0, "audio_files": 0}
    report = {"status": "failed", "mode": "live_ros2" if transport.is_live else "dry_run",
              "transport": "native_ros2" if native_motion else ("hal_gateway" if transport.is_live else "dry_run"),
              "head_control_mode": AUTONOMOUS_HEAD_MODE if autonomous_head else "legacy_scripted",
              "hardware_review_mode": hardware_review_mode,
              "physical_execution_verified": False, "session_id": session_id, "duration_s": duration,
              "program_id": program_id, "program_manifest_sha256": program_id,
              "audio_backend": "local_paplay" if local_audio is not None else "hal_stream",
              "audio_preflight": audio_preflight, "audio_process_completed": False,
              "preflight": preflight, "counts": sent, "timing_basis": "robot-local monotonic software clock; DAC latency unmeasured"}

    def audio(state, data=b""):
        transport.publish({"msg_type": "audio_play", "session_id": session_id,
                           "play_state": state, "sample_rate": rate, "int_args": [1], "audio_bytes": list(data)})

    def wait_until(target, started):
        while realtime and target - (clock() - started) > 1e-9:
            if stop_requested():
                raise InterruptedError("playback stop requested")
            transport.poll(0.0)
            if local_audio is not None and origin is not None:
                local_audio.poll(clock() - origin, duration)
            sleep(min(.02, max(0.0, target - (clock() - started))))

    try:
        if stop_requested():
            raise InterruptedError("playback stop requested")
        if faces and not autonomous_head:
            head_attempted = True
            if native_motion:
                result = transport.set_head_control(False)
            else:
                result = transport.call("head_command", str_args=["", "", "", "", "", "", "LOCAL", "False"])
            if not result.get("success"):
                raise RuntimeError("HAL head control disable not acknowledged")
        audio_started = True
        if local_audio is not None:
            local_audio.start(program["audio"]["path"])
            sent["audio_files"] = 1
        else:
            audio(1, b"\0" * int(rate * 2 * .1))
            started = clock()
            wait_until(.15, started)  # Legacy HAL stream opt-in only.
        origin = clock()
        emit({"event": "started", "session_id": session_id, "mode": report["mode"], "transport": report["transport"],
              "audio_backend": report["audio_backend"]})
        size = int(rate * 2 * .1)
        chunks = [] if local_audio is not None else [pcm[i:i + size] for i in range(0, len(pcm), size)]
        ai = fi = bi = 0
        # Merge authored timestamps rather than quantizing body cues to face fps.
        deadlines = {0.0, duration}
        deadlines.update(frame["t"] for frame in faces)
        deadlines.update(event["t"] for event in body_events)
        deadlines.update(max(0.0, i * .1 - .3) for i in range(len(chunks)))
        if native_motion and body_events and not faces:
            # Stream 30fps body interpolation frames even if a program has no face frames.
            step = 1.0 / 30.0
            t_cur = 0.0
            while t_cur <= duration + 1e-6:
                deadlines.add(round(t_cur, 6))
                t_cur += step
        next_progress = 0.0
        for at in sorted(deadlines):
            wait_until(at, origin)
            playhead[0] = at
            if stop_requested():
                raise InterruptedError("playback stop requested")
            actual = clock() - origin if realtime else at
            if realtime and actual - at > .3:
                raise RuntimeError("playback missed schedule by more than 300ms")
            transport.poll(0.0)
            if local_audio is not None:
                local_audio.poll(actual, duration)
            # A short queue keeps the device fed while sharing the motion clock.
            while ai < len(chunks) and ai * .1 <= at + .3:
                audio(2, chunks[ai]); ai += 1; sent["audio_chunks"] += 1
            face_tick = False
            while fi < len(faces) and faces[fi]["t"] <= at + 1e-6:
                positions = list(faces[fi]["positions"])
                if autonomous_head:
                    transport.publish_mouth_only(positions)
                elif native_motion:
                    transport.publish_face(positions)
                else:
                    transport.publish({"msg_type": "servo_command", "positions": positions})
                if autonomous_head:
                    targets["mouth_positions"] = [positions[i] for i in MOUTH_CHANNEL_INDICES]
                    targets["head_control_mode"] = AUTONOMOUS_HEAD_MODE
                else:
                    targets["face_positions"] = positions
                fi += 1; sent["face"] += 1
                face_tick = True
            if native_motion and body_events:
                if (face_tick or not faces) and at >= (program.get("text") or {}).get("body_start_s", 0):
                    body_pos = sample_body_positions(body, at)
                    if autonomous_head:
                        transport.publish_body_without_neck(body_pos)
                    else:
                        transport.publish_body_frame(body_pos)
                    targets["body_positions"] = body_pos
                    sent["body_frames"] += 1
                while bi < len(body_events) and body_events[bi]["t"] <= at + 1e-6:
                    event = body_events[bi]
                    targets["body_action"] = {**event, "dispatch_action_id": dispatch_ids[event["action_id"]]}
                    bi += 1; sent["body"] += 1
            else:
                while bi < len(body_events) and body_events[bi]["t"] <= at + 1e-6:
                    event = body_events[bi]
                    gap = event.get("step_gap_ms", 20)
                    steps = event.get("smooth_step", max(1, int(round(event["duration_s"] * 1000 / gap))))
                    transport.publish({"msg_type": "servo_action", "int_args": [1, steps, gap],
                                       "str_args": [dispatch_ids[event["action_id"]], event.get("action_name", "") if event["kind"] == "action" else ""],
                                       "float_args": event["positions"] if event["kind"] == "pose" else []})
                    targets["body_action"] = {**event, "dispatch_action_id": dispatch_ids[event["action_id"]]}
                    bi += 1; sent["body"] += 1
            if at >= next_progress - 1e-6:
                emit({"event": "progress", "t": round(at, 3), "duration_s": duration,
                      "counts": dict(sent), "targets": dict(targets), "target_positions_are_measured": False})
                next_progress = math.floor(at + 1e-6) + 1.0
        if local_audio is not None:
            deadline = clock() + 5.0
            while not local_audio.finished():
                if stop_requested():
                    raise InterruptedError("playback stop requested")
                local_audio.poll(clock() - origin, duration)
                if clock() >= deadline:
                    raise RuntimeError("paplay did not complete within audio drain timeout")
                transport.poll(0.0)
                sleep(.02)
            local_audio.poll(duration, duration)
            report["audio_process_completed"] = True
        else:
            wait_until(duration + .3, origin)  # END after queued HAL audio drains.
            audio(3)
            wait_until(duration + .6, origin)
        playhead[0] = duration
        if native_motion:
            report.update(status="dispatched",
                          unconfirmed_body_actions=[],
                          body_statuses={},
                          dispatch_action_ids=dispatch_ids)
        else:
            if body_events and transport.is_live:
                wait_until(duration + 1.0, origin)
            states = getattr(transport, "servo_states", {})
            missing = [original for original, dispatched in dispatch_ids.items() if states.get(dispatched) != 4]
            unconfirmed_body = bool(missing)
            report.update(status="dispatched" if not missing else "dispatched_unconfirmed",
                          unconfirmed_body_actions=missing,
                          body_statuses={original: states.get(dispatched) for original, dispatched in dispatch_ids.items()},
                          dispatch_action_ids=dispatch_ids)
        success = True
    except (Exception, KeyboardInterrupt) as error:
        report.update(status="stopped" if isinstance(error, (InterruptedError, KeyboardInterrupt)) else "failed",
                      error=str(error))
    finally:
        if local_audio is not None:
            try:
                local_audio.close()
            except Exception as error:
                cleanup_errors.append("local audio stop: " + str(error))
        if not success and audio_started and local_audio is None:
            try:
                audio(4)
            except Exception as error:
                cleanup_errors.append("audio interrupt: " + str(error))
        if not native_motion and (not success or unconfirmed_body) and sent["body"]:
            try:
                transport.call("servo_action", int_args=[2], str_args=[session_id, ""])
            except Exception as error:
                cleanup_errors.append("body stop: " + str(error))
        if autonomous_head:
            try:
                transport.release_mouth_body()
            except Exception as error:
                cleanup_errors.append("mouth/body release: " + str(error))
        if head_attempted:
            try:
                if native_motion:
                    result = transport.set_head_control(True)
                else:
                    result = transport.call("head_command", str_args=["", "", "", "", "", "", "LOCAL", "True"])
                if not result.get("success"):
                    raise RuntimeError("head control restore rejected")
            except Exception as error:
                cleanup_errors.append("head restore: " + str(error))
        if audio_started:
            try:
                transport.flush()
            except Exception as error:
                cleanup_errors.append("publish flush: " + str(error))
        report["cleanup_errors"] = cleanup_errors
        if cleanup_errors:
            report["status"] = "failed"
        try:
            emit({"event": "finished", **report})
        except (Exception, KeyboardInterrupt) as error:
            report["logging_error"] = str(error)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Robot-local SDK check and timeline playback")
    parser.add_argument("command", choices=["check", "play"])
    parser.add_argument("--program", type=Path)
    parser.add_argument("--sdk-root", type=Path)
    parser.add_argument("--domain-id", type=int, default=100)
    parser.add_argument("--dds-profile", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--realtime", action="store_true", help="use wall-clock pacing even for dry-run telemetry")
    parser.add_argument("--allow-unreviewed-safe", action="store_true",
                        help="allow live playback on unreviewed profiles strictly within +-0.05 neutral safe bounds")
    parser.add_argument("--transport", choices=["auto", "native", "gateway"], default="auto",
                        help="live ROS2 motion transport: auto (native if head_msgs/em_msgs available), native, or gateway")
    parser.add_argument("--audio-backend", choices=["local", "hal"], default="local",
                        help="default: robot-host paplay; hal streaming is explicit legacy opt-in")
    parser.add_argument("--telemetry", type=Path, help="append local debug JSONL events immediately")
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--events", type=Path)
    args = parser.parse_args(argv)
    if args.command == "play" and not args.program:
        parser.error("play requires --program")
    stopping = [False]
    previous_handler = signal.signal(signal.SIGINT, lambda *_: stopping.__setitem__(0, True))
    other_handlers = {}
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            sig = getattr(signal, name)
            other_handlers[sig] = signal.signal(sig, lambda *_: stopping.__setitem__(0, True))
    transport = None
    program = None
    session_id = "vf-" + uuid4().hex
    journal = TelemetryJournal(args.telemetry) if args.telemetry else None

    def emit(event):
        stamp = utc_now()
        identity = program_identity(program)
        row = {"schema": "vf-runtime-event-1", "session_id": session_id,
               "program_id": identity, "program_manifest_sha256": identity,
               "mode": "dry_run" if args.dry_run else "live_ros2", "time_utc": stamp,
               "emitted_utc": stamp, "elapsed_s": 0.0,
               "duration_s": program.get("duration_s", 0.0) if program else 0.0,
               "source": "robot_runtime", "physical_execution_verified": False, **event}
        if journal:
            journal.append(row)
        line = json.dumps(row, ensure_ascii=False, allow_nan=False)
        try:
            print(line, flush=True)
        except BrokenPipeError:
            # SSH disconnect must stop execution, not interrupt safety cleanup.
            stopping[0] = True
            import sys
            sys.stdout = open(os.devnull, "w")
        if args.events:
            args.events.parent.mkdir(parents=True, exist_ok=True)
            with args.events.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")

    try:
        if args.program:
            from .program import load_program
            program = load_program(args.program)
            if not args.dry_run:
                # Even historical packages must not regain full-head ownership.
                program["head_control_mode"] = AUTONOMOUS_HEAD_MODE
            validate_runtime_program(program)
        if args.sdk_root and not args.sdk_root.is_dir():
            raise ValueError("SDK root does not exist")
        if args.dry_run:
            transport = DryRunTransport()
        elif args.transport == "gateway":
            transport = RosHalTransport(domain_id=args.domain_id, dds_profile=args.dds_profile)
        elif args.transport == "native":
            transport = NativeRosHalTransport(domain_id=args.domain_id, dds_profile=args.dds_profile)
        else:
            try:
                transport = NativeRosHalTransport(domain_id=args.domain_id, dds_profile=args.dds_profile)
            except RuntimeError:
                transport = RosHalTransport(domain_id=args.domain_id, dds_profile=args.dds_profile)
        if args.command == "check":
            result = transport.preflight()
            if not args.dry_run and args.audio_backend == "local":
                result["audio"] = LocalAudioPlayer().preflight()
            result["package_validated"] = program is not None
            emit({"event": "preflight", **result})
            code = 0 if result["ready"] else 2
        else:
            result = play_program(program, transport, realtime=not args.dry_run or args.realtime,
                                  stop_requested=lambda: stopping[0] or bool(args.stop_file and args.stop_file.exists()),
                                  emit=emit, allow_unreviewed_safe=args.allow_unreviewed_safe,
                                  local_audio=LocalAudioPlayer() if not args.dry_run and args.audio_backend == "local" else None)
            code = 0 if result["status"] == "dispatched" else 2
    except (Exception, KeyboardInterrupt) as error:
        result = {"status": "failed", "error": str(error), "physical_execution_verified": False}
        emit({"event": "failed", **result})
        code = 1
    finally:
        if transport:
            try:
                transport.close()
            except Exception as error:
                result["status"] = "failed"
                result.setdefault("cleanup_errors", []).append("transport close: " + str(error))
                code = 1
                emit({"event": "failed", **result})
        signal.signal(signal.SIGINT, previous_handler)
        for sig, handler in other_handlers.items():
            signal.signal(sig, handler)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
