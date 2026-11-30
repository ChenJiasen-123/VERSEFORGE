"""Parameterize the upstream recitation chain for a new poem, without old audio reuse.

The synthesis/selection and mixing algorithms remain read_poem9/build_stage3;
this runner supplies a poem and per-program paths and measures the resulting WAV.
No robot connection, microphone playback, or external API is performed here.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def source_poem(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    poem = value.get("poem", value)
    title = poem.get("title")
    lines = poem.get("display_lines", poem.get("lines"))
    if not isinstance(title, str) or not title.strip() or not isinstance(lines, list):
        raise ValueError("new poem needs title and lines")
    if any(not isinstance(line, str) or "\n" in line or "\r" in line for line in lines):
        raise ValueError("poem lines must be single-line strings")
    display = [line for line in lines if line.strip()]
    if not 1 <= len(display) <= 64 or any(len(line) > 120 for line in display):
        raise ValueError("poem must have 1..64 spoken lines of at most 120 characters")
    fixes = poem.get("pronunciation_fixes", {})
    if not isinstance(fixes, dict):
        raise ValueError("pronunciation_fixes must be a dictionary")
    spoken = list(display)
    for original, alias in fixes.items():
        alias = alias[0] if isinstance(alias, list) and alias else alias
        if not isinstance(original, str) or not original or not isinstance(alias, str) or not alias:
            raise ValueError("pronunciation aliases must be nonempty strings")
        spoken = [line.replace(original, alias) for line in spoken]
    return {"title": title, "genre": poem.get("genre", value.get("genre", "gushi")),
            "display_lines": display, "lines": spoken, "pronunciation_fixes": fixes}


def inspect_resources(model, cosyvoice, prompt, ffmpeg):
    modules = {}
    for name in ("torch", "torchaudio", "numpy", "soundfile"):
        spec = importlib.util.find_spec(name)
        modules[name] = bool(spec)
    ff = shutil.which(str(ffmpeg)) or (str(Path(ffmpeg).resolve()) if Path(ffmpeg).is_file() else None)
    code = Path(cosyvoice) / "cosyvoice/cli/cosyvoice.py"
    configs = [name for name in ("cosyvoice.yaml", "cosyvoice2.yaml", "cosyvoice3.yaml") if (Path(model) / name).is_file()]
    required_weights = [name for name in ("llm.pt", "flow.pt", "hift.pt") if (Path(model) / name).is_file()]
    missing = ["Python module " + name for name, found in modules.items() if not found]
    if not code.is_file():
        missing.append("CosyVoice repository: " + str(code))
    if not configs or len(required_weights) != 3:
        missing.append("complete CosyVoice model config and llm/flow/hift weights: " + str(model))
    if not Path(prompt).is_file():
        missing.append("reference voice WAV: " + str(prompt))
    if not ff:
        missing.append("ffmpeg executable")
    return {"python": sys.executable, "python_version": sys.version.split()[0], "modules": modules,
            "cosyvoice": str(Path(cosyvoice)), "model": str(Path(model)), "model_configs": configs,
            "weight_files": required_weights, "prompt": str(Path(prompt)), "ffmpeg": ff,
            "ready": not missing, "missing": missing}


def produce(poem_path, output, *, model, cosyvoice, prompt, ffmpeg, instruct,
            tempo=.85, gap_ms=1800, seeds=(1234, 7, 99), threads=8):
    poem = source_poem(poem_path)
    resources = inspect_resources(model, cosyvoice, prompt, ffmpeg)
    if not resources["ready"]:
        raise RuntimeError("Missing recitation prerequisites: " + "; ".join(resources["missing"]))
    if not .5 <= tempo <= 1.5 or not 1600 <= gap_ms <= 10000 or not 1 <= threads <= 32:
        raise ValueError("tempo/gap/thread settings outside supported range")
    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("audio output directory must be empty; existing recordings are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "poem.json", poem)
    dump(out / "resources.json", resources)
    # Configure the existing upstream modules before importing their heavy dependencies.
    paths.MODEL_DIR, paths.COSYVOICE_DIR, paths.PROMPT = Path(model), Path(cosyvoice), Path(prompt)
    paths.WORK, paths.FFMPEG = out / "work", resources["ffmpeg"]
    import read_poem9 as selector
    import build_stage3 as stage
    import gen_timeline as timeline

    selector.MODEL, selector.PROMPT, selector.FF = str(model), str(prompt), resources["ffmpeg"]
    selector.LINES, selector.INSTRUCT = poem["lines"], instruct
    selector.OUT = out / "lines"
    selector.OUT.mkdir(exist_ok=True)
    selector.TARGET = [max(2.8, min(7.0, len(line) / 3.0)) for line in poem["lines"]]
    selector.GAPS = [gap_ms] * len(poem["lines"])
    selector.SEEDS = list(seeds)
    selector.MIN_S, selector.MAX_S = 1.0, 12.0
    import torch
    original_threads = torch.set_num_threads
    def set_threads(_):
        return original_threads(threads)
    torch.set_num_threads = set_threads
    try:
        selector.main()
    finally:
        torch.set_num_threads = original_threads

    stage.ROOT, stage.SRC, stage.FF = out / "work", selector.OUT, resources["ffmpeg"]
    stage.LINES = poem["lines"]
    stage.TEMPO, stage.GAPS, stage.GAP_SCALE = tempo, [gap_ms] * len(poem["lines"]), 1.0
    stage.TARGET_DB = [-23.0] * len(poem["lines"])
    old_argv = sys.argv
    sys.argv = ["build_stage3.py", "--out", str(out / "stage"), "--no-breath"]
    try:
        stage.main()
    finally:
        sys.argv = old_argv
    master = out / "stage/master_24k.wav"
    robot = out / "robot_16k.wav"
    subprocess.run([resources["ffmpeg"], "-nostdin", "-y", "-i", str(master),
                    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(robot)],
                   check=True, capture_output=True)
    timeline.AUDIO = master
    onsets, end, duration = timeline.measure()
    if len(onsets) != len(poem["lines"]):
        raise ValueError(f"measured {len(onsets)} audio onsets but poem has {len(poem['lines'])} lines; inspect the new audio before packaging")
    measured = {"audio": "robot_16k.wav", "duration": duration, "onsets": onsets,
                "lines": poem["lines"], "line_end": end, "cues": [],
                "measurement": {"method": "upstream gen_timeline.measure on new master_24k.wav",
                                "master_sha256": hashlib.sha256(master.read_bytes()).hexdigest()}}
    dump(out / "face_timeline.json", measured)
    selection = json.loads((selector.OUT / "table.json").read_text(encoding="utf-8"))
    report = {"status": "generated", "title": poem["title"], "new_poem_source": str(Path(poem_path).resolve()),
              "poem_source_sha256": hashlib.sha256(Path(poem_path).read_bytes()).hexdigest(),
              "reference_sha256": hashlib.sha256(Path(prompt).read_bytes()).hexdigest(),
              "instruct": instruct, "tempo": tempo, "gap_ms": gap_ms, "seeds": list(seeds),
              "duration_s": duration, "onsets": onsets, "selected_lines": selection,
              "audio": str(robot), "master": str(master), "timeline": str(out / "face_timeline.json"),
              "face_cues_status": "needs_new_poem_semantic_planning", "old_poem_audio_reused": False}
    dump(out / "audio_report.json", report)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description="Reuse upstream CosyVoice selection/mixing for a new poem")
    p.add_argument("--poem", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--model", type=Path, default=paths.MODEL_DIR)
    p.add_argument("--cosyvoice", type=Path, default=paths.COSYVOICE_DIR)
    p.add_argument("--prompt", type=Path, default=paths.PROMPT)
    p.add_argument("--ffmpeg", default=paths.FFMPEG)
    p.add_argument("--instruct", default="自然、舒缓而有古意，按诗句轻重停连，不夸张，不唱诵")
    p.add_argument("--tempo", type=float, default=.85)
    p.add_argument("--gap-ms", type=int, default=1800)
    p.add_argument("--threads", type=int, default=8)
    p.add_argument("--seeds", default="1234,7,99")
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    if a.check:
        report = inspect_resources(a.model, a.cosyvoice, a.prompt, a.ffmpeg)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ready"] else 2
    if not a.poem or not a.out:
        p.error("--poem and --out required for synthesis")
    report = produce(a.poem, a.out, model=a.model, cosyvoice=a.cosyvoice, prompt=a.prompt,
                     ffmpeg=a.ffmpeg, instruct=a.instruct, tempo=a.tempo, gap_ms=a.gap_ms,
                     seeds=tuple(int(v) for v in a.seeds.split(",")), threads=a.threads)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
