"""Voice modality abstract interface & plugin registry (`modalities/voice/base.py`)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from ...contracts import PerformanceScore, VoiceArtifact


class BaseVoiceBackend(ABC):
    """Contract for any TTS / stage voice synthesis backend.

    Must synthesize or export audio artifacts AND return a measured (or estimated)
    `AcousticClock` inside `VoiceArtifact` to anchor the Face and Upper-Limb tracks.
    """

    backend_id: str = "base_voice"

    @abstractmethod
    def compile(self, score: PerformanceScore, out_dir: Path) -> VoiceArtifact:
        raise NotImplementedError


VOICE_REGISTRY: dict[str, type[BaseVoiceBackend]] = {}


def register_voice_backend(name: str, cls: type[BaseVoiceBackend]) -> None:
    VOICE_REGISTRY[name] = cls


def get_voice_backend(name: str, **kwargs) -> BaseVoiceBackend:
    if name not in VOICE_REGISTRY:
        raise KeyError(f"未注册的声音模块后端: {name}（可选: {sorted(VOICE_REGISTRY)}）")
    return VOICE_REGISTRY[name](**kwargs)
