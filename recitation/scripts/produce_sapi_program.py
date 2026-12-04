"""Self-contained SAPI and offline mock recitation audio producer for VerseForge.

Supports:
1. Windows SAPI (Microsoft Huihui Desktop / zh-* fallback) with optional DeepSeek
   delivery planning and deterministic rule-based offline fallback.
2. Pure-Python stdlib mock harmonic audio synthesis (`--mock` / `produce_mock_program_audio`)
   for zero-cost offline end-to-end testing and pipeline verification.
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poetry_agent.audio_pcm import convert_wav
from poetry_agent.recitation import deliberate_delivery, plan_recitation, to_ssml, validate_plan


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getcomptype()) != (16000, 1, 2, "NONE"):
            raise ValueError("Audio line must be 16kHz mono 16-bit PCM")
        frames = w.getnframes()
        pcm = w.readframes(frames)
        if not frames or len(pcm) != frames * 2:
            raise ValueError("Empty or truncated synthesized line")
    return pcm


def speech_bounds(pcm, rate=16000):
    """Measure actual PCM speech extent using upstream timeline's -45dB/20ms rule."""
    samples = array.array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    hop = int(0.02 * rate)
    active = []
    for begin in range(0, len(samples), hop):
        window = samples[begin:begin + hop]
        rms = math.sqrt(sum(v * v for v in window) / len(window)) / 32768
        if 20 * math.log10(rms + 1e-12) >= -45:
            active.append(begin)
    if not active:
        raise ValueError("No audible speech found in synthesized line")
    return active[0] / rate, min(len(samples), active[-1] + hop) / rate


def _spoken_lines(poem: dict) -> tuple[dict, list[str]]:
    raw_lines = poem.get("display_lines", poem.get("lines"))
    if not isinstance(poem.get("title"), str) or not poem["title"].strip() or not isinstance(raw_lines, list):
        raise ValueError("Poem JSON requires title and lines")
    spoken = [str(line).strip() for line in raw_lines if isinstance(line, str) and str(line).strip()]
    if not spoken:
        raise ValueError("Poem JSON has no non-empty spoken lines")
    normalized_poem = {"title": poem["title"].strip(), "lines": spoken}
    return normalized_poem, spoken


def _rule_delivery_plan(poem: dict, genre: str) -> dict:
    """Deterministic fallback delivery plan covering every line verbatim."""
    lines = poem["lines"]
    line_plans = []
    total = len(lines)
    for idx, line in enumerate(lines):
        pause_ms = 1800 if idx == total - 1 else (1200 if genre != "modern" else 850)
        line_plans.append({
            "segments": [{
                "text": line,
                "pause_ms": pause_ms,
                "rate_percent": -12 if genre != "modern" else -8,
                "pitch_st": 0,
                "volume": 85,
                "reason": "规则朗诵节奏（无外网或离线回退）",
            }]
        })
    plan = {"delivery": "规则兜底平稳朗诵", "line_plans": line_plans}
    validate_plan(poem, plan)
    return {"poem": poem, "genre": genre, "plan": plan, "delivery_profile": "rule-fallback", "pronunciation_aliases": {}}


def _build_delivery_record(poem: dict, *, genre: str, offline: bool = False) -> dict:
    if not offline:
        try:
            from poetry_agent.client import DeepSeekClient, load_env
            from poetry_agent.runtime_budget import BudgetedClient

            load_env(ROOT / ".env")
            client = BudgetedClient(DeepSeekClient(), 60, 2)
            record = plan_recitation(poem, genre, client)
            record["plan"] = deliberate_delivery(poem, record["plan"], genre)
            record["delivery_profile"] = "deliberate"
            record.setdefault("pronunciation_aliases", {})
            return record
        except Exception as exc:
            print(f"[warn] DeepSeek 朗读导演不可用（{exc}），已回退到规则朗读节奏。", file=sys.stderr, flush=True)
    return _rule_delivery_plan(poem, genre)


def produce_mock_program_audio(poem_path, output, *, genre="modern") -> dict:
    """Synthesize audible pure-Python 16kHz mono PCM WAV + face_timeline.json without external TTS."""
    poem_path = Path(poem_path).resolve()
    source = json.loads(poem_path.read_text(encoding="utf-8-sig"))
    raw_poem = source.get("poem", source)
    poem, spoken = _spoken_lines(raw_poem)

    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output directory must be empty; new audio never overwrites existing recordings")
    out.mkdir(parents=True, exist_ok=True)
    line_dir = out / "lines"
    line_dir.mkdir(exist_ok=True)

    rate = 16000
    lead_silence = b"\0" * (rate * 2 * 1)  # 1.0s intro silence
    gap_silence = b"\0" * int(rate * 2 * 0.45)
    pcm = bytearray(lead_silence)
    onsets, measured_lines = [], []

    for index, text in enumerate(spoken):
        han_count = max(4, len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text)))
        dur_s = min(2.2, max(0.85, 0.45 + 0.08 * han_count))
        n_samples = int(rate * dur_s)
        base_freq = 185.0 + (index % 4) * 18.0
        buf = array.array("h")
        syllables = max(2, min(8, han_count))
        for i in range(n_samples):
            t = i / rate
            # Smooth syllable envelope well above -45dB
            syll_phase = (t / dur_s) * syllables
            env = math.sin(math.pi * min(1.0, (syll_phase % 1.0))) ** 0.65
            fade = min(1.0, t / 0.03, (dur_s - t) / 0.03)
            val = (
                0.55 * math.sin(2 * math.pi * base_freq * t)
                + 0.25 * math.sin(2 * math.pi * (base_freq * 2.0) * t)
                + 0.12 * math.sin(2 * math.pi * (base_freq * 3.0) * t)
            )
            sample = int(max(-30000, min(30000, val * env * fade * 11500)))
            buf.append(sample)
        if sys.byteorder != "little":
            buf.byteswap()
        line_bytes = buf.tobytes()
        wav_file = line_dir / f"line-{index + 1:03d}.source.wav"
        with wave.open(str(wav_file), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(line_bytes)

        offset = len(pcm) / (rate * 2)
        first, last = speech_bounds(line_bytes, rate=rate)
        onsets.append(round(offset + first, 6))
        measured_lines.append({
            "line": text,
            "audio": str(wav_file.relative_to(out)),
            "start_s": round(offset + first, 6),
            "end_s": round(offset + last, 6),
            "file_duration_s": len(line_bytes) / (rate * 2),
            "sha256": hashlib.sha256(wav_file.read_bytes()).hexdigest(),
        })
        pcm.extend(line_bytes)
        if index < len(spoken) - 1:
            pcm.extend(gap_silence)

    pcm.extend(lead_silence)  # 1.0s tail silence
    wav_path = out / "robot_16k.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(pcm))

    duration = len(pcm) / (rate * 2)
    if duration > 180:
        raise ValueError("Synthesized program exceeds the supported 180 seconds")

    timeline = {
        "audio": "robot_16k.wav",
        "duration": duration,
        "onsets": onsets,
        "lines": list(spoken),
        "line_end": measured_lines[-1]["end_s"],
        "cues": [],
        "measurement": {
            "method": "mock harmonic cadence PCM + -45dB / 20ms speech detection",
            "audio_sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(),
            "lines": measured_lines,
        },
    }
    write_json(out / "face_timeline.json", timeline)
    report = {
        "status": "new_audio_generated",
        "engine": "mock-harmonic-pcm",
        "voice": "mock-synth-16k",
        "cosyvoice_clone": False,
        "title": poem["title"],
        "poem_source": str(poem_path),
        "poem_sha256": hashlib.sha256(poem_path.read_bytes()).hexdigest(),
        "audio": str(wav_path),
        "duration_s": duration,
        "onsets": onsets,
        "face_timeline": str(out / "face_timeline.json"),
        "old_poem_audio_reused": False,
        "line_measurements": measured_lines,
        "physical_playback_performed": False,
        "listening_verified": False,
    }
    write_json(out / "audio_report.json", report)
    return report


def produce(poem_path, output, *, genre="gushi", offline=False):
    poem_path = Path(poem_path).resolve()
    source = json.loads(poem_path.read_text(encoding="utf-8-sig"))
    raw_poem = source.get("poem", source)
    poem, spoken = _spoken_lines(raw_poem)

    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output directory must be empty; new audio never overwrites existing recordings")
    out.mkdir(parents=True, exist_ok=True)
    plan_dir = out / "plan"
    plan_dir.mkdir(parents=True, exist_ok=True)

    print("Preparing delivery plan for the poem", flush=True)
    record = _build_delivery_record(poem, genre=genre, offline=offline)
    write_json(plan_dir / "poem.plan.json", record)
    validate_plan(poem, record["plan"])

    line_dir = out / "lines"
    line_dir.mkdir()
    for index, (text, row) in enumerate(zip(spoken, record["plan"]["line_plans"])):
        ssml = to_ssml(
            {"title": poem["title"], "lines": [text]},
            {"line_plans": [row]},
            pronunciation_aliases=record.get("pronunciation_aliases", {}),
        )
        (line_dir / f"line-{index + 1:03d}.ssml").write_text(ssml, encoding="utf-8")

    powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not powershell:
        raise RuntimeError("SAPI renderer requires Windows PowerShell")
    ps_script = Path(__file__).resolve().parent / "render_sapi_lines.ps1"
    if not ps_script.is_file():
        raise FileNotFoundError(f"Missing SAPI render script: {ps_script}")

    print("Synthesizing per-line Windows SAPI audio", flush=True)
    with (out / "synthesis-console.txt").open("w", encoding="utf-8") as console:
        subprocess.run(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), "-Folder", str(line_dir)],
            cwd=ROOT,
            check=True,
            stdout=console,
            stderr=subprocess.STDOUT,
        )

    pcm = bytearray(b"\0" * (16000 * 2 * 2))
    onsets, measured_lines = [], []
    for index, text in enumerate(spoken):
        raw_wav = line_dir / f"line-{index + 1:03d}.raw.wav"
        wav_path = line_dir / f"line-{index + 1:03d}.source.wav"
        if not raw_wav.is_file():
            raise FileNotFoundError(f"SAPI did not emit audio for line {index + 1}: {raw_wav}")
        convert_wav(raw_wav, wav_path, gain=1.4, target_rate=16000)
        data = read_wav(wav_path)
        offset = len(pcm) / 32000
        first, last = speech_bounds(data)
        onsets.append(round(offset + first, 6))
        measured_lines.append({
            "line": text,
            "audio": str(wav_path.relative_to(out)),
            "start_s": round(offset + first, 6),
            "end_s": round(offset + last, 6),
            "file_duration_s": len(data) / 32000,
            "sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(),
        })
        pcm.extend(data)
    pcm.extend(b"\0" * (16000 * 2 * 2))
    wav_path = out / "robot_16k.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(pcm))
    duration = len(pcm) / 32000
    if duration > 180:
        raise ValueError("Synthesized program exceeds the supported 180 seconds")
    timeline = {
        "audio": "robot_16k.wav",
        "duration": duration,
        "onsets": onsets,
        "lines": list(spoken),
        "line_end": measured_lines[-1]["end_s"],
        "cues": [],
        "measurement": {
            "method": "actual per-line PCM boundary plus -45dB / 20ms speech detection",
            "audio_sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(),
            "lines": measured_lines,
        },
    }
    write_json(out / "face_timeline.json", timeline)
    report = {
        "status": "new_audio_generated",
        "engine": "existing Windows SAPI renderer",
        "voice": "Microsoft Huihui Desktop",
        "cosyvoice_clone": False,
        "title": poem["title"],
        "poem_source": str(poem_path),
        "poem_sha256": hashlib.sha256(poem_path.read_bytes()).hexdigest(),
        "audio": str(wav_path),
        "duration_s": duration,
        "onsets": onsets,
        "face_timeline": str(out / "face_timeline.json"),
        "old_poem_audio_reused": False,
        "face_semantics": "empty cues intentionally require this new poem's API planning",
        "delivery_profile": record.get("delivery_profile"),
        "line_measurements": measured_lines,
        "physical_playback_performed": False,
        "listening_verified": False,
    }
    write_json(out / "audio_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description="Self-contained SAPI or mock recitation chain for a poem")
    p.add_argument("--poem", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--genre", default="gushi")
    p.add_argument("--offline", action="store_true", help="Skip API delivery planning and use rule timing")
    p.add_argument("--mock", action="store_true", help="Synthesize deterministic mock harmonic PCM audio")
    a = p.parse_args(argv)
    if a.mock:
        report = produce_mock_program_audio(a.poem, a.out, genre=a.genre)
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    else:
        produce(a.poem, a.out, genre=a.genre, offline=a.offline)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
