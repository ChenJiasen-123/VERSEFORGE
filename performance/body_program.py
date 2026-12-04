"""Compile a timeline of native HAL body actions, without a 14-DOF conversion.

SDK source: hal_gateway_dispatch/app/app.js, servo control section. The ten
positions follow body.json key order; inverse motor calibration is owned by HAL.
An offline profile is a design aid, never evidence of hardware calibration.
"""
from __future__ import annotations

import copy
import math
from typing import Any


BODY_CHANNELS = [
    "left_1", "left_2", "left_3", "left_4", "neck_yaw", "waist",
    "right_1", "right_2", "right_3", "right_4",
]


def _number(value: Any, label: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    value = float(value)
    if minimum is not None and value < minimum:
        raise ValueError(f"{label} must be >= {minimum}")
    return value


def _vector(value: Any, label: str) -> list[float]:
    if not isinstance(value, list) or len(value) != 10:
        raise ValueError(f"{label} must contain exactly 10 native HAL channels; 14-DOF mapping is not implicit")
    out = [_number(v, label) for v in value]
    if any(v < 0 or v > 1 for v in out):
        raise ValueError(f"{label} must be normalized to [0, 1]")
    return out


def validate_body_profile(profile: dict | None = None) -> dict:
    """Return a complete validated native profile; default is offline-only."""
    if profile is None:
        profile = {
            "id": "body_EVT-sdk-snapshot-offline",
            "channels": BODY_CHANNELS,
            "neutral": [0.5] * 10,
            "limits": [[0.0, 1.0] for _ in BODY_CHANNELS],
            "max_velocity_per_s": 0.25,
            "reviewed_for_hardware": False,
            "actions": {},
        }
    if not isinstance(profile, dict):
        raise ValueError("body profile must be an object")
    p = copy.deepcopy(profile)
    if p.get("channels") != BODY_CHANNELS:
        raise ValueError("body profile channels must match the SDK's native 10-channel order")
    if not isinstance(p.get("id"), str) or not p["id"].strip():
        raise ValueError("body profile requires an id")
    p["neutral"] = _vector(p.get("neutral"), "neutral")
    limits = p.get("limits")
    if not isinstance(limits, list) or len(limits) != 10:
        raise ValueError("body profile limits must contain 10 [minimum, maximum] pairs")
    for i, pair in enumerate(limits):
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("each body limit must be [minimum, maximum]")
        low, high = [_number(v, "body limit") for v in pair]
        if not 0 <= low <= p["neutral"][i] <= high <= 1:
            raise ValueError("body limits must contain neutral and remain within [0, 1]")
        limits[i] = [low, high]
    velocity = p.get("max_velocity_per_s", 0.25)
    if isinstance(velocity, list):
        if len(velocity) != 10:
            raise ValueError("max_velocity_per_s must be scalar or 10 values")
        velocity = [_number(v, "velocity", minimum=0.000001) for v in velocity]
    else:
        velocity = [_number(velocity, "velocity", minimum=0.000001)] * 10
    p["max_velocity_per_s"] = velocity
    if not isinstance(p.get("reviewed_for_hardware", False), bool):
        raise ValueError("reviewed_for_hardware must be boolean")
    p.setdefault("reviewed_for_hardware", False)
    actions = p.setdefault("actions", {})
    if not isinstance(actions, dict):
        raise ValueError("profile actions must be an object")
    for name, action in actions.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(action, dict):
            raise ValueError("each named action needs a nonempty name and metadata")
        action["duration_s"] = _number(action.get("duration_s"), "action duration", minimum=0.001)
        if not isinstance(action.get("neck_safe", False), bool):
            raise ValueError("action neck_safe must be boolean")
        if "final_positions" in action:
            action["final_positions"] = _vector(action["final_positions"], "action final_positions")
            _check_limits(action["final_positions"], p)
    return p


def _check_limits(positions: list[float], profile: dict) -> None:
    for name, value, (low, high) in zip(BODY_CHANNELS, positions, profile["limits"]):
        if not low <= value <= high:
            raise ValueError(f"body pose exceeds configured limit for {name}")


def _positions(value: Any, profile: dict, neck_owner: str) -> list[float]:
    if isinstance(value, dict):
        if any(key not in BODY_CHANNELS for key in value):
            raise ValueError("pose contains an unknown native body channel")
        positions = list(profile["neutral"])
        for name, number in value.items():
            positions[BODY_CHANNELS.index(name)] = _number(number, name)
    else:
        positions = _vector(value, "positions")
    _check_limits(positions, profile)
    if neck_owner == "face" and positions[4] != profile["neutral"][4]:
        raise ValueError("neck conflict: face owns neck_yaw; body pose must keep it neutral")
    return positions


def resolve_body_time(at: Any, anchors: dict[str, float]) -> float:
    """Resolve seconds or {'anchor': name, 'offset_s': seconds}."""
    if isinstance(at, dict):
        if set(at) - {"anchor", "offset_s"} or not isinstance(at.get("anchor"), str):
            raise ValueError("timeline time must specify anchor and optional offset_s")
        name = at["anchor"]
        if name not in anchors:
            raise ValueError(f"unknown timeline anchor: {name}")
        return _number(anchors[name], name) + _number(at.get("offset_s", 0), "offset_s")
    return _number(at, "at")


def compile_body_program(program: dict, anchors: dict[str, float], duration_s: float,
                         profile: dict | None = None) -> dict:
    """Compile pose/action/gesture clips into nonoverlapping SDK service events.

    Pose transitions use HAL smooth_step * step_gap_ms. Gesture clips explicitly
    author prepare/stroke/hold/retract phases; all positions are native 10D poses.
    Named actions must be registered in the profile with measured duration, and
    remain opaque SDK-native scripts, never synthesized from arbitrary joint names.
    Live native pose playback additionally requires body neck ownership: a
    neutral value still writes the physical neck channel and is not a no-op.
    """
    total = _number(duration_s, "duration_s", minimum=0.001)
    if not isinstance(program, dict) or not isinstance(anchors, dict):
        raise ValueError("body program and anchors must be objects")
    p = validate_body_profile(profile)
    owner = program.get("neck_owner", "face")
    if owner not in ("face", "body"):
        raise ValueError("neck_owner must be face or body")
    clips = program.get("clips", [])
    if not isinstance(clips, list):
        raise ValueError("body clips must be a list")
    compiled = []
    ids = set()
    for index, clip in enumerate(clips):
        if not isinstance(clip, dict):
            raise ValueError("each body clip must be an object")
        ident = clip.get("id", f"body-{index + 1:03d}")
        if not isinstance(ident, str) or not ident or ident in ids:
            raise ValueError("body clip ids must be unique nonempty strings")
        ids.add(ident)
        t = resolve_body_time(clip.get("at"), anchors)
        kind = clip.get("kind")
        if kind == "action":
            name = clip.get("action_name")
            action = p["actions"].get(name) if isinstance(name, str) else None
            if action is None:
                raise ValueError("named action must be declared in body profile with its duration")
            if owner == "face" and not action.get("neck_safe", False):
                raise ValueError("neck conflict: named action is not declared neck_safe")
            if owner == "face" and action.get("final_positions", p["neutral"])[4] != p["neutral"][4]:
                raise ValueError("neck conflict: named action final neck position is not neutral")
            duration = action["duration_s"]
            if "duration_s" in clip and abs(_number(clip["duration_s"], "duration_s") - duration) > 1e-6:
                raise ValueError("clip duration must match named action profile duration")
            compiled.append({"t": t, "kind": "action", "duration_s": duration,
                             "action_name": name, "action_id": ident})
        elif kind == "pose":
            item = {
                "t": t,
                "kind": "pose",
                "duration_s": _number(clip.get("duration_s"), "pose duration", minimum=0.001),
                "positions": _positions(clip.get("positions"), p, owner),
                "action_id": ident,
            }
            for meta_key in ("form_group", "form_id", "form_name"):
                meta_val = clip.get(meta_key)
                if isinstance(meta_val, str) and meta_val.strip():
                    item[meta_key] = meta_val.strip()
            compiled.append(item)
        elif kind == "gesture":
            prepare = _positions(clip.get("prepare", p["neutral"]), p, owner)
            peak = _positions(clip.get("peak"), p, owner)
            retract = _positions(clip.get("retract", p["neutral"]), p, owner)
            phases = [
                ("prepare", clip.get("prepare_s", 0.5), prepare),
                ("stroke", clip.get("stroke_s", 0.5), peak),
                ("hold", clip.get("hold_s", 0.5), peak),
                ("retract", clip.get("retract_s", 0.5), retract),
            ]
            for phase, seconds, positions in phases:
                seconds = _number(seconds, phase + "_s", minimum=0.001)
                compiled.append({"t": t, "kind": "pose", "duration_s": seconds,
                                 "positions": positions, "action_id": ident + ":" + phase, "phase": phase})
                t += seconds
        else:
            raise ValueError("body clip kind must be pose, action or gesture")

    compiled.sort(key=lambda event: event["t"])
    if len({event["action_id"] for event in compiled}) != len(compiled):
        raise ValueError("expanded body action ids must be unique")
    previous_end = 0.0
    previous_positions = list(p["neutral"])
    for event in compiled:
        start, seconds = event["t"], event["duration_s"]
        if start < -1e-9 or start + seconds > total + 1e-9:
            raise ValueError("body clip lies outside the program timeline")
        if start < previous_end - 1e-9:
            raise ValueError("body clips overlap; HAL executes one body action at a time")
        if event["kind"] == "pose":
            if previous_positions is None:
                raise ValueError("pose after named action requires action final_positions in profile")
            # Duration sent to HAL must match the checked transition duration.
            if seconds < 0.02:
                raise ValueError("body transitions require at least 20ms")
            gap_ms = 10
            steps = max(2, int(math.floor(seconds * 1000 / gap_ms + 1e-10)))
            actual_duration = steps * gap_ms / 1000
            for name, old, new, limit in zip(BODY_CHANNELS, previous_positions,
                                            event["positions"], p["max_velocity_per_s"]):
                if abs(new - old) / actual_duration > limit + 1e-9:
                    raise ValueError(f"body velocity limit exceeded for {name}")
            event.update(smooth_step=steps, step_gap_ms=gap_ms)
            previous_positions = event["positions"]
            previous_end = start + seconds
        else:
            previous_positions = p["actions"][event["action_name"]].get("final_positions")
            previous_end = start + seconds
    return {"schema_version": "vf-body-program-1", "channels": list(BODY_CHANNELS),
            "duration_s": total, "events": compiled, "profile": p, "neck_owner": owner,
            "requires_body_neck_ownership": any(e["kind"] == "pose" for e in compiled)}
