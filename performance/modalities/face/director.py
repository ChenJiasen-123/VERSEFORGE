"""Default 32-channel HAL Facial Expression director & transports (`modalities/face/director.py`).

Implements the layered architecture proven in `recitation/scripts/face_director2.py`:
  Layer 1: Semantic keyframes anchored with pre-vocal anticipation (`onset - anticipation_ms`)
  Layer 2: Channel-group motor staggering (brow 0ms -> eye 55ms -> lid 80ms -> mouth 110ms -> neck 150ms)
  Layer 3: Continuous life layer (0.22 Hz respiratory drift)
  Layer 4: Eye-neck coordinated gaze (70% eye + 30% neck yaw)
  Layer 5: Speech-envelope jaw & lip coupling
"""
from __future__ import annotations

import json
import math
from typing import Any
import urllib.request

from ...contracts import AcousticClock, FaceCue, FaceTrack, PerformanceScore
from .base import (
    BaseFaceBackend,
    BaseFaceTransport,
    FACE_CHANNELS_32,
    NEUTRAL_FACE_32,
    register_face_backend,
)

GROUP_DELAY_S = {"brow": 0.000, "eye": 0.055, "lid": 0.080, "mouth": 0.110, "neck": 0.150}
CHANNEL_GROUP_32 = [
    "brow", "brow", "brow", "brow",
    "eye", "eye", "eye", "-",
    "lid", "lid", "lid", "lid",
    "mouth", "mouth", "mouth", "mouth", "mouth", "mouth", "mouth", "mouth",
    "mouth", "mouth", "mouth", "mouth", "mouth", "mouth",
    "neck", "neck", "neck", "-", "-", "-",
]
BREATH_HZ = 0.22
JAW_MAX = 0.42

# Canonical preset targets over NEUTRAL_FACE_32 (normalized 0..1)
PRESET_OVERRIDES: dict[str, dict[int, float]] = {
    "自然": {},
    "凝思": {2: 0.56, 3: 0.56, 8: 0.28, 9: 0.28, 20: 0.46, 22: 0.46},
    "难过": {0: 0.42, 1: 0.42, 2: 0.64, 3: 0.64, 6: 0.40, 8: 0.48, 9: 0.48, 20: 0.36, 22: 0.36},
    "远望": {0: 0.56, 1: 0.56, 2: 0.46, 3: 0.46, 6: 0.70, 8: 0.16, 9: 0.16, 20: 0.44, 22: 0.44},
    "庄重": {0: 0.52, 1: 0.52, 2: 0.58, 3: 0.58, 6: 0.54, 8: 0.22, 9: 0.22, 20: 0.45, 22: 0.45},
    "舒展": {0: 0.55, 1: 0.55, 6: 0.54, 8: 0.20, 9: 0.20, 20: 0.60, 22: 0.60},
}


def _preset_vector(name: str, intensity: float) -> list[float]:
    overrides = PRESET_OVERRIDES.get(name, {})
    vec = list(NEUTRAL_FACE_32)
    for idx, target in overrides.items():
        vec[idx] = round(max(0.0, min(1.0, vec[idx] + (target - vec[idx]) * intensity)), 4)
    return vec


def _ease_out_back(p: float, overshoot: float = 0.06) -> float:
    p = max(0.0, min(1.0, p))
    c = 1.0 + overshoot
    return 1.0 + (c + 1.0) * (p - 1.0) ** 3 + c * (p - 1.0) ** 2


class DefaultFaceBackend(BaseFaceBackend):
    backend_id = "hal_32ch"

    def compile_track(self, score: PerformanceScore, clock: AcousticClock) -> FaceTrack:
        cues: list[FaceCue] = [
            FaceCue(
                t=0.0,
                kind="frame",
                duration=0.6,
                name="自然",
                intensity=1.0,
                positions=list(NEUTRAL_FACE_32),
                note="开场静默定场",
            )
        ]

        for row, anchor in zip(score.line_scores, clock.anchors):
            f = row.face
            prev_limit = 0.2 if row.line_index == 0 else clock.anchors[row.line_index - 1].end_s + 0.05
            cue_t = round(max(prev_limit, anchor.onset_s - f.anticipation_ms / 1000.0), 3)
            vec = _preset_vector(f.preset, f.intensity)
            cues.append(
                FaceCue(
                    t=cue_t,
                    kind="frame",
                    duration=f.transition_s,
                    name=f.preset,
                    intensity=f.intensity,
                    positions=vec,
                    gaze_yaw=f.gaze_yaw,
                    gaze_pitch=f.gaze_pitch,
                    suppress_blink=f.suppress_blink,
                    note=f"L{row.line_index + 1} ({row.role}): {row.display_text[:10]}",
                )
            )

        if clock.anchors:
            end_cue_t = round(min(clock.total_duration_s - 0.1, clock.anchors[-1].end_s + 0.6), 3)
            end_cue_t = max(cues[-1].t + 0.1, end_cue_t)
            cues.append(
                FaceCue(
                    t=end_cue_t,
                    kind="frame",
                    duration=1.8,
                    name="自然",
                    intensity=1.0,
                    positions=list(NEUTRAL_FACE_32),
                    note="尾韵留白归于自然",
                )
            )

        return FaceTrack(
            backend=self.backend_id,
            fps=score.fps,
            duration_s=clock.total_duration_s,
            channels=list(FACE_CHANNELS_32),
            cues=cues,
        )

    def _interp_cue(self, cues: list[FaceCue], t: float) -> tuple[list[float], float, float]:
        if t <= cues[0].t:
            c0 = cues[0]
            return list(c0.positions or NEUTRAL_FACE_32), c0.gaze_yaw, c0.gaze_pitch
        for i in range(len(cues) - 1):
            a, b = cues[i], cues[i + 1]
            if a.t <= t < b.t:
                span = min(max(0.25, b.duration), max(0.05, b.t - a.t))
                p = (t - a.t) / span
                k = 1.0 if p >= 1.0 else _ease_out_back(p)
                va = a.positions or NEUTRAL_FACE_32
                vb = b.positions or NEUTRAL_FACE_32
                vec = [x + (y - x) * k for x, y in zip(va, vb)]
                yaw = a.gaze_yaw + (b.gaze_yaw - a.gaze_yaw) * min(1.0, p)
                pitch = a.gaze_pitch + (b.gaze_pitch - a.gaze_pitch) * min(1.0, p)
                return vec, yaw, pitch
        last = cues[-1]
        return list(last.positions or NEUTRAL_FACE_32), last.gaze_yaw, last.gaze_pitch

    def sample_frame(self, track: FaceTrack, clock: AcousticClock, t: float) -> list[float]:
        env_idx = min(len(clock.envelope) - 1, max(0, int(t * clock.fps))) if clock.envelope else -1
        jaw = (clock.envelope[env_idx] * JAW_MAX) if env_idx >= 0 else 0.0

        out: list[float] = []
        for ch_idx in range(len(track.channels)):
            group = CHANNEL_GROUP_32[ch_idx]
            delayed_t = max(0.0, t - GROUP_DELAY_S.get(group, 0.0))
            base_vec, yaw, pitch = self._interp_cue(track.cues, delayed_t)
            v = base_vec[ch_idx]

            if group == "brow":
                v += 0.008 * math.sin(2.0 * math.pi * BREATH_HZ * t + ch_idx)
            elif group == "neck":
                v += 0.004 * math.sin(2.0 * math.pi * BREATH_HZ * t) + 0.30 * yaw
            elif group == "eye":
                if ch_idx in (4, 5):
                    v += 0.70 * yaw * 0.25
                elif ch_idx == 6:
                    v += 0.70 * pitch * 0.25
            elif group == "mouth":
                if ch_idx in (24, 25):
                    v = max(v, jaw)
                elif ch_idx in (13, 17):
                    v = max(v, jaw * 0.35)

            out.append(round(max(0.0, min(1.0, v)), 4))
        return out


class DryRunFaceTransport(BaseFaceTransport):
    """In-memory recorder transport for dry-run verification and unit tests."""

    def __init__(self) -> None:
        self.sent_cues: list[dict[str, Any]] = []
        self.sent_frames: int = 0

    def send_cue(self, cue: FaceCue) -> dict[str, Any]:
        record = {"t": cue.t, "name": cue.name, "note": cue.note}
        self.sent_cues.append(record)
        return {"ok": True, "mode": "dry_run"}

    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        self.sent_frames += 1
        return {"ok": True, "mode": "dry_run", "t": round(t, 3), "channels": len(positions)}


class HttpHalFaceTransport(BaseFaceTransport):
    """HTTP transport targeting the HAL 32-channel face simulator/controller (`/api/control`)."""

    def __init__(self, server_url: str = "http://127.0.0.1:8091", timeout: float = 2.0) -> None:
        self.server_url = server_url.rstrip("/")
        self.timeout = timeout

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            self.server_url + "/api/control",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send_cue(self, cue: FaceCue) -> dict[str, Any]:
        payload: dict[str, Any] = {"action": cue.kind, "duration": cue.duration}
        if cue.kind == "preset":
            payload.update({"name": cue.name, "intensity": cue.intensity})
        else:
            payload["positions"] = cue.positions
        return self._post(payload)

    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        return self._post({"action": "frame", "positions": positions, "duration": 0})


register_face_backend("hal_32ch", DefaultFaceBackend)
