"""Portable, hash-locked programs built around the existing recitation timeline.

Loading on the robot requires only Python's standard library. Build-time imports
of the upstream face director and SDK simulator presets stay in build_program.
"""
from __future__ import annotations

import array
import copy
import hashlib
import html
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sys
import wave

SCHEMA = "vf-robot-program-1"
BODY_CHANNELS = ["left_1", "left_2", "left_3", "left_4", "neck_yaw", "waist",
                 "right_1", "right_2", "right_3", "right_4"]


def defer_body_until_text(body_input, anchors, body_start, duration):
    """Shift a plan as one unit past the spoken title, clipping only its tail."""
    from .body_program import resolve_body_time
    clips = body_input.get('clips', [])
    if not clips:
        return body_input
    starts = [resolve_body_time(clip.get('at', 0), anchors) for clip in clips]
    delay = max(0.0, body_start - min(starts))
    if not delay:
        return body_input
    revised = copy.deepcopy(body_input)
    kept = []
    for clip, at in zip(revised['clips'], starts):
        start = round(at + delay, 6)
        remaining = math.floor((duration - start) * 1e6) / 1e6
        if remaining < .02:
            continue
        clip['at'] = start
        if isinstance(clip.get('duration_s'), (int, float)):
            clip['duration_s'] = min(clip['duration_s'], remaining)
        kept.append(clip)
    revised['clips'] = kept
    return revised


def read_json(path):
    def invalid(value):
        raise ValueError(f"JSON contains a non-finite number: {value}")
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=invalid)


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(value, label, low=0.0, high=180.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be finite and in [{low}, {high}]")
    return float(value)


def vector(value, size, label):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f"{label} must have {size} channels")
    return [number(v, label, 0, 1) for v in value]


def wav_data(path):
    with wave.open(str(path), "rb") as w:
        rate, channels, width, frames = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        if rate not in (16000, 24000) or channels != 1 or width != 2 or w.getcomptype() != "NONE":
            raise ValueError("Audio must be mono 16-bit PCM WAV at 16000 or 24000 Hz")
        number(frames / rate, "audio duration", 0.001, 180)
        pcm = w.readframes(frames)
        if len(pcm) != frames * 2:
            raise ValueError("Truncated audio")
    return pcm, {"sample_rate": rate, "duration_s": frames / rate,
                 "pcm_sha256": hashlib.sha256(pcm).hexdigest()}


def _asset(root, relative):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("Asset paths must be relative POSIX paths")
    p = Path(relative)
    if p.is_absolute() or ":" in relative or ".." in p.parts:
        raise ValueError("Asset path escapes program directory")
    root = Path(root).resolve()
    target = root.joinpath(p)
    for part in [target, *target.parents]:
        if part == root:
            break
        if part.is_symlink():
            raise ValueError("Symlinks are not program assets")
    resolved = target.resolve()
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError(f"Missing or invalid asset: {relative}")
    return resolved


def validate_tracks(program):
    duration = number(program["duration_s"], "program duration", 0.001, 180)
    fps = number(program["fps"], "fps", 1, 60)
    hardware = program.get("hardware", {})
    if not isinstance(hardware, dict) or not isinstance(hardware.get("reviewed_for_hardware", False), bool):
        raise ValueError("Hardware reviewed_for_hardware must be a boolean")
    frames = program["face"]["frames"]
    if not isinstance(frames, list) or not frames:
        raise ValueError("Face track is empty")
    previous = -1.0
    for row in frames:
        t = number(row["t"], "face timestamp", 0, duration)
        if t <= previous:
            raise ValueError("Face timestamps are not strictly increasing")
        if previous >= 0 and t - previous > 1.1 / fps:
            raise ValueError("Face track contains an interframe gap")
        vector(row["positions"], 32, "face positions")
        previous = t
    if frames[0]["t"] != 0 or duration - frames[-1]["t"] > 1.1 / fps:
        raise ValueError("Face track does not cover audio duration")
    if program.get("mouth") is not None:
        # Old packages predate the mouth track; new ones must stay mouth-only.
        from .mouth_program import validate_mouth_program
        validate_mouth_program(program["mouth"], duration, fps)
    body = program["body"]
    if body.get("channels") != BODY_CHANNELS or body.get("neck_owner") not in ("face", "body"):
        raise ValueError("Invalid HAL body channels or neck ownership")
    head_offsets = body.get("head_offsets")
    if head_offsets:
        from .form_catalog import validate_head_events
        validate_head_events(head_offsets, duration)
    end = 0.0
    ids = set()
    for event in body["events"]:
        t = number(event["t"], "body timestamp", 0, duration)
        span = number(event["duration_s"], "body duration", 0.001, duration)
        if t < end - 1e-6 or t + span > duration + 1e-6:
            raise ValueError("Overlapping or out-of-bounds body event")
        if not isinstance(event.get("action_id"), str) or not event["action_id"] or event["action_id"] in ids:
            raise ValueError("Body action IDs must be nonempty and unique")
        ids.add(event["action_id"])
        if event["kind"] == "pose":
            vector(event["positions"], 10, "body positions")
            if head_offsets and not bool((body.get("profile") or {}).get("reviewed_for_hardware", False)):
                neutral = body.get("profile", {}).get("neutral") or [.5] * 10
                if abs(event["positions"][4] - neutral[4]) > 1e-6:
                    raise ValueError("head-offset programs must keep body neck_yaw neutral")
        elif event["kind"] == "action":
            if not isinstance(event.get("action_name"), str) or not event["action_name"].strip():
                raise ValueError("Named action is empty")
        else:
            raise ValueError("Unknown body event kind")
        end = t + span
    if body["events"] and body["neck_owner"] == "body" and head_offsets:
        # Neck yaw is physically shared.  Head offsets may move pitch/tilt, but
        # channel 28 must stay frozen and agree with the body's neutral neck.
        if any(row["positions"][28] != frames[0]["positions"][28] for row in frames):
            raise ValueError("head-offset programs must keep face neck_yaw fixed")
        neutral = body.get("profile", {}).get("neutral") or [.5] * 10
        if abs(frames[0]["positions"][28] - neutral[4]) > 1e-6:
            raise ValueError("frozen face neck_yaw differs from body neutral")
    if body["events"] and body["neck_owner"] == "body" and not head_offsets:
        # Neck yaw is physically shared: compile freezes the face neck channels.
        if any(row["positions"][26:29] != frames[0]["positions"][26:29] for row in frames):
            raise ValueError("Face and body both control the neck")
        face_yaw = frames[0]["positions"][28]
        for event in body["events"]:
            if event["kind"] == "pose" and abs(event["positions"][4] - face_yaw) > 1e-6:
                raise ValueError("Body neck yaw conflicts with the frozen face track")
            if event["kind"] == "action":
                action = body.get("profile", {}).get("actions", {}).get(event["action_name"], {})
                if not action.get("neck_safe"):
                    raise ValueError("Named action is not neck-safe during face playback")
                final = action.get("final_positions")
                if final is not None and abs(final[4] - face_yaw) > 1e-6:
                    raise ValueError("Named action final neck conflicts with face track")
    return program


def load_program(directory):
    """Verify every referenced file and execution contract before returning data."""
    root = Path(directory).resolve()
    manifest = read_json(root / "program_manifest.json")
    if manifest.get("schema") != SCHEMA:
        raise ValueError("Unsupported program schema")
    assets = manifest.get("assets")
    if not isinstance(assets, dict) or not assets:
        raise ValueError("Program asset hashes are missing")
    for relative, expected in assets.items():
        if file_hash(_asset(root, relative)) != expected:
            raise ValueError(f"Asset checksum mismatch: {relative}")
    def checked(relative):
        if relative not in assets:
            raise ValueError(f"Unhashed execution asset: {relative}")
        return _asset(root, relative)
    audio = dict(manifest["audio"])
    path = checked(audio["path"])
    _, meta = wav_data(path)
    for key in ("sample_rate", "pcm_sha256"):
        if audio.get(key) != meta[key]:
            raise ValueError(f"Audio metadata mismatch: {key}")
    if abs(audio["duration_s"] - meta["duration_s"]) > 1e-6 or abs(manifest["duration_s"] - meta["duration_s"]) > 1e-6:
        raise ValueError("Audio duration mismatch")
    audio["path"] = str(path)
    poem = read_json(checked("poem.json"))
    actual_body = hashlib.sha256(json.dumps(poem["lines"], ensure_ascii=False).encode()).hexdigest()
    if actual_body != manifest.get("body_sha256") or poem.get("title") != manifest.get("title"):
        raise ValueError("Poem identity differs from program manifest")
    tracks = manifest["tracks"]
    program = {**manifest, "audio": audio, "face": read_json(checked(tracks["face"])),
               "body": read_json(checked(tracks["body"])), "directory": str(root)}
    program.pop("mouth", None)  # the mouth track is only trusted from its hashed file
    if "mouth" in tracks:
        program["mouth"] = read_json(checked(tracks["mouth"]))
    if "head" in tracks:
        head_track = read_json(checked(tracks["head"]))
        if head_track.get("events") != (program["body"] or {}).get("head_offsets"):
            raise ValueError("head track differs from body.head_offsets")
    validate_tracks(program)
    timeline = read_json(checked("timeline.json"))
    authored_mouth = timeline.get("mouth")
    if ("mouth" in tracks) != (authored_mouth is not None):
        raise ValueError("Program mouth track and authored timeline disagree")
    if authored_mouth is not None:
        from .mouth_program import compile_mouth_program
        expected_mouth = compile_mouth_program(authored_mouth, program["duration_s"], program["fps"])
        if program["mouth"] != expected_mouth:
            raise ValueError("Compiled mouth track differs from authored timeline")
    text = timeline.get("text")
    program["text"] = (character_timeline(text, poem["lines"], program["duration_s"],
                                          audio_sha256=file_hash(path))
                      if isinstance(text, dict) else None)
    from .body_program import compile_body_program
    expected_body = compile_body_program(timeline["body"], timeline["anchors"],
                                        program["duration_s"], program["body"]["profile"])
    if timeline.get("head"):
        expected_body["head_offsets"] = timeline["head"]
    if program["body"] != expected_body:
        raise ValueError("Compiled body track differs from authored timeline/profile")
    if manifest.get("hardware", {}).get("body_enabled") is not bool(expected_body["events"]):
        raise ValueError("Hardware body_enabled differs from body track")
    return program


def _import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def audio_envelope(pcm, rate, fps=30.0):
    """Upstream director's RMS/dB percentile envelope, using stdlib on PCM WAV."""
    samples = array.array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    hop = int(rate / fps)
    levels = []
    for start in range(0, max(hop, len(samples) - hop + 1), hop):
        chunk = samples[start:start + hop]
        rms = math.sqrt(sum(x * x for x in chunk) / max(1, len(chunk))) / 32768
        levels.append(20 * math.log10(rms + 1e-9))
    ordered = sorted(levels)
    def percentile(p):
        pos = (len(ordered) - 1) * p
        lo, hi = int(pos), min(len(ordered) - 1, math.ceil(pos))
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)
    low, high = percentile(.2), percentile(.95)
    return [round(max(0, min(1, (v - low) / max(1e-6, high - low))) ** 1.4, 4) for v in levels]


def character_timeline(text, lines, duration, *, audio_sha256=None):
    """Validate per-character timings and attach line/character indices.

    Accepts the `text_timeline.json` sidecar written by the audio stage
    (`{"chars": [{"char", "start_s", "end_s"}...], "confidence", ...}`) and
    returns a normalized copy whose character sequence matches the spoken poem.
    """
    if not isinstance(text, dict):
        raise ValueError("Character timeline must be an object")
    chars = text.get("chars")
    if not isinstance(chars, list) or not chars:
        raise ValueError("Character timeline requires a nonempty chars list")
    if audio_sha256 is not None and text.get("audio_sha256") not in (None, audio_sha256):
        raise ValueError("Character timeline belongs to a different audio take")
    if "duration" in text and abs(number(text["duration"], "character timeline duration", .001, 180) - duration) > .06:
        raise ValueError("Character timeline duration differs from audio")
    spoken = [line for line in lines if line.strip()]
    expected = [(line_index, char_index, ch)
                for line_index, line in enumerate(spoken)
                for char_index, ch in enumerate(c for c in line if c.isalnum())]
    if len(chars) != len(expected):
        raise ValueError("Character timeline does not match the spoken poem")
    rows = []
    previous = 0.0
    for (line_index, char_index, ch), row in zip(expected, chars):
        if not isinstance(row, dict) or row.get("char") != ch:
            raise ValueError("Character timeline does not match the spoken poem")
        start = number(row.get("start_s"), "character start", 0, duration)
        end = number(row.get("end_s"), "character end", 0, duration + .025)
        if end > duration:
            end = duration
        if not previous - .002 <= start < end:
            raise ValueError("Character timings must increase and have positive spans")
        rows.append({"char": ch, "line_index": line_index, "char_index": char_index,
                     "start_s": start, "end_s": end,
                     **{k: row[k] for k in ("estimated", "seg_index", "pause_after_s") if k in row}})
        previous = end
    spoken_title = text.get("spoken_title")
    title_data = None
    if spoken_title is not None:
        if not isinstance(spoken_title,dict) or not isinstance(spoken_title.get("text"),str):
            raise ValueError("Invalid spoken title")
        title_data=character_timeline({"chars":spoken_title.get("chars"),"confidence":text.get("confidence")},
                                     [spoken_title["text"]],duration)
        if title_data["chars"][-1]["end_s"] > rows[0]["start_s"]:
            raise ValueError("Title overlaps poem body")
    level = text.get("confidence") or "estimated"
    if not isinstance(level, str) or not level:
        raise ValueError("Character timeline confidence must be a nonempty string")
    return {"confidence": level, "chars": rows,
            **({"spoken_title":{"text":spoken_title["text"],"chars":title_data["chars"]},"body_start_s":rows[0]["start_s"]} if title_data else {}),
            **{k: text[k] for k in ("pauses", "estimated_chars", "pipeline_revision", "human_verified") if k in text}}


def project_text_timeline(project, timeline, base, lines, duration, audio_path):
    """Per-character timeline for this project, from a sidecar or the timeline itself."""
    base = Path(base)
    declared = project.get("text_timeline")
    if declared:
        data = read_json((base / declared).resolve())
    else:
        sibling = (base / project["face_timeline"]).resolve().parent / "text_timeline.json"
        text = timeline.get("text") if isinstance(timeline.get("text"), dict) else None
        data = read_json(sibling) if sibling.is_file() else text
    if data is None:
        return None
    return character_timeline(data, lines, duration, audio_sha256=file_hash(audio_path))


def timeline_anchors(timeline, duration):
    result = {"program.start": 0.0, "program.end": duration, "audio.end": duration}
    previous = -1.0
    for i, onset in enumerate(timeline.get("onsets", [])):
        onset = number(onset, "line onset", 0, duration)
        if onset <= previous:
            raise ValueError("Line onsets must increase")
        result[f"line.{i + 1}.start"] = onset
        previous = onset
    if "line_end" in timeline:
        result["poem.end"] = number(timeline["line_end"], "poem end", 0, duration)
    for name, value in timeline.get("anchors", {}).items():
        if name in result:
            raise ValueError(f"Duplicate anchor: {name}")
        result[name] = number(value, name, 0, duration)
    return result


def measurement_line_ends(timeline, lines, anchors, duration):
    """Per-line measured speech ends, only when they match this poem's line order.

    ``measurement.lines`` is written by the SAPI/offline audio stage as
    ``[{"line", "start_s", "end_s"}, ...]``. Anything unexpected falls back to
    the authored anchors instead of failing an otherwise valid compile.
    """
    measurement = timeline.get("measurement")
    rows = measurement.get("lines") if isinstance(measurement, dict) else None
    if not isinstance(rows, list) or not rows or len(rows) != len(lines):
        return None
    ends = []
    previous = -1.0
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            return None
        text = row.get("line")
        if isinstance(text, str) and text.strip() and text.strip() != lines[index].strip():
            return None
        try:
            end = number(row.get("end_s"), "measured line end", 0, duration)
        except ValueError:
            return None
        onset = anchors.get(f"line.{index + 1}.start")
        if end <= previous or (onset is not None and end <= onset):
            return None
        ends.append(end)
        previous = end
    return ends


def _load_face_presets(sdk_root: Path | None) -> tuple[dict, str, str]:
    """Load 32-channel face presets from local SDK when present, else bundled snapshot."""
    if sdk_root is not None:
        try:
            sdk = Path(sdk_root).resolve()
            if (sdk / "hal_gateway_dispatch").is_dir():
                sdk = sdk / "hal_gateway_dispatch"
            model_path = sdk / "face_simulator/model.py"
            if model_path.is_file():
                model = _import_file("vf_sdk_face_presets", model_path)
                cfg = {"neutral": model.neutral(), "presets": model.PRESETS}
                head_profile = model.load_profile()["profile"]
                return cfg, head_profile, file_hash(model_path)
        except (OSError, ImportError, AttributeError, KeyError, ValueError):
            pass
    fallback_path = Path(__file__).resolve().parent / "data" / "default_face_presets.json"
    data = read_json(fallback_path)
    cfg = {"neutral": data["neutral"], "presets": data["presets"]}
    head_profile = data.get("head_profile", "xishiG3_S02_ID03(内置快照)")
    return cfg, head_profile, file_hash(fallback_path)


def planning_context(project_path):
    """Only public program material goes to the planner; never environment data."""
    from .body_program import validate_body_profile
    project_path = Path(project_path).resolve()
    project = read_json(project_path)
    base = project_path.parent
    poem = read_json(base / project["poem"])
    _, audio = wav_data(base / project["audio"])
    timeline = read_json(base / project["face_timeline"])
    if abs(timeline["duration"] - audio["duration_s"]) > .1:
        raise ValueError("Remeasure audio anchors before planning")
    sdk = (base / project["sdk_root"]).resolve() if project.get("sdk_root") else None
    cfg, _, _ = _load_face_presets(sdk)
    profile = read_json(base / project["body_profile"]) if project.get("body_profile") else None
    lines = poem.get("display_lines", poem.get("lines"))
    if not isinstance(lines, list):
        raise ValueError("Poem lines are missing")
    context = {"title": project.get("title", poem.get("title")), "poem": poem,
            "duration_s": audio["duration_s"], "anchors": timeline_anchors(timeline, audio["duration_s"]),
            "body_profile": validate_body_profile(profile), "existing_face_timeline": timeline,
            "preset_names": [p["name"] for p in cfg["presets"]], "body_required": True,
            "body_choreography": copy.deepcopy(project.get("body_choreography", {}))}
    text = project_text_timeline(project, timeline, base, lines, audio["duration_s"], base / project["audio"])
    if text is not None:
        context["text_timeline"] = text
    form_catalog_ref = project.get("form_catalog") or os.environ.get("VF_POEM_ACTION_PACKAGE")
    if form_catalog_ref:
        from .form_catalog import catalog_reference_payload, load_catalog
        cat_arg = (base / project["form_catalog"]) if project.get("form_catalog") else form_catalog_ref
        catalog = load_catalog(cat_arg)
        context["form_catalog"] = catalog_reference_payload(catalog)
    return context


def plan_project(project_path, client, output, *, max_attempts=1, overwrite=False, sanitize=False):
    """API call creates editable sidecars, then the usual compiler builds them."""
    from .program_planner import propose_plan
    project_path = Path(project_path).resolve()
    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        if not overwrite:
            raise ValueError("Plan output directory must be empty")
        shutil.rmtree(out)
    context = planning_context(project_path)
    captured = {}
    calls = [0]
    class Capture:
        def complete(self, *args, **kwargs):
            calls[0] += 1
            response = client.complete(*args, **kwargs)
            captured.clear()
            captured.update(response)
            return response
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "context.json", context)
    try:
        plan = propose_plan(context, Capture(), max_attempts=max_attempts, sanitize=sanitize)
    except Exception as error:
        # Keep invalid model outputs for diagnosis.
        write_json(out / "plan-failure.json", {"status": "invalid", "error": str(error),
                    "api_calls": calls[0], "model_content": captured.get("content"),
                    "usage": captured.get("usage", {})})
        raise
    project = read_json(project_path)
    for name in ("poem", "audio", "face_timeline", "text_timeline", "sdk_root", "body_profile", "form_catalog"):
        if project.get(name):
            project[name] = str((project_path.parent / project[name]).resolve())
    write_json(out / "body-program.json", plan["body_program"])
    project["body_program"] = "body-program.json"
    if "face_cues" in plan:
        timeline = copy.deepcopy(context["existing_face_timeline"])
        timeline["cues"] = plan["face_cues"]
        write_json(out / "face-timeline.json", timeline)
        project["face_timeline"] = "face-timeline.json"
    metadata = captured.get("response_metadata", {})
    write_json(out / "api-plan.json", {"status": "validated", "model": getattr(client, "model", "unknown"),
        "usage": captured.get("usage", {}), "response": {k: metadata[k] for k in ("id", "model", "created", "started_utc") if k in metadata},
        "api_calls": calls[0], "plan": plan, "reused_existing_face_timeline": "face_cues" not in plan})
    write_json(out / "project.json", project)
    return out / "project.json"


def build_program(project_path, output, *, overwrite=False):
    """Compile a project around existing audio/timeline/director, without network."""
    from .body_program import compile_body_program
    project_path = Path(project_path).resolve()
    project = read_json(project_path)
    if project.get("schema") != "vf-program-project-1":
        raise ValueError("Unsupported project schema")
    base = project_path.parent
    def source(value):
        return (base / value).resolve()
    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        if not overwrite:
            raise ValueError("Output directory must be empty; existing programs are immutable")
        shutil.rmtree(out)
    poem = read_json(source(project["poem"]))
    poem = poem.get("poem", poem)
    lines = poem.get("display_lines", poem.get("lines"))
    if not isinstance(lines, list) or not lines or any(not isinstance(s, str) or "\n" in s for s in lines):
        raise ValueError("Invalid poem lines")
    title = project.get("title", poem.get("title"))
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Program title is required")
    pcm, meta = wav_data(source(project["audio"]))
    duration = meta["duration_s"]
    timeline = read_json(source(project["face_timeline"]))
    if abs(number(timeline["duration"], "timeline duration", .001, 180) - duration) > .1:
        raise ValueError("Timeline duration differs from audio; remeasure anchors first")
    spoken = [s for s in lines if s.strip()]
    if len(timeline.get("lines", [])) != len(spoken) or len(timeline.get("onsets", [])) != len(spoken):
        raise ValueError("Poem, timeline lines and measured onsets must agree")
    aliases = poem.get("pronunciation_fixes", {})
    def normalize(s):
        for original, alias in aliases.items():
            s = s.replace(original, alias[0] if isinstance(alias, list) else alias)
        return s
    tts_lines = poem.get("lines", spoken)
    if timeline["lines"] not in (spoken, tts_lines) and [normalize(s) for s in spoken] != timeline["lines"]:
        raise ValueError("Timeline belongs to a different poem; do not reuse its semantic cues")
    anchors = timeline_anchors(timeline, duration)
    text = project_text_timeline(project, timeline, base, spoken, duration, source(project["audio"]))
    from .mouth_program import build_mouth_input, compile_mouth_program, overlay_mouth_frames
    mouth_polyphones = project.get("mouth_polyphones")
    if mouth_polyphones is None:
        mouth_polyphones = poem.get("mouth_polyphones")
    if mouth_polyphones is None:
        mouth_polyphones = {}
    if not isinstance(mouth_polyphones, dict) or any(
            not isinstance(k, str) or not k or not isinstance(v, str) or not v
            for k, v in mouth_polyphones.items()):
        raise ValueError("mouth_polyphones must map nonempty characters to pinyin strings")
    mouth_input = build_mouth_input(
        spoken, anchors, text, duration,
        line_ends=measurement_line_ends(timeline, spoken, anchors, duration),
        polyphones=mouth_polyphones,
        calibrated_lips=bool(project.get("mouth_calibrated", False)),
        intensity=number(project.get("mouth_intensity", 1.0), "mouth intensity", 0, 1))
    if text and text.get("spoken_title"):
        intro=text["spoken_title"]
        intro_input=build_mouth_input([intro["text"]],{"line.1.start":intro["chars"][0]["start_s"],"poem.end":intro["chars"][-1]["end_s"]},
            {"chars":intro["chars"],"confidence":text["confidence"]},duration,
            line_ends=[intro["chars"][-1]["end_s"]],polyphones=mouth_polyphones,
            calibrated_lips=bool(project.get("mouth_calibrated",False)),
            intensity=number(project.get("mouth_intensity",1.0),"mouth intensity",0,1))
        for clip in intro_input["clips"]:
            clip["id"]="TITLE-"+clip["id"]
        mouth_input["clips"]=intro_input["clips"]+mouth_input["clips"]
    for cue in timeline["cues"]:
        at = cue.get("at")
        if at is not None:
            cue["t"] = anchors[at["anchor"]] + at.get("offset_s", 0)
        number(cue["t"], "face cue", 0, duration)
        number(cue.get("duration", .8), "face transition", 0, duration)
    if not timeline["cues"] or timeline["cues"][0]["t"] != 0 or any(a["t"] > b["t"] for a, b in zip(timeline["cues"], timeline["cues"][1:])):
        raise ValueError("Face cues must start at zero and be ordered")
    sdk = source(project["sdk_root"]) if project.get("sdk_root") else None
    cfg, head_profile, presets_sha256 = _load_face_presets(sdk)
    repo = Path(__file__).resolve().parents[1]
    director = _import_file("vf_upstream_director", repo / "recitation/scripts/face_director2.py")
    class Presets:
        def config(self):
            return copy.deepcopy(cfg)
    timeline = director.load_vecs(copy.deepcopy(timeline), Presets())
    for cue in timeline["cues"]:
        vector(cue["_vec"], 32, "face cue")
    body_input = read_json(source(project["body_program"])) if project.get("body_program") else {"clips": [], "neck_owner": "face"}
    if text and text.get("spoken_title"):
        body_input = defer_body_until_text(body_input, anchors, text['body_start_s'], duration)
    profile = read_json(source(project["body_profile"])) if project.get("body_profile") else None
    head_events: list[dict] = []
    form_catalog_path = source(project["form_catalog"]) if project.get("form_catalog") else os.environ.get("VF_POEM_ACTION_PACKAGE")
    form_catalog_manifest = None
    if any(isinstance(clip, dict) and clip.get("kind") == "form" for clip in body_input.get("clips", [])):
        from .form_catalog import expand_form_program, load_catalog
        catalog = load_catalog(form_catalog_path)
        form_catalog_manifest = catalog.path
        neutral = list((profile or {}).get("neutral") or [0.5] * len(BODY_CHANNELS))
        reviewed = bool((profile or {}).get("reviewed_for_hardware", False))
        body_input, head_events = expand_form_program(
            body_input, catalog, anchors, duration, neutral=neutral,
            gain=number(project.get("form_gain", 1.0), "form gain", 0.01, 2.0),
            max_amplitude=None if reviewed else 0.05,
            max_velocity_per_s=(profile or {}).get("max_velocity_per_s", 0.25),
            limits=(profile or {}).get("limits"),
            force_neutral_neck=not reviewed)
    body = compile_body_program(body_input, anchors, duration, profile)
    if head_events:
        from .form_catalog import validate_head_events
        head_events = validate_head_events(head_events, duration)
        body["head_offsets"] = head_events
    gaze = project.get("gaze", {})
    yaw = number(gaze.get("yaw", 0), "gaze yaw", -1, 1)
    pitch = number(gaze.get("pitch", 0), "gaze pitch", -1, 1)
    mouth = compile_mouth_program(mouth_input, duration, float(director.FPS))
    frames = [{"t": round(t, 6), "positions": [round(v, 6) for v in values]}
              for t, values in director.iter_frames(timeline, audio_envelope(pcm, meta["sample_rate"]),
                    target_gaze_yaw=yaw, target_gaze_pitch=pitch, seconds=duration)]
    overlay_mouth_frames(frames, mouth)
    for row in frames:
        # Keep the director's 6-decimal frame contract: long unrounded mouth
        # trajectories would bloat tracks/face.json and the preview payload.
        row["positions"] = [round(v, 6) for v in row["positions"]]
    if head_events:
        from .form_catalog import apply_head_offsets
        if body["neck_owner"] == "body":
            # 28 is the shared neck_yaw motor; keep it frozen while the form
            # drives pitch/tilt through the gimbals.
            for row in frames:
                row["positions"][26:29] = cfg["neutral"][26:29]
        default_head_gain = 1.0 if reviewed else 0.20
        apply_head_offsets(frames, head_events,
                           gain=number(project.get("head_offset_gain", default_head_gain), "head offset gain", 0.001, 1.0),
                           include_yaw=False)
    elif body["events"] and body["neck_owner"] == "body":
        for row in frames:
            row["positions"][26:29] = cfg["neutral"][26:29]
    autonomous_head = project.get("head_control_mode") == "autonomous_mouth_v1"
    if autonomous_head:
        from .robot_mouth_overlay import MOUTH_CHANNELS as mouth_channels
        for row in frames:
            for index in range(32):
                if index not in mouth_channels:
                    row["positions"][index] = cfg["neutral"][index]
    hardware = dict(project.get("hardware", {}))
    hardware["head_profile"] = head_profile
    hardware["body_enabled"] = bool(body["events"])
    result = {"schema": SCHEMA, "title": title, "duration_s": duration, "fps": director.FPS,
              "body_sha256": hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest(),
              "audio": {"path": "audio/robot.wav", **meta}, "face": {"frames": frames}, "body": body,
              "mouth": mouth, "hardware": hardware}
    if autonomous_head:
        result["head_control_mode"] = "autonomous_mouth_v1"
    validate_tracks(result)
    (out / "audio").mkdir(parents=True, exist_ok=True)
    (out / "tracks").mkdir(exist_ok=True)
    shutil.copyfile(source(project["audio"]), out / "audio/robot.wav")
    for cue in timeline["cues"]:
        cue.pop("_vec", None)
    write_json(out / "poem.json", {"title": title, "lines": lines})
    authored_timeline = {"anchors": anchors, "face": timeline, "body": body_input,
                         "mouth": mouth_input}
    if head_events:
        authored_timeline["head"] = head_events
    if text is not None:
        authored_timeline["text"] = text
    write_json(out / "timeline.json", authored_timeline)
    write_json(out / "face_presets.json", cfg)
    write_json(out / "tracks/face.json", result.pop("face"))
    write_json(out / "tracks/body.json", result.pop("body"))
    write_json(out / "tracks/mouth.json", result.pop("mouth"))
    result["tracks"] = {"face": "tracks/face.json", "body": "tracks/body.json",
                        "mouth": "tracks/mouth.json"}
    if head_events:
        write_json(out / "tracks/head.json", {"events": head_events})
        result["tracks"]["head"] = "tracks/head.json"
    result["provenance"] = {"face_director": "recitation/scripts/face_director2.py",
        "director_sha256": file_hash(repo / "recitation/scripts/face_director2.py"),
        "sdk_presets_sha256": presets_sha256,
        "mouth_model": "performance/mouth_program.py",
        "mouth_sha256": file_hash(Path(__file__).resolve().with_name("mouth_program.py")),
        "form_catalog": str(Path(form_catalog_manifest).resolve()) if form_catalog_manifest else None,
        "form_catalog_sha256": file_hash(Path(form_catalog_manifest).resolve()) if form_catalog_manifest else None,
        "physical_sync_verified": False, "source_audio_sha256": file_hash(source(project["audio"])),
        "audio_pipeline_revision": project.get("audio_pipeline_revision"),
        "text_timeline_sha256": file_hash(source(project["text_timeline"])) if project.get("text_timeline") else None}
    if form_catalog_manifest:
        result["provenance"]["motion_reference"] = {
            "catalog_forms": len(catalog.forms),
            "body_gain": project.get("form_gain", 1.0),
            "head_gain": project.get("head_offset_gain", 1.0 if reviewed else .20),
            "body_profile_id": body["profile"]["id"],
            "form_ids": list(dict.fromkeys(e["form_id"] for e in body["events"] if e.get("form_id"))),
            "amplitude_limited": not reviewed,
        }
    result["assets"] = {p.relative_to(out).as_posix(): file_hash(p) for p in sorted(out.rglob("*")) if p.is_file()}
    write_json(out / "program_manifest.json", result)
    return load_program(out)


def write_preview(program, destination):
    """Portable local preview: exact compiled face frames, audio and body events."""
    content = json.dumps({"duration_s": program["duration_s"], "fps": program["fps"],
        "face": program["face"], "body": program["body"], "text": program.get("text")},
        ensure_ascii=False).replace("<", "\\u003c")
    audio_uri = Path(program["audio"]["path"]).as_uri()
    page = '''<!doctype html><meta charset="utf-8"><title>节目时间轴预览</title>
<style>body{font:16px 'Microsoft YaHei',sans-serif;max-width:1100px;margin:30px auto;background:#f5f7fa;color:#203047}section{padding:18px;background:white;margin:16px 0;border-radius:12px}input{width:100%}.bar{display:inline-block;width:16px;background:#7a9fc5;margin:2px;vertical-align:bottom}pre{white-space:pre-wrap}svg{width:100%;height:100px}audio{width:100%}#caption{margin-top:8px;line-height:1.9}#caption p{margin:2px 0}#caption span{padding:1px 2px;border-radius:3px}#caption span.on{background:#ffdf9e}</style>
<h1>__TITLE__</h1><p>声音、已有表情导演帧和上肢事件共用音频时间轴。此页面只预览，不连接机器人。</p>
<section><audio id="audio" controls src="__AUDIO__"></audio><input id="scrub" type="range" min="0" step="0.01"><output id="time"></output><div id="caption"></div></section>
<section><h2>面部 32 通道预览</h2><div id="face"></div></section>
<section><h2>上肢时间轴</h2><svg id="body"></svg><pre id="event"></pre></section>
<script>const p=__DATA__,a=document.getElementById('audio'),s=document.getElementById('scrub');s.max=p.duration_s;
const face=document.getElementById('face');for(let i=0;i<32;i++){let e=document.createElement('span');e.className='bar';e.title='通道 '+i;face.append(e)}
const chars=(p.text&&p.text.chars)||[],cap=document.getElementById('caption'),spans=[];
if(chars.length){const rows=[];chars.forEach(c=>{(rows[c.line_index]=rows[c.line_index]||[]).push(c)});rows.forEach(row=>{const d=document.createElement('p');row.forEach(c=>{const s=document.createElement('span');s.textContent=c.char;d.append(s);spans.push({s,c})});cap.append(d)})}else{cap.textContent='此节目没有逐字时间轴。'}
const svg=document.getElementById('body');svg.setAttribute('viewBox','0 0 1000 100');p.body.events.forEach(e=>{let r=document.createElementNS('http://www.w3.org/2000/svg','rect');r.setAttribute('x',e.t/p.duration_s*1000);r.setAttribute('y',20);r.setAttribute('width',Math.max(2,e.duration_s/p.duration_s*1000));r.setAttribute('height',40);r.setAttribute('fill',e.kind==='action'?'#b89bce':'#d0a45e');let t=document.createElementNS(r.namespaceURI,'title');t.textContent=JSON.stringify(e);r.append(t);svg.append(r)});
function show(t){s.value=t;sync(t);document.getElementById('time').textContent=t.toFixed(2)+' / '+p.duration_s.toFixed(2)+' 秒';let r=p.face.frames[Math.min(p.face.frames.length-1,Math.floor(t*p.fps))];[...face.children].forEach((e,i)=>e.style.height=(r.positions[i]*100+4)+'px');document.getElementById('event').textContent=JSON.stringify(p.body.events.filter(e=>t>=e.t&&t<e.t+e.duration_s),null,2)}
a.addEventListener('timeupdate',()=>show(a.currentTime));
function sync(t){spans.forEach(({s,c})=>s.classList.toggle('on',t>=c.start_s&&t<c.end_s))}s.addEventListener('input',()=>{a.currentTime=+s.value;show(+s.value)});show(0);</script>'''
    Path(destination).write_text(page.replace("__TITLE__", html.escape(program["title"]))
        .replace("__AUDIO__", html.escape(audio_uri, quote=True)).replace("__DATA__", content), encoding="utf-8")
