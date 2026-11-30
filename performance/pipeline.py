"""End-to-end Stage Performance Pipeline & Synchronized Dispatcher (`performance/pipeline.py`).

Workflow:
  VFEngine Poem -> Intake (`PoemPacket` + `UpstreamReference`)
                -> Choreographer (`PerformanceScore`)
                -> Voice Module (`VoiceArtifact` + measured/estimated `AcousticClock`)
                -> Face Module (`FaceTrack`) + Upper-Limb Module (`UpperLimbTrack`)
                -> Verification Gate (`GateReport`)
                -> Synchronized Stage Bundle & Multi-Track Dispatcher
"""
from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

from .choreographer import BaseChoreographer, RuleChoreographer
from .contracts import BUNDLE_SCHEMA_VERSION, StageBundle
from .gate import verify_stage_bundle
from .intake import load_poem_packet
from .modalities import (
    BaseFaceBackend,
    BaseFaceTransport,
    BaseUpperLimbBackend,
    BaseUpperLimbTransport,
    BaseVoiceBackend,
    get_face_backend,
    get_upper_limb_backend,
    get_voice_backend,
)
from .modalities.face import DryRunFaceTransport
from .modalities.upper_limb import DryRunUpperLimbTransport
from .timeline import validate_clock


class StagePipeline:
    """Composable orchestrator connecting VFEngine poems to Voice, Face, and Upper-Limb."""

    def __init__(
        self,
        *,
        choreographer: BaseChoreographer | None = None,
        voice_backend: BaseVoiceBackend | str = "mock",
        face_backend: BaseFaceBackend | str = "hal_32ch",
        upper_limb_backend: BaseUpperLimbBackend | str = "humanoid_14dof",
    ) -> None:
        self.choreographer = choreographer or RuleChoreographer()
        self.voice_backend = (
            get_voice_backend(voice_backend) if isinstance(voice_backend, str) else voice_backend
        )
        self.face_backend = (
            get_face_backend(face_backend) if isinstance(face_backend, str) else face_backend
        )
        self.upper_limb_backend = (
            get_upper_limb_backend(upper_limb_backend)
            if isinstance(upper_limb_backend, str)
            else upper_limb_backend
        )

    def compile(
        self,
        source: dict[str, Any] | str | Path,
        out_dir: str | Path,
        *,
        genre_override: str | None = None,
        allow_unverified: bool = True,
    ) -> StageBundle:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        tracks_dir = out_path / "tracks"
        tracks_dir.mkdir(parents=True, exist_ok=True)

        # Stage 1: Ingest VFEngine output & upstream modern-poetry references
        poem = load_poem_packet(
            source, genre_override=genre_override, allow_unverified=allow_unverified
        )
        (out_path / "poem_packet.json").write_text(
            json.dumps(poem.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # Stage 2: Unified Choreography -> Symbolic PerformanceScore
        score = self.choreographer.plan(poem)
        score.save(out_path / "performance_score.json")

        # Stage 3A: Voice Synthesis -> Audio + AcousticClock master timeline
        voice = self.voice_backend.compile(score, out_path)
        validate_clock(score, voice.clock)

        # Stage 3B & 3C: Compile Face & Upper-Limb tracks locked to AcousticClock
        face = self.face_backend.compile_track(score, voice.clock)
        (tracks_dir / "face_track.json").write_text(
            json.dumps(face.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

        upper_limb = self.upper_limb_backend.compile_track(score, voice.clock)
        (tracks_dir / "upper_limb_track.json").write_text(
            json.dumps(upper_limb.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # Stage 4: Fail-closed integrity & safety gate
        gate = verify_stage_bundle(poem, score, voice, face, upper_limb)
        bundle = StageBundle(
            schema_version=BUNDLE_SCHEMA_VERSION,
            bundle_dir=str(out_path),
            poem=poem,
            score=score,
            voice=voice,
            face=face,
            upper_limb=upper_limb,
            gate=gate,
        )
        (out_path / "bundle_manifest.json").write_text(
            json.dumps(bundle.to_manifest(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return bundle

    def dispatch(
        self,
        bundle: StageBundle,
        *,
        face_transport: BaseFaceTransport | None = None,
        upper_limb_transport: BaseUpperLimbTransport | None = None,
        realtime: bool = False,
        fps: float | None = None,
    ) -> dict[str, Any]:
        """Synchronously step Face and Upper-Limb transports along `bundle.voice.clock`."""
        if not bundle.gate.passed:
            raise ValueError(f"舞台包未通过门禁校验，拒绝下发执行: {bundle.gate.issues}")

        f_tx = face_transport or DryRunFaceTransport()
        u_tx = upper_limb_transport or DryRunUpperLimbTransport()
        rate = float(fps or bundle.score.fps)
        total_s = bundle.voice.clock.total_duration_s
        total_frames = max(1, int(round(total_s * rate)))

        t0 = time.monotonic()
        for step in range(total_frames + 1):
            t = min(total_s, step / rate)
            face_vec = self.face_backend.sample_frame(bundle.face, bundle.voice.clock, t)
            limb_vec = self.upper_limb_backend.sample_frame(bundle.upper_limb, t)
            f_tx.send_frame(t, face_vec)
            u_tx.send_frame(t, limb_vec)
            if realtime and step < total_frames:
                next_t = (step + 1) / rate
                sleep_s = next_t - (time.monotonic() - t0)
                if sleep_s > 0:
                    time.sleep(sleep_s)

        return {
            "status": "dispatched",
            "realtime": realtime,
            "duration_s": total_s,
            "fps": rate,
            "frames_sent": total_frames + 1,
            "audio_wav": bundle.voice.robot_wav_path or bundle.voice.stage_wav_path,
        }
