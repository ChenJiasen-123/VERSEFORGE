"""Pluggable stage execution modalities: Voice, Facial Expression, and Upper-Limb."""
from .voice import VOICE_REGISTRY, BaseVoiceBackend, get_voice_backend, register_voice_backend
from .face import FACE_REGISTRY, BaseFaceBackend, BaseFaceTransport, get_face_backend, register_face_backend
from .upper_limb import (
    UPPER_LIMB_REGISTRY,
    BaseUpperLimbBackend,
    BaseUpperLimbTransport,
    get_upper_limb_backend,
    register_upper_limb_backend,
)

__all__ = [
    "VOICE_REGISTRY",
    "BaseVoiceBackend",
    "get_voice_backend",
    "register_voice_backend",
    "FACE_REGISTRY",
    "BaseFaceBackend",
    "BaseFaceTransport",
    "get_face_backend",
    "register_face_backend",
    "UPPER_LIMB_REGISTRY",
    "BaseUpperLimbBackend",
    "BaseUpperLimbTransport",
    "get_upper_limb_backend",
    "register_upper_limb_backend",
]
