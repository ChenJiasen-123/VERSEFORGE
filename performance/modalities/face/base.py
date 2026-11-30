"""Facial Expression modality interface & 32-channel HAL head schema (`modalities/face/base.py`)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ...contracts import AcousticClock, FaceCue, FaceTrack, PerformanceScore

# Matches the 32-servo HAL head definition in `recitation/scripts/gen_timeline.py`
FACE_CHANNELS_32: list[str] = [
    "eyebrow_r_outer", "eyebrow_l_outer", "eyebrow_r_inner", "eyebrow_l_inner",
    "eye_r_yaw", "eye_l_yaw", "eye_pitch", "-",
    "eyelid_r_upper", "eyelid_l_upper", "eyelid_r_downer", "eyelid_l_downer",
    "lip_up_r", "lip_up_c", "lip_up_out_c", "lip_up_l",
    "lip_down_r", "lip_down_c", "lip_down_out_c", "lip_down_l",
    "smile_r", "lip_corner_r", "smile_l", "lip_corner_l",
    "jaw_r", "jaw_l",
    "gimbal_r", "gimbal_l", "neck_yaw",
    "-", "-", "-",
]

NEUTRAL_FACE_32: list[float] = [
    0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5,
    0.2, 0.2, 0.5, 0.5,
    0.2, 0.5, 0.0, 0.2,
    0.2, 0.5, 0.0, 0.2,
    0.5, 0.2, 0.5, 0.2,
    0.0, 0.0,
    0.5, 0.5, 0.5,
    0.5, 0.5, 0.5,
]


class BaseFaceBackend(ABC):
    """Contract for compiling and sampling facial expression timelines."""

    backend_id: str = "base_face"

    @abstractmethod
    def compile_track(self, score: PerformanceScore, clock: AcousticClock) -> FaceTrack:
        raise NotImplementedError

    @abstractmethod
    def sample_frame(self, track: FaceTrack, clock: AcousticClock, t: float) -> list[float]:
        raise NotImplementedError


class BaseFaceTransport(ABC):
    """Hardware / simulator transport interface for the Face module."""

    @abstractmethod
    def send_cue(self, cue: FaceCue) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def send_frame(self, t: float, positions: list[float]) -> dict[str, Any]:
        raise NotImplementedError


FACE_REGISTRY: dict[str, type[BaseFaceBackend]] = {}


def register_face_backend(name: str, cls: type[BaseFaceBackend]) -> None:
    FACE_REGISTRY[name] = cls


def get_face_backend(name: str, **kwargs) -> BaseFaceBackend:
    if name not in FACE_REGISTRY:
        raise KeyError(f"未注册的面部表情模块后端: {name}（可选: {sorted(FACE_REGISTRY)}）")
    return FACE_REGISTRY[name](**kwargs)
