"""Upper-Limb Motion modality interface & 14-DOF normalized joint schema (`modalities/upper_limb/base.py`)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ...contracts import AcousticClock, LimbKeyframe, PerformanceScore, UpperLimbTrack

# Normalized [0.0 .. 1.0] humanoid upper-body channels (0.5 = neutral rest except hands/elbows)
UPPER_LIMB_CHANNELS_14: list[str] = [
    "waist_yaw",
    "waist_pitch",
    "l_shoulder_pitch",
    "l_shoulder_roll",
    "l_shoulder_yaw",
    "l_elbow_pitch",
    "l_wrist_yaw",
    "l_hand_open",
    "r_shoulder_pitch",
    "r_shoulder_roll",
    "r_shoulder_yaw",
    "r_elbow_pitch",
    "r_wrist_yaw",
    "r_hand_open",
]

NEUTRAL_LIMB_14: list[float] = [
    0.50, 0.50,  # waist upright & centered
    0.45, 0.42, 0.50, 0.35, 0.50, 0.30,  # left arm relaxed at side
    0.45, 0.42, 0.50, 0.35, 0.50, 0.30,  # right arm relaxed at side
]


class BaseUpperLimbBackend(ABC):
    """Contract for compiling and sampling upper-limb poetic gesture trajectories."""

    backend_id: str = "base_upper_limb"

    @abstractmethod
    def compile_track(self, score: PerformanceScore, clock: AcousticClock) -> UpperLimbTrack:
        raise NotImplementedError

    @abstractmethod
    def sample_frame(self, track: UpperLimbTrack, t: float) -> list[float]:
        raise NotImplementedError


class BaseUpperLimbTransport(ABC):
    """Hardware / simulator / ROS2 bridge interface for Upper-Limb commands."""

    @abstractmethod
    def send_keyframe(self, keyframe: LimbKeyframe) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        raise NotImplementedError


UPPER_LIMB_REGISTRY: dict[str, type[BaseUpperLimbBackend]] = {}


def register_upper_limb_backend(name: str, cls: type[BaseUpperLimbBackend]) -> None:
    UPPER_LIMB_REGISTRY[name] = cls


def get_upper_limb_backend(name: str, **kwargs) -> BaseUpperLimbBackend:
    if name not in UPPER_LIMB_REGISTRY:
        raise KeyError(f"未注册的上肢动作模块后端: {name}（可选: {sorted(UPPER_LIMB_REGISTRY)}）")
    return UPPER_LIMB_REGISTRY[name](**kwargs)
