"""Default 14-DOF Upper-Limb Gesture director & transports (`modalities/upper_limb/director.py`).

Compiles McNeill 4-phase co-speech gesture units anchored to `AcousticClock`:
  1. Preparation (`prep`): starts during pre-line pause (`onset - prep_lead_ms`) to 45% apex
  2. Stroke (`stroke`): reaches semantic apex on the line's focal stress (`stroke_s`)
  3. Hold (`hold`): sustains pose with slight organic settle across image (`hold_end_s`)
  4. Retraction (`retract`): resolves according to poetic pause type:
       - `full_neutral` (落停/节末): returns cleanly to neutral rest
       - `half_suspend` (句间停连): relaxes halfway, ready for next line
       - `carry_over` (现代诗跨行无标点扬停): maintains 75% suspension across line break
Enforces joint velocity clamping (`max_joint_vel_per_s`) so transitions never jerk.
"""
from __future__ import annotations

import json
import math
from typing import Any
import urllib.request

from ...contracts import AcousticClock, LimbKeyframe, PerformanceScore, UpperLimbTrack
from ...timeline import resolve_cue_window
from .base import (
    BaseUpperLimbBackend,
    BaseUpperLimbTransport,
    NEUTRAL_LIMB_14,
    UPPER_LIMB_CHANNELS_14,
    register_upper_limb_backend,
)
from .lexicon import build_gesture_pose

BREATH_HZ = 0.22


def _clamp_step(prev_pos: list[float], target_pos: list[float], dt: float, max_vel: float) -> list[float]:
    if dt <= 1e-4:
        return list(prev_pos)
    limit = max_vel * dt
    clamped: list[float] = []
    for a, b in zip(prev_pos, target_pos):
        delta = b - a
        if abs(delta) > limit:
            b = a + math.copysign(limit, delta)
        clamped.append(round(max(0.0, min(1.0, b)), 4))
    return clamped


def _smoothstep(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3.0 - 2.0 * p)


class DefaultUpperLimbBackend(BaseUpperLimbBackend):
    backend_id = "humanoid_14dof"

    def __init__(self, *, max_joint_vel_per_s: float = 0.65) -> None:
        self.max_joint_vel_per_s = float(max_joint_vel_per_s)

    def compile_track(self, score: PerformanceScore, clock: AcousticClock) -> UpperLimbTrack:
        keyframes: list[LimbKeyframe] = [
            LimbKeyframe(
                t=0.0,
                phase="rest",
                duration=0.5,
                gesture="rest_neutral",
                handedness="none",
                positions=list(NEUTRAL_LIMB_14),
                line_index=None,
                note="开场静立归零",
            )
        ]

        retract_scale_map = {"full_neutral": 0.0, "half_suspend": 0.35, "carry_over": 0.72}

        for row in score.line_scores:
            u = row.upper_limb
            win = resolve_cue_window(
                clock,
                row.line_index,
                prep_lead_ms=u.prep_lead_ms,
                stroke_focus_ratio=u.stroke_focus_ratio,
                hold_ratio=u.hold_ratio,
            )

            phases = [
                (win.prep_start_s, "prep", 0.45),
                (win.stroke_s, "stroke", 1.00),
                (win.hold_end_s, "hold", 0.92),
                (win.retract_end_s, "retract", retract_scale_map[u.retract_mode]),
            ]

            for t_raw, phase_name, p_scale in phases:
                t_val = round(max(keyframes[-1].t + 0.06, t_raw), 3)
                if t_val >= clock.total_duration_s - 0.05:
                    continue
                dt = round(t_val - keyframes[-1].t, 3)
                raw_pose = build_gesture_pose(
                    u.gesture,
                    handedness=u.handedness,
                    amplitude=u.amplitude,
                    torso_lean=u.torso_lean,
                    phase_scale=p_scale,
                )
                safe_pose = _clamp_step(keyframes[-1].positions, raw_pose, dt, self.max_joint_vel_per_s)
                keyframes.append(
                    LimbKeyframe(
                        t=t_val,
                        phase=phase_name,
                        duration=dt,
                        gesture=u.gesture,
                        handedness=u.handedness,
                        positions=safe_pose,
                        line_index=row.line_index,
                        note=f"L{row.line_index + 1} {phase_name} ({u.retract_mode})",
                    )
                )

        final_t = round(clock.total_duration_s, 3)
        final_dt = round(max(0.1, final_t - keyframes[-1].t), 3)
        final_pose = _clamp_step(keyframes[-1].positions, NEUTRAL_LIMB_14, final_dt, self.max_joint_vel_per_s)
        keyframes.append(
            LimbKeyframe(
                t=final_t,
                phase="rest",
                duration=final_dt,
                gesture="rest_neutral",
                handedness="none",
                positions=final_pose,
                line_index=None,
                note="终场平稳收势",
            )
        )

        return UpperLimbTrack(
            backend=self.backend_id,
            fps=score.fps,
            duration_s=clock.total_duration_s,
            channels=list(UPPER_LIMB_CHANNELS_14),
            max_joint_vel_per_s=self.max_joint_vel_per_s,
            keyframes=keyframes,
        )

    def sample_frame(self, track: UpperLimbTrack, t: float) -> list[float]:
        kfs = track.keyframes
        if t <= kfs[0].t:
            base = list(kfs[0].positions)
        elif t >= kfs[-1].t:
            base = list(kfs[-1].positions)
        else:
            base = list(kfs[-1].positions)
            for i in range(len(kfs) - 1):
                a, b = kfs[i], kfs[i + 1]
                if a.t <= t < b.t:
                    p = _smoothstep((t - a.t) / max(1e-4, b.t - a.t))
                    base = [x + (y - x) * p for x, y in zip(a.positions, b.positions)]
                    break

        # Subtle respiratory coupling (synchronized at 0.22 Hz with Face neck/brow breath)
        breath = 0.006 * math.sin(2.0 * math.pi * BREATH_HZ * t)
        base[1] = max(0.0, min(1.0, base[1] + breath * 0.5))
        base[2] = max(0.0, min(1.0, base[2] + breath))
        base[8] = max(0.0, min(1.0, base[8] + breath))
        return [round(v, 4) for v in base]


class DryRunUpperLimbTransport(BaseUpperLimbTransport):
    """In-memory recorder transport for offline testing and choreography preview."""

    def __init__(self) -> None:
        self.sent_keyframes: list[dict[str, Any]] = []
        self.sent_frames: int = 0

    def send_keyframe(self, keyframe: LimbKeyframe) -> dict[str, Any]:
        rec = {
            "t": keyframe.t,
            "phase": keyframe.phase,
            "gesture": keyframe.gesture,
            "handedness": keyframe.handedness,
        }
        self.sent_keyframes.append(rec)
        return {"ok": True, "mode": "dry_run"}

    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        self.sent_frames += 1
        return {"ok": True, "mode": "dry_run", "t": round(t, 3), "dof": len(positions)}


class HttpUpperLimbTransport(BaseUpperLimbTransport):
    """HTTP JSON adapter for upper-body simulator or robot arm gateway (`/api/upper_limb`)."""

    def __init__(self, server_url: str = "http://127.0.0.1:8092", timeout: float = 2.0) -> None:
        self.server_url = server_url.rstrip("/")
        self.timeout = timeout

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            self.server_url + "/api/upper_limb",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send_keyframe(self, keyframe: LimbKeyframe) -> dict[str, Any]:
        return self._post({
            "action": "keyframe",
            "phase": keyframe.phase,
            "duration": keyframe.duration,
            "positions": keyframe.positions,
        })

    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        return self._post({"action": "frame", "t": round(t, 3), "positions": positions})


register_upper_limb_backend("humanoid_14dof", DefaultUpperLimbBackend)
