"""Fail-closed Stage Verification Gate (`gate.py`).

Validates text immutability, WAV PCM compliance, cross-track clock alignment,
channel bounds, and joint velocity limits before any stage playback or robot dispatch.
"""
from __future__ import annotations

from pathlib import Path

from poetry_agent.audio_pcm import read_robot_wav
from poetry_agent.context_review import body_hash
from .contracts import (
    FaceTrack,
    GateReport,
    PerformanceScore,
    PoemPacket,
    UpperLimbTrack,
    VoiceArtifact,
)


def verify_stage_bundle(
    poem: PoemPacket,
    score: PerformanceScore,
    voice: VoiceArtifact,
    face: FaceTrack,
    upper_limb: UpperLimbTrack,
) -> GateReport:
    issues: list[str] = []
    expected_sha = body_hash(poem.raw_lines)

    if poem.body_sha256 != expected_sha or score.body_sha256 != expected_sha:
        issues.append("text:body_sha256_mismatch")

    if [r.display_text for r in score.line_scores] != [s.text for s in poem.spoken_lines]:
        issues.append("text:spoken_lines_modified")

    # 1. Voice & AcousticClock check
    total_s = voice.clock.total_duration_s
    if len(voice.clock.anchors) != len(poem.spoken_lines):
        issues.append("voice:anchor_count_mismatch")
    if voice.robot_wav_path:
        wav_path = Path(voice.robot_wav_path)
        if not wav_path.exists():
            issues.append("voice:missing_robot_wav")
        else:
            try:
                _, meta = read_robot_wav(wav_path)
                if abs(meta["duration_seconds"] - total_s) > 0.15:
                    issues.append("voice:wav_duration_clock_drift")
            except ValueError as exc:
                issues.append(f"voice:invalid_robot_wav({exc})")

    # 2. Face track check
    tol = max(0.08, 1.5 / score.fps)
    if abs(face.duration_s - total_s) > tol:
        issues.append("face:duration_mismatch_with_voice")
    if not face.cues:
        issues.append("face:empty_cues")
    prev_t = -1.0
    for cue in face.cues:
        if cue.t < prev_t - 1e-4 or cue.t > total_s + tol:
            issues.append("face:cue_timestamp_out_of_bounds")
            break
        prev_t = cue.t
        if cue.positions is not None:
            if len(cue.positions) != len(face.channels):
                issues.append("face:channel_dimension_mismatch")
                break
            if any(not (0.0 <= v <= 1.0) for v in cue.positions):
                issues.append("face:servo_position_out_of_range")
                break

    # 3. Upper-Limb track check (range + angular velocity safety)
    if abs(upper_limb.duration_s - total_s) > tol:
        issues.append("upper_limb:duration_mismatch_with_voice")
    if len(upper_limb.keyframes) < 2:
        issues.append("upper_limb:insufficient_keyframes")
    prev_kf = None
    for kf in upper_limb.keyframes:
        if len(kf.positions) != len(upper_limb.channels):
            issues.append("upper_limb:channel_dimension_mismatch")
            break
        if any(not (0.0 <= v <= 1.0) for v in kf.positions):
            issues.append("upper_limb:joint_position_out_of_range")
            break
        if prev_kf is not None:
            if kf.t <= prev_kf.t - 1e-4:
                issues.append("upper_limb:non_monotonic_keyframe")
                break
            dt = max(kf.duration, kf.t - prev_kf.t)
            if dt > 1e-3:
                max_delta = max(abs(b - a) for a, b in zip(prev_kf.positions, kf.positions))
                if max_delta / dt > upper_limb.max_joint_vel_per_s * 1.05:
                    issues.append("upper_limb:joint_velocity_limit_exceeded")
                    break
        prev_kf = kf

    return GateReport(
        passed=not issues,
        body_sha256=expected_sha,
        issues=issues,
        checked_tracks=["voice", "face", "upper_limb"],
    )
