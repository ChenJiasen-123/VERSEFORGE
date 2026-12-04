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
from pathlib import Path
import shutil
import sys
import wave

SCHEMA = "vf-robot-program-1"
BODY_CHANNELS = ["left_1", "left_2", "left_3", "left_4", "neck_yaw", "waist",
                 "right_1", "right_2", "right_3", "right_4"]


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
    body = program["body"]
    if body.get("channels") != BODY_CHANNELS or body.get("neck_owner") not in ("face", "body"):
        raise ValueError("Invalid HAL body channels or neck ownership")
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
        elif event["kind"] == "action":
            if not isinstance(event.get("action_name"), str) or not event["action_name"].strip():
                raise ValueError("Named action is empty")
        else:
            raise ValueError("Unknown body event kind")
        end = t + span
    if body["events"] and body["neck_owner"] == "body":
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
    program = {**manifest, "audio": audio, "face": read_json(checked(manifest["tracks"]["face"])),
               "body": read_json(checked(manifest["tracks"]["body"])), "directory": str(root)}
    validate_tracks(program)
    timeline = read_json(checked("timeline.json"))
    from .body_program import compile_body_program
    expected_body = compile_body_program(timeline["body"], timeline["anchors"],
                                        program["duration_s"], program["body"]["profile"])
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
    return {"title": project.get("title", poem.get("title")), "poem": poem,
            "duration_s": audio["duration_s"], "anchors": timeline_anchors(timeline, audio["duration_s"]),
            "body_profile": validate_body_profile(profile), "existing_face_timeline": timeline,
            "preset_names": [p["name"] for p in cfg["presets"]], "body_required": True,
            "body_choreography": copy.deepcopy(project.get("body_choreography", {}))}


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
    for name in ("poem", "audio", "face_timeline", "sdk_root", "body_profile"):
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
    profile = read_json(source(project["body_profile"])) if project.get("body_profile") else None
    body = compile_body_program(body_input, anchors, duration, profile)
    gaze = project.get("gaze", {})
    yaw = number(gaze.get("yaw", 0), "gaze yaw", -1, 1)
    pitch = number(gaze.get("pitch", 0), "gaze pitch", -1, 1)
    frames = [{"t": round(t, 6), "positions": [round(v, 6) for v in values]}
              for t, values in director.iter_frames(timeline, audio_envelope(pcm, meta["sample_rate"]),
                    target_gaze_yaw=yaw, target_gaze_pitch=pitch, seconds=duration)]
    if body["events"] and body["neck_owner"] == "body":
        for row in frames:
            row["positions"][26:29] = cfg["neutral"][26:29]
    hardware = dict(project.get("hardware", {}))
    hardware["head_profile"] = head_profile
    hardware["body_enabled"] = bool(body["events"])
    result = {"schema": SCHEMA, "title": title, "duration_s": duration, "fps": director.FPS,
              "body_sha256": hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest(),
              "audio": {"path": "audio/robot.wav", **meta}, "face": {"frames": frames}, "body": body,
              "hardware": hardware}
    validate_tracks(result)
    (out / "audio").mkdir(parents=True, exist_ok=True)
    (out / "tracks").mkdir(exist_ok=True)
    shutil.copyfile(source(project["audio"]), out / "audio/robot.wav")
    for cue in timeline["cues"]:
        cue.pop("_vec", None)
    write_json(out / "poem.json", {"title": title, "lines": lines})
    write_json(out / "timeline.json", {"anchors": anchors, "face": timeline, "body": body_input})
    write_json(out / "face_presets.json", cfg)
    write_json(out / "tracks/face.json", result.pop("face"))
    write_json(out / "tracks/body.json", result.pop("body"))
    result["tracks"] = {"face": "tracks/face.json", "body": "tracks/body.json"}
    result["provenance"] = {"face_director": "recitation/scripts/face_director2.py",
        "director_sha256": file_hash(repo / "recitation/scripts/face_director2.py"),
        "sdk_presets_sha256": presets_sha256,
        "physical_sync_verified": False, "source_audio_sha256": file_hash(source(project["audio"]))}
    result["assets"] = {p.relative_to(out).as_posix(): file_hash(p) for p in sorted(out.rglob("*")) if p.is_file()}
    write_json(out / "program_manifest.json", result)
    return load_program(out)


def write_preview(program, destination):
    """Portable local preview: exact compiled face frames, audio and body events."""
    content = json.dumps({"duration_s": program["duration_s"], "fps": program["fps"],
        "face": program["face"], "body": program["body"]}, ensure_ascii=False).replace("<", "\\u003c")
    audio_uri = Path(program["audio"]["path"]).as_uri()
    page = '''<!doctype html><meta charset="utf-8"><title>节目时间轴预览</title>
<style>body{font:16px 'Microsoft YaHei',sans-serif;max-width:1100px;margin:30px auto;background:#f5f7fa;color:#203047}section{padding:18px;background:white;margin:16px 0;border-radius:12px}input{width:100%}.bar{display:inline-block;width:16px;background:#7a9fc5;margin:2px;vertical-align:bottom}pre{white-space:pre-wrap}svg{width:100%;height:100px}audio{width:100%}</style>
<h1>__TITLE__</h1><p>声音、已有表情导演帧和上肢事件共用音频时间轴。此页面只预览，不连接机器人。</p>
<section><audio id="audio" controls src="__AUDIO__"></audio><input id="scrub" type="range" min="0" step="0.01"><output id="time"></output></section>
<section><h2>面部 32 通道预览</h2><div id="face"></div></section>
<section><h2>上肢时间轴</h2><svg id="body"></svg><pre id="event"></pre></section>
<script>const p=__DATA__,a=document.getElementById('audio'),s=document.getElementById('scrub');s.max=p.duration_s;
const face=document.getElementById('face');for(let i=0;i<32;i++){let e=document.createElement('span');e.className='bar';e.title='通道 '+i;face.append(e)}
const svg=document.getElementById('body');svg.setAttribute('viewBox','0 0 1000 100');p.body.events.forEach(e=>{let r=document.createElementNS('http://www.w3.org/2000/svg','rect');r.setAttribute('x',e.t/p.duration_s*1000);r.setAttribute('y',20);r.setAttribute('width',Math.max(2,e.duration_s/p.duration_s*1000));r.setAttribute('height',40);r.setAttribute('fill',e.kind==='action'?'#b89bce':'#d0a45e');let t=document.createElementNS(r.namespaceURI,'title');t.textContent=JSON.stringify(e);r.append(t);svg.append(r)});
function show(t){s.value=t;document.getElementById('time').textContent=t.toFixed(2)+' / '+p.duration_s.toFixed(2)+' 秒';let r=p.face.frames[Math.min(p.face.frames.length-1,Math.floor(t*p.fps))];[...face.children].forEach((e,i)=>e.style.height=(r.positions[i]*100+4)+'px');document.getElementById('event').textContent=JSON.stringify(p.body.events.filter(e=>t>=e.t&&t<e.t+e.duration_s),null,2)}
a.addEventListener('timeupdate',()=>show(a.currentTime));s.addEventListener('input',()=>{a.currentTime=+s.value;show(+s.value)});show(0);</script>'''
    Path(destination).write_text(page.replace("__TITLE__", html.escape(program["title"]))
        .replace("__AUDIO__", html.escape(audio_uri, quote=True)).replace("__DATA__", content), encoding="utf-8")
