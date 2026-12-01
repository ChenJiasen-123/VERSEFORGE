"""Run the repository's existing SAPI recitation chain for a supplied new poem.

One recorded API delivery plan -> existing SSML -> existing Windows renderer ->
per-line PCM concatenation and measured onsets. No robot commands are sent.
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from poetry_agent.recitation import to_ssml, validate_plan


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getcomptype()) != (16000, 1, 2, "NONE"):
            raise ValueError("SAPI renderer must emit 16kHz mono 16-bit PCM")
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
    hop = int(.02 * rate)
    active = []
    for begin in range(0, len(samples), hop):
        window = samples[begin:begin + hop]
        rms = math.sqrt(sum(v * v for v in window) / len(window)) / 32768
        if 20 * math.log10(rms + 1e-12) >= -45:
            active.append(begin)
    if not active:
        raise ValueError("No audible speech found in synthesized line")
    return active[0] / rate, min(len(samples), active[-1] + hop) / rate


def produce(poem_path, output, *, genre="gushi", planning_python=sys.executable):
    poem_path = Path(poem_path).resolve()
    source = json.loads(poem_path.read_text(encoding="utf-8-sig"))
    poem = source.get("poem", source)
    if not isinstance(poem.get("title"), str) or not isinstance(poem.get("lines"), list):
        raise ValueError("Poem JSON requires title and lines")
    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output directory must be empty; new audio never overwrites existing recordings")
    out.mkdir(parents=True, exist_ok=True)
    plan_dir = out / "plan"
    prepare = [planning_python, str(ROOT / "prepare_recitation.py"), "--poem", str(poem_path),
               "--genre", genre, "--out", str(plan_dir), "--delivery-profile", "deliberate"]
    print("Preparing one recorded delivery plan for the new poem", flush=True)
    with (out / "planning-console.txt").open("w", encoding="utf-8") as console:
        subprocess.run(prepare, cwd=ROOT, check=True, stdout=console, stderr=subprocess.STDOUT)
    record = json.loads((plan_dir / "poem.plan.json").read_text(encoding="utf-8"))
    if record["poem"] != source:
        raise ValueError("Recorded delivery plan is not bound to the supplied poem")
    validate_plan(poem, record["plan"])
    line_dir = out / "lines"
    line_dir.mkdir()
    for index, (text, row) in enumerate(zip(poem["lines"], record["plan"]["line_plans"])):
        ssml = to_ssml({"title": poem["title"], "lines": [text]},
                       {"line_plans": [row]}, pronunciation_aliases=record.get("pronunciation_aliases", {}))
        (line_dir / f"line-{index + 1:03d}.ssml").write_text(ssml, encoding="utf-8")
    powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not powershell:
        raise RuntimeError("Existing SAPI renderer requires Windows PowerShell")
    print("Synthesizing brand-new per-line Microsoft Huihui Desktop audio", flush=True)
    with (out / "synthesis-console.txt").open("w", encoding="utf-8") as console:
        subprocess.run([powershell, "-NoProfile", "-File", str(ROOT / "render_recitation.ps1"),
                        "-Folder", str(line_dir), "-SampleRate", "16000"],
                       cwd=ROOT, check=True, stdout=console, stderr=subprocess.STDOUT)
    pcm = bytearray(b"\0" * (16000 * 2 * 2))
    onsets, measured_lines = [], []
    for index, text in enumerate(poem["lines"]):
        wav_path = line_dir / f"line-{index + 1:03d}.source.wav"
        data = read_wav(wav_path)
        offset = len(pcm) / 32000
        first, last = speech_bounds(data)
        onsets.append(round(offset + first, 6))
        measured_lines.append({"line": text, "audio": str(wav_path.relative_to(out)),
                               "start_s": round(offset + first, 6), "end_s": round(offset + last, 6),
                               "file_duration_s": len(data) / 32000,
                               "sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest()})
        pcm.extend(data)
    pcm.extend(b"\0" * (16000 * 2 * 2))
    wav_path = out / "robot_16k.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(pcm))
    duration = len(pcm) / 32000
    if duration > 180:
        raise ValueError("Synthesized program exceeds the supported 180 seconds")
    timeline = {"audio": "robot_16k.wav", "duration": duration, "onsets": onsets,
                "lines": list(poem["lines"]), "line_end": measured_lines[-1]["end_s"],
                "cues": [], "measurement": {"method": "actual per-line PCM boundary plus -45dB / 20ms speech detection",
                    "audio_sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(), "lines": measured_lines}}
    write_json(out / "face_timeline.json", timeline)
    report = {"status": "new_audio_generated", "engine": "existing Windows SAPI renderer",
              "voice": "Microsoft Huihui Desktop", "cosyvoice_clone": False,
              "title": poem["title"], "poem_source": str(poem_path),
              "poem_sha256": hashlib.sha256(poem_path.read_bytes()).hexdigest(),
              "audio": str(wav_path), "duration_s": duration, "onsets": onsets,
              "face_timeline": str(out / "face_timeline.json"), "old_poem_audio_reused": False,
              "face_semantics": "empty cues intentionally require this new poem's API planning",
              "planning_command": prepare, "line_measurements": measured_lines,
              "physical_playback_performed": False, "listening_verified": False}
    write_json(out / "audio_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description="Existing API→SAPI→measured-onsets recitation chain for a new poem")
    p.add_argument("--poem", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--genre", default="gushi")
    a = p.parse_args(argv)
    produce(a.poem, a.out, genre=a.genre)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
