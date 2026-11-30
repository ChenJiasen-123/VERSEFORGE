"""Built-in Voice modality adapters (`modalities/voice/adapters.py`).

1. `MockVoiceBackend` ("mock"): Pure-stdlib PCM WAV generator emitting robot-compliant
   16kHz & 24kHz WAVs plus an `AcousticClock` for offline framework verification.
2. `SapiSsmlBridgeBackend` ("sapi_ssml"): Bridges `PerformanceScore` to `poetry_agent.recitation.to_ssml`.
3. `CosyVoiceConfigBackend` ("cosyvoice_config"): Exports stage config JSON compatible with
   `recitation/configs/poem_qiuye.json` (`read_poem9.py` / `build_stage3.py`).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import wave

from poetry_agent.audio_pcm import read_robot_wav
from poetry_agent.recitation import to_ssml
from ...contracts import PerformanceScore, VoiceArtifact
from ...timeline import estimate_clock_from_score
from .base import BaseVoiceBackend, register_voice_backend


def _apply_pronunciation_fixes(text: str, fixes: dict[str, str]) -> str:
    out = text
    for src, alias in fixes.items():
        out = out.replace(src, alias)
    return out


def _write_synthetic_wav(path: Path, clock, sample_rate: int = 16000) -> dict:
    """Generate a clean, low-amplitude envelope-shaped tone WAV passing `read_robot_wav`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    total_samples = max(1, int(round(clock.total_duration_s * sample_rate)))
    buf = bytearray(total_samples * 2)

    for anchor in clock.anchors:
        s0 = max(0, int(anchor.onset_s * sample_rate))
        s1 = min(total_samples, int(anchor.end_s * sample_rate))
        span = max(1, s1 - s0)
        freq = 185.0 + (anchor.line_index % 4) * 18.0
        for idx in range(s0, s1):
            rel = (idx - s0) / span
            window = math.sin(math.pi * rel) ** 0.7
            sample = int(4200 * window * math.sin(2.0 * math.pi * freq * (idx / sample_rate)))
            struct.pack_into("<h", buf, idx * 2, sample)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))

    _, meta = read_robot_wav(path)
    return meta


class MockVoiceBackend(BaseVoiceBackend):
    backend_id = "mock"

    def compile(self, score: PerformanceScore, out_dir: Path) -> VoiceArtifact:
        audio_dir = Path(out_dir) / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        clock = estimate_clock_from_score(score)

        robot_wav = audio_dir / "robot_16k.wav"
        stage_wav = audio_dir / "stage_24k.wav"
        meta_16k = _write_synthetic_wav(robot_wav, clock, sample_rate=16000)
        _write_synthetic_wav(stage_wav, clock, sample_rate=24000)

        clock_path = audio_dir / "acoustic_clock.json"
        clock_path.write_text(json.dumps(clock.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        return VoiceArtifact(
            backend=self.backend_id,
            stage_wav_path=str(stage_wav),
            robot_wav_path=str(robot_wav),
            sample_rate=16000,
            pcm_sha256=meta_16k["pcm_sha256"],
            clock=clock,
            extra_files={"clock_json": str(clock_path)},
        )


class SapiSsmlBridgeBackend(BaseVoiceBackend):
    """Bridges `PerformanceScore` to `poetry_agent.recitation.to_ssml` without altering poem text."""

    backend_id = "sapi_ssml"

    def compile(self, score: PerformanceScore, out_dir: Path) -> VoiceArtifact:
        audio_dir = Path(out_dir) / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        clock = estimate_clock_from_score(score)

        poem_view = {"title": score.title, "lines": [r.display_text for r in score.line_scores]}
        recitation_plan = {
            "delivery": score.global_tone,
            "line_plans": [
                {
                    "segments": [
                        {
                            "text": r.display_text,
                            "pause_ms": min(2000, max(0, r.voice.gap_after_ms)),
                            "rate_percent": r.voice.rate_percent,
                            "pitch_st": 0,
                            "volume": max(65, min(95, int(round(108 + r.voice.target_db)))),
                            "reason": r.note or r.role,
                        }
                    ]
                }
                for r in score.line_scores
            ],
        }
        aliases: dict[str, str] = {}
        for r in score.line_scores:
            aliases.update(r.voice.pronunciation_fixes)

        ssml_text = to_ssml(poem_view, recitation_plan, flat=False, pronunciation_aliases=aliases)
        ssml_path = audio_dir / "expressive.ssml"
        ssml_path.write_text(ssml_text, encoding="utf-8")

        clock_path = audio_dir / "acoustic_clock.json"
        clock_path.write_text(json.dumps(clock.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        return VoiceArtifact(
            backend=self.backend_id,
            stage_wav_path=None,
            robot_wav_path=None,
            sample_rate=16000,
            pcm_sha256=None,
            clock=clock,
            extra_files={"ssml": str(ssml_path), "clock_json": str(clock_path)},
        )


class CosyVoiceConfigBackend(BaseVoiceBackend):
    """Exports CosyVoice2 stage synthesis config compatible with `recitation/configs/poem_qiuye.json`."""

    backend_id = "cosyvoice_config"

    def compile(self, score: PerformanceScore, out_dir: Path) -> VoiceArtifact:
        audio_dir = Path(out_dir) / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        clock = estimate_clock_from_score(score)

        fixes: dict[str, list[str]] = {}
        tts_lines: list[str] = []
        display_lines: list[str] = []
        for r in score.line_scores:
            display_lines.append(r.display_text)
            tts_lines.append(_apply_pronunciation_fixes(r.display_text, r.voice.pronunciation_fixes))
            for k, v in r.voice.pronunciation_fixes.items():
                fixes[k] = [v, "context-alias"]

        cfg = {
            "title": score.title,
            "genre": score.genre,
            "tone": score.global_tone,
            "lines": tts_lines,
            "display_lines": display_lines,
            "pronunciation_fixes": fixes,
            "instruct": score.line_scores[0].voice.instruct if score.line_scores else score.global_tone,
            "target_seconds": [r.voice.target_seconds for r in score.line_scores],
            "gap_ms": [r.voice.gap_after_ms for r in score.line_scores],
            "gap_scale": 1.0,
            "target_db": [r.voice.target_db for r in score.line_scores],
            "inhale_line_indices": [r.line_index for r in score.line_scores if r.voice.inhale_before],
            "head_silence_s": score.head_silence_s,
            "room_tone_db": -58.0,
            "peak_db": -2.0,
        }
        cfg_path = audio_dir / "cosyvoice_stage_config.json"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        clock_path = audio_dir / "acoustic_clock.json"
        clock_path.write_text(json.dumps(clock.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        return VoiceArtifact(
            backend=self.backend_id,
            stage_wav_path=None,
            robot_wav_path=None,
            sample_rate=24000,
            pcm_sha256=None,
            clock=clock,
            extra_files={"cosyvoice_config": str(cfg_path), "clock_json": str(clock_path)},
        )


register_voice_backend("mock", MockVoiceBackend)
register_voice_backend("sapi_ssml", SapiSsmlBridgeBackend)
register_voice_backend("cosyvoice_config", CosyVoiceConfigBackend)
