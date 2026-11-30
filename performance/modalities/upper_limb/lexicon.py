"""Parameterized poetic gesture lexicon (`modalities/upper_limb/lexicon.py`).

Defines canonical single-arm offsets `[shoulder_pitch, shoulder_roll, shoulder_yaw,
elbow_pitch, wrist_yaw, hand_open]` scaled by `amplitude` and mirrored across
`handedness` (`none` | `left` | `right` | `both`) so hardware teams can recalibrate
joint mappings in one table without touching the choreographer.
"""
from __future__ import annotations

from .base import NEUTRAL_LIMB_14

# 6-DOF arm deltas relative to NEUTRAL_LIMB_14 arm slice (indices 2..8 for left, 8..14 for right)
ARM_GESTURE_DELTAS: dict[str, list[float]] = {
    "rest_neutral": [0.00, 0.00, 0.00, 0.00, 0.00, 0.00],
    "chest_gather": [0.16, -0.06, 0.14, 0.28, -0.08, 0.12],
    "subtle_side_sweep": [0.12, 0.14, -0.06, 0.16, 0.10, 0.22],
    "horizon_reach": [0.30, 0.08, 0.04, 0.14, 0.05, 0.34],
    "open_offer": [0.22, 0.18, 0.08, 0.20, 0.18, 0.40],
    "palm_settle": [0.08, 0.04, 0.02, 0.10, -0.10, 0.08],
}


def build_gesture_pose(
    gesture: str,
    *,
    handedness: str = "right",
    amplitude: float = 0.4,
    torso_lean: float = 0.0,
    phase_scale: float = 1.0,
) -> list[float]:
    """Synthesize a bounded 14-DOF pose vector for a given gesture phase."""
    deltas = ARM_GESTURE_DELTAS.get(gesture, ARM_GESTURE_DELTAS["rest_neutral"])
    scale = max(0.0, min(1.0, amplitude)) * max(0.0, min(1.0, phase_scale))
    pose = list(NEUTRAL_LIMB_14)

    # Waist subtle yaw/pitch coupling
    yaw_bias = -0.03 * scale if handedness == "left" else (0.03 * scale if handedness == "right" else 0.0)
    pose[0] = round(max(0.0, min(1.0, pose[0] + yaw_bias)), 4)
    pose[1] = round(max(0.0, min(1.0, pose[1] + torso_lean * phase_scale)), 4)

    if handedness in ("left", "both"):
        for k, d in enumerate(deltas):
            pose[2 + k] = round(max(0.0, min(1.0, pose[2 + k] + d * scale)), 4)
    if handedness in ("right", "both"):
        # Slightly attenuate secondary arm when bimanual to avoid robotic symmetry
        asym = 0.88 if handedness == "both" else 1.0
        for k, d in enumerate(deltas):
            pose[8 + k] = round(max(0.0, min(1.0, pose[8 + k] + d * scale * asym)), 4)

    return pose
