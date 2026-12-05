"""Export the approved native IndexTTS voice as robot audio and measured anchors."""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import wave

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, asset_path, read_json, validate_plan, voice_config
from poetry_agent.audio_pcm import convert_wav


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def source_poem(path):
    value = read_json(path)
    poem = value.get("poem", value)
    title = poem.get("title")
    lines = poem.get("display_lines", poem.get("lines"))
    if not isinstance(title, str) or not title.strip() or not isinstance(lines, list):
        raise ValueError("Poem JSON requires title and lines")
    if any(not isinstance(line, str) or "\n" in line or "\r" in line for line in lines):
        raise ValueError("Poem lines must be single-line strings")
    display = [line for line in lines if line.strip()]
    if not 1 <= len(display) <= 30:
        raise ValueError("The approved native voice supports 1..30 spoken lines per plan")
    fixes = poem.get("pronunciation_fixes", {})
    if not isinstance(fixes, dict):
        raise ValueError("pronunciation_fixes must be a dictionary")
    spoken = list(display)
    for original, alias in fixes.items():
        alias = alias[0] if isinstance(alias, list) and alias else alias
        if not isinstance(original, str) or not original or not isinstance(alias, str) or not alias:
            raise ValueError("Pronunciation aliases must be nonempty strings")
        spoken = [line.replace(original, alias) for line in spoken]
    return {"title": title, "display_lines": display, "lines": spoken, "pronunciation_fixes": fixes}


def native_plan(poem, voice_id=None):
    voice = voice_config(voice_id)
    return validate_plan({"title": poem["title"], "voice": voice["id"], "lines": [
        {"text": text, "spoken": spoken, "register": voice["default_register"],
         "expression": voice["default_expression"], "seed": voice["default_seed"],
         "emo_alpha": voice["default_emo_alpha"], "duration_factor": voice["default_duration_factor"]}
        for text, spoken in zip(poem["display_lines"], poem["lines"])]}, voice_id)


def inspect_resources(voice_id=None):
    voice = voice_config(voice_id)
    model = asset_path(voice["model_dir"])
    engine = asset_path(voice["engine_dir"])
    lock = read_json(ROOT / "runtime/model.lock.json")
    missing = [str(model / row["path"]) for row in lock["files"]
               if not (model / row["path"]).is_file() or (model / row["path"]).stat().st_size != row["bytes"]]
    if not (engine / ".venv/pyvenv.cfg").is_file():
        missing.append(str(engine / ".venv/pyvenv.cfg"))
    return {"voice": voice["id"], "engine": voice["engine"], "ready": not missing, "missing": missing}


def learned_plan(poem_path, out, voice_id=None):
    from plan_recitation import create_plan
    from poetry_agent.client import DeepSeekClient, load_env
    load_env(REPO / '.env')
    return create_plan(poem_path, DeepSeekClient(), out / 'delivery-plan.json', voice_id=voice_id)


def speech_bounds(path):
    with wave.open(str(path), "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2 or stream.getcomptype() != "NONE":
            raise ValueError("Native takes must be mono PCM16 WAV")
        rate = stream.getframerate()
        samples = array.array("h", stream.readframes(stream.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    hop, active = max(1, round(.02 * rate)), []
    for begin in range(0, len(samples), hop):
        window = samples[begin:begin + hop]
        rms = math.sqrt(sum(v * v for v in window) / len(window)) / 32768
        if 20 * math.log10(rms + 1e-12) >= -45:
            active.append(begin)
    if not active:
        raise ValueError("No audible speech found in native take")
    return active[0] / rate, min(len(samples), active[-1] + hop) / rate, len(samples) / rate, rate


def export_program_audio(poem, plan, result, out, voice_id=None):
    """Resample once for transport; derive anchors from the exact assembled takes."""
    voice = voice_config(voice_id)
    robot = out / "robot_16k.wav"
    pitch = float(voice.get("default_pitch_semitones", 0.0))
    peak = voice.get("default_peak_target")
    meta = convert_wav(result["output"], robot, gain=0.75, target_rate=16000,
                       pitch_semitones=pitch, peak_target=peak)
    f = 2 ** (pitch / 12)
    onsets, ends = [], []
    rate = result["sample_rate"]
    offset = round(float(plan.get("head_seconds", .7)) * rate)
    if len(result["lines"]) != len(plan["lines"]):
        raise ValueError("Native synthesis returned the wrong number of takes")
    for line, row in zip(plan["lines"], result["lines"]):
        start, end, seconds, take_rate = speech_bounds(row["take"])
        if take_rate != rate:
            raise ValueError("Native take rate differs from assembled master")
        onsets.append(round((offset / rate + start) / f, 6))
        ends.append(round((offset / rate + end) / f, 6))
        offset += round(seconds * rate) + round(float(line.get("gap_seconds", 1.5)) * rate)
    duration = meta["duration_seconds"]
    if abs(offset / rate / f - duration) > 1 / 16000 or ends[-1] > duration:
        raise ValueError("Native take timing differs from resampled audio")
    timeline = {"audio": robot.name, "duration": duration, "onsets": onsets, "ends": ends,
                "lines": poem["lines"], "line_end": ends[-1], "cues": [],
                "measurement": {"method": "native take PCM speech bounds (-45 dB, 20 ms); exact assembly offsets",
                                "master_sha256": hashlib.sha256(Path(result["output"]).read_bytes()).hexdigest(),
                                "pitch_semitones": pitch, "peak_target": peak}}
    dump(out / "poem.json", poem)
    dump(out / "face_timeline.json", timeline)
    report = {"status": "generated", "voice": voice["id"], "engine": "IndexTTS-2.5",
              "title": poem["title"], "audio": robot.name, "duration_s": duration,
              "onsets": onsets, "ends": ends, "audio_sha256": hashlib.sha256(robot.read_bytes()).hexdigest(),
              "native_processing": result["processing"],
              "transport_processing": f"PCM resampling to 16000 Hz; pitch +{pitch}半音; peak {peak}",
              "face_cues_status": "needs_poem_specific_planning", "physical_sync_verified": False}
    dump(out / "audio_report.json", report)
    return report


def produce(poem_path, output, *, plan_path=None, replay=False, device="cpu", threads=8, voice='xiamu-poetry'):
    if plan_path:
        plan = validate_plan(read_json(plan_path), voice)
        display = [line.get("text", line.get("spoken")) for line in plan["lines"]]
        poem = {"title": plan["title"], "display_lines": display, "lines": display}
        if poem_path and source_poem(poem_path)["display_lines"] != display:
            raise ValueError("Native plan belongs to a different poem")
    else:
        if not poem_path:
            raise ValueError("--poem or --plan is required")
        poem = source_poem(poem_path)
        plan = None
    if replay and (plan is None or not all(line.get("approved_audio") for line in plan["lines"])):
        raise ValueError("Replay requires an explicitly approved take for every line")
    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Audio output directory must be empty; existing recordings are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    if plan is None:
        plan = learned_plan(poem_path, out, voice_id=voice)
    plan_file = out / "native-plan.json"
    dump(plan_file, plan)
    command = [sys.executable, str(ROOT / "scripts/synthesize.py"), "--plan", str(plan_file),
               "--output-dir", str(out / "native"), "--device", device, "--threads", str(threads),
               "--voice", voice]
    command.append("--replay" if replay else "--fresh")
    subprocess.run(command, check=True)
    result = read_json(out / "native/manifest.json")
    result.setdefault("output", str(out / "native/performance.wav"))
    return export_program_audio(poem, plan, result, out, voice_id=voice)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--poem", type=Path)
    parser.add_argument("--plan", type=Path, help="Optional native expression plan for the same poem")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--genre", default="gushi", help="Poem metadata")
    parser.add_argument("--voice", choices=["xiamu-poetry", "dongqing"], default="xiamu-poetry",
                        help="音色（xiamu-poetry / dongqing）")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--replay", action="store_true", help="Export explicitly approved takes without loading a model")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        result = inspect_resources(args.voice)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ready"] else 2
    if not args.out or not (args.poem or args.plan):
        parser.error("--out and --poem or --plan are required")
    print(json.dumps(produce(args.poem, args.out, plan_path=args.plan, replay=args.replay,
                             device=args.device, threads=args.threads, voice=args.voice), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
