"""Non-blocking end-to-end robot performance pipeline with real-time status.txt.

Runs: poem -> audio/timeline -> API face+body choreography (with bounded retry)
-> verified program package + HTML preview -> simulate or live robot playback.
Zero interactive prompts and zero mid-pipeline agent handoff stalls.
"""
from __future__ import annotations

from datetime import datetime, timezone
import getpass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

from .program import build_program, file_hash, load_program, plan_project, read_json, write_json, write_preview
from .robot_connection import (
    DEFAULT_LOCAL_SDK,
    DEFAULT_REMOTE_ROOT,
    DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
    ParamikoRunner,
    RobotConnection,
    RobotDeployer,
    build_deployment,
    inspect_local_sdk,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BODY_PROFILE = REPO_ROOT / "examples" / "body-profile-sdk.json"
DEFAULT_POEM22_BODY_PROFILE = REPO_ROOT / "examples" / "body-profile-poem22.json"
DEFAULT_ENV_FILE = REPO_ROOT / ".env"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def render_pipeline_status(state: dict) -> str:
    completed = ", ".join(state.get("completed_stages") or []) or "none"
    mode_label = state.get("mode", "simulate")
    if state.get("host"):
        mode_label = f"{mode_label} (host={state['host']})"
    lines = [
        "VERSEFORGE ROBOT LIVE PIPELINE STATUS",
        "=====================================",
        f"run_id: {state.get('run_id', '')}",
        f"mode: {mode_label}",
        f"status: {state.get('status', 'unknown')}",
        f"current_stage: {state.get('current_stage', '')}",
        f"completed_stages: {completed}",
        f"updated_at_local: {state.get('updated_at_local', _local_now())}",
        f"updated_at_utc: {state.get('updated_at_utc', _utc_now())}",
        f"started_at_utc: {state.get('started_at_utc', '')}",
        f"poem_title: {state.get('poem_title') or 'pending'}",
        f"poem_path: {state.get('poem_path') or 'pending'}",
        f"voice_engine: {state.get('voice_engine') or 'pending'}",
        f"audio_path: {state.get('audio_path') or 'pending'}",
        f"duration_s: {state.get('duration_s') if state.get('duration_s') is not None else 'pending'}",
        f"program_dir: {state.get('program_dir') or 'pending'}",
        f"preview_html: {state.get('preview_html') or 'pending'}",
        f"transport: {state.get('transport') or 'auto'}",
        f"hardware_review_mode: {state.get('hardware_review_mode') or 'unreviewed_safe_bounds'}",
        f"execution_status: {state.get('execution_status') or 'pending'}",
        f"last_error: {state.get('last_error') or 'none'}",
    ]
    history = state.get("stage_history") or []
    if history:
        lines.extend(["", "[Stage History]"])
        for row in history[-12:]:
            detail = f" ({row['detail']})" if row.get("detail") else ""
            lines.append(f"- {row['at_local']}  [{row['stage']}] {row['state']}{detail}")
    return "\n".join(lines) + "\n"


def write_pipeline_status(work_dir: Path, state: dict) -> Path:
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    state["updated_at_utc"] = _utc_now()
    state["updated_at_local"] = _local_now()
    status_path = work_dir / "status.txt"
    tmp = status_path.with_suffix(".txt.tmp")
    tmp.write_text(render_pipeline_status(state), encoding="utf-8")
    tmp.replace(status_path)
    state_json = work_dir / "pipeline_state.json"
    tmp_json = state_json.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_json.replace(state_json)
    return status_path


def _extract_json_object(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Poem creation response did not contain a JSON object")
    return json.loads(raw[start:end + 1])


def _create_poem_from_topic(
    *,
    topic: str,
    genre: str,
    max_lines: int,
    extra_requirements: str,
    aesthetic: bool,
    out_path: Path,
    client,
    max_attempts: int = 3,
) -> Path:
    """Create a brand-new poem from a topic and save it to out_path as poem.json."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if genre == "gushi":
        system = (
            "你是一位古典诗人。请严格按给定主题创作一首全新的五言古风（古体诗，非近体律诗），"
            "不强制固定平仄、粘对和对仗，偶句尽量自然押韵，不为押韵损害语意。"
            "正文适合机器人朗诵，读音自然清晰，不拼接旧作或名句。"
            "只返回合法 JSON：{\"poem\":{\"title\":\"标题\",\"lines\":[\"每句五个汉字\", ...]}}，不要输出任何额外解释。"
        )
        line_count = max_lines if max_lines > 0 else 8
        feedback = ""
        last_error = None
        for attempt in range(1, max(1, max_attempts) + 1):
            user = (
                f"主题：{topic}\n"
                f"体裁：五言古风，共 {line_count} 句，每句五个汉字，另拟标题。\n"
                + (f"附加要求：{extra_requirements}\n" if extra_requirements else "")
                + (f"上一次未通过校验：{feedback}\n请修正后重新返回 JSON。" if feedback else "")
            )
            try:
                resp = client.complete(system, user, timeout=90, max_tokens=2048, thinking="disabled")
                parsed = _extract_json_object(resp.get("content", ""))
                poem = parsed.get("poem", parsed)
                title = (poem.get("title") or "").strip()
                lines = [str(line).strip() for line in (poem.get("lines") or []) if str(line).strip()]
                if not title or len(lines) != line_count:
                    raise ValueError(f"需要标题且正文严格为 {line_count} 句，当前 {len(lines)} 句")
                if any(len(re.findall(r"[\u4e00-\u9fff]", line)) != 5 for line in lines):
                    raise ValueError("五言古风每句须严格为五个汉字")
                payload = {
                    "poem": {"title": title, "lines": lines},
                    "title": title,
                    "lines": lines,
                    "display_lines": lines,
                    "topic": topic,
                    "genre": "gushi",
                    "created_at_utc": _utc_now(),
                }
                write_json(out_path, payload)
                return out_path
            except (ValueError, KeyError, TypeError, TimeoutError, OSError, RuntimeError) as exc:
                last_error = exc
                feedback = str(exc)
                if attempt >= max_attempts:
                    raise
        raise last_error

    from poetry_agent.core import Task, compose
    task_kwargs = {
        "topic": topic,
        "genre": genre,
        "max_lines": max_lines,
        "extra_requirements": extra_requirements,
    }
    if genre == "wujue":
        task_kwargs["wujue_pattern"] = "zeqi_shouru"
    elif genre == "wulv":
        task_kwargs["lushi_pattern"] = "zeqi_shoubuping"
    elif genre == "qilv":
        task_kwargs["lushi_pattern"] = "ping_rhyme"
    task = Task(**task_kwargs)
    result = compose(task, client, aesthetic=aesthetic)
    poem_obj = result.get("poem") or {}
    title = (poem_obj.get("title") or topic).strip()
    lines = [str(line).strip() for line in (poem_obj.get("lines") or []) if str(line).strip()]
    if not lines:
        raise RuntimeError(f"Poem composition failed to produce lines (status={result.get('status')})")
    payload = {
        "poem": {"title": title, "lines": lines},
        "title": title,
        "lines": lines,
        "display_lines": lines,
        "topic": topic,
        "genre": genre,
        "compose_status": result.get("status"),
        "created_at_utc": _utc_now(),
    }
    write_json(out_path, payload)
    return out_path


def _check_native_voice_ready() -> dict:
    script = REPO_ROOT / "recitation" / "scripts" / "produce_program_audio.py"
    if not script.is_file():
        return {"ready": False, "missing": [f"missing {script}"]}
    proc = subprocess.run(
        [sys.executable, str(script), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        info = json.loads(proc.stdout)
    except ValueError:
        info = {"ready": False, "missing": [(proc.stderr or proc.stdout or "native voice check failed").strip()]}
    return info


def _spoken_line_count(poem_path: Path) -> int:
    try:
        raw = read_json(poem_path)
        poem = raw.get("poem", raw)
        lines = poem.get("display_lines", poem.get("lines")) or []
        return sum(1 for line in lines if isinstance(line, str) and line.strip())
    except Exception:
        return 0


def _ensure_audio(
    poem_path: Path,
    audio_dir: Path,
    *,
    genre: str = "gushi",
    voice_engine: str = "xiamu",
) -> tuple[Path, Path, str]:
    wav_path = audio_dir / "robot_16k.wav"
    timeline_path = audio_dir / "face_timeline.json"
    from . import cangwu_audio
    if voice_engine in ("auto", "xiamu", "native") and cangwu_audio.enabled():
        if not 1 <= _spoken_line_count(poem_path) <= 64:
            raise ValueError("苍梧夏木朗读当前支持 1–64 个非空诗句；没有切换到旧音色。")
        if wav_path.is_file() and timeline_path.is_file():
            report_file = audio_dir / "audio_report.json"
            from .recitation_options import PIPELINE_REVISION
            if (not report_file.is_file() or
                    read_json(report_file).get("pipeline_revision") != PIPELINE_REVISION):
                raise ValueError("已有音频不是新版 CTC + gain 流程，请重新生成试听。")
            cangwu_audio._verify(audio_dir)
        else:
            cangwu_audio.produce(poem_path, audio_dir)
        return wav_path, timeline_path, read_json(audio_dir / "audio_report.json")["voice"]+" (IndexTTS-2.5 / GPU / CTC v3 + gain)"

    if voice_engine == "native":
        voice_engine = "xiamu"
    if voice_engine not in ("auto", "xiamu", "sapi", "mock"):
        raise ValueError("voice_engine must be one of auto, xiamu, sapi, mock")

    if wav_path.is_file() and timeline_path.is_file():
        engine_label = "reused"
        report_path = audio_dir / "audio_report.json"
        if report_path.is_file():
            rep = read_json(report_path)
            if voice_engine == "xiamu" and rep.get("voice") != "xiamu-poetry":
                raise ValueError(
                    "Cached audio uses a legacy voice; choose a new audio directory for native xiamu synthesis"
                )
            engine_label = f"reused ({rep.get('voice') or rep.get('engine') or 'existing'})"
        return wav_path, timeline_path, engine_label

    if voice_engine == "mock":
        from recitation.scripts.produce_sapi_program import produce_mock_program_audio

        produce_mock_program_audio(poem_path, audio_dir, genre=genre)
        if not wav_path.is_file() or not timeline_path.is_file():
            raise RuntimeError("Mock audio synthesis completed without producing robot_16k.wav and face_timeline.json")
        return wav_path, timeline_path, "mock (harmonic-pcm-16k)"

    native_script = REPO_ROOT / "recitation" / "scripts" / "produce_program_audio.py"
    if voice_engine == "xiamu":
        if not native_script.is_file():
            raise FileNotFoundError(f"Missing audio producer script: {native_script}")
        subprocess.run(
            [sys.executable, str(native_script), "--poem", str(poem_path), "--out", str(audio_dir), "--genre", genre],
            cwd=REPO_ROOT,
            check=True,
        )
        if not wav_path.is_file() or not timeline_path.is_file():
            raise RuntimeError("Native xiamu synthesis completed without producing robot_16k.wav and face_timeline.json")
        return wav_path, timeline_path, "xiamu-poetry (IndexTTS-2.5)"

    native_info = None
    if voice_engine == "auto":
        spoken_count = _spoken_line_count(poem_path)
        if spoken_count <= 64:
            native_info = _check_native_voice_ready()
            if native_info.get("ready"):
                subprocess.run(
                    [sys.executable, str(native_script), "--poem", str(poem_path), "--out", str(audio_dir), "--genre", genre],
                    cwd=REPO_ROOT,
                    check=True,
                )
                if not wav_path.is_file() or not timeline_path.is_file():
                    raise RuntimeError("Native xiamu synthesis completed without producing robot_16k.wav and face_timeline.json")
                return wav_path, timeline_path, "xiamu-poetry (IndexTTS-2.5)"
            missing_str = "; ".join(native_info.get("missing") or ["unknown prerequisites"])
            print(
                f"[warn] upstream xiamu-poetry (IndexTTS-2.5) 语音环境未就绪（{missing_str}），已自动回退到本地 Windows SAPI。",
                file=sys.stderr,
                flush=True,
            )
        else:
            native_info = {"ready": False, "missing": [f"line count {spoken_count} exceeds xiamu 64-line limit"]}
            print(
                f"[warn] 诗稿有效句数为 {spoken_count} 句（超出原生夏木单计划 64 句上限），已自动切换本地 Windows SAPI。",
                file=sys.stderr,
                flush=True,
            )

    script = REPO_ROOT / "recitation" / "scripts" / "produce_sapi_program.py"
    if not script.is_file():
        raise FileNotFoundError(f"Missing audio producer script: {script}")
    subprocess.run(
        [sys.executable, str(script), "--poem", str(poem_path), "--out", str(audio_dir), "--genre", genre],
        cwd=REPO_ROOT,
        check=True,
    )
    if not wav_path.is_file() or not timeline_path.is_file():
        raise RuntimeError("Audio synthesis completed without producing robot_16k.wav and face_timeline.json")
    if native_info and not native_info.get("ready"):
        return wav_path, timeline_path, "sapi (fallback: xiamu-poetry prerequisites missing locally)"
    return wav_path, timeline_path, "sapi"


class _MockChoreographyClient:
    """Deterministic rule-based choreographer for offline --mock pipeline verification."""

    model = "mock-choreographer"

    def complete(self, system, user, **kwargs):
        ctx = json.loads(user)
        duration = float(ctx.get("duration_s", 10.0))
        anchors = ctx.get("anchors") or {"program.start": 0.0}
        presets = ctx.get("preset_names") or ["自然", "微笑"]
        policy = ctx.get("body_choreography") or {}
        profile = ctx.get("body_profile") or {}
        neutral = list(profile.get("neutral") or [0.5] * 10)
        min_phrases = max(1, int(policy.get("min_phrases", 1)))
        max_phrases = max(min_phrases, int(policy.get("max_phrases", min_phrases)))
        min_phase = max(0.5, float(policy.get("min_phase_s", 0.5)))

        line_anchors = sorted(
            [(k, float(v)) for k, v in anchors.items() if re.fullmatch(r"line\.\d+\.start", k)],
            key=lambda item: item[1],
        )
        if not line_anchors:
            line_anchors = [("program.start", 0.0)]

        max_fit = max(1, int((duration - 0.1) / (4.0 * min_phase + 0.05)))
        target_count = min(max_phrases, max(min_phrases, min(len(line_anchors), max_fit)))
        target_count = max(1, min(target_count, max_fit))
        slot_span = max(4.0 * min_phase + 0.05, (duration - 0.1) / target_count)
        phase_d = max(min_phase, round(min(0.75, (slot_span - 0.08) / 4.0), 3))

        templates = [
            ({"left_1": 0.52}, {"left_1": 0.54, "left_3": 0.53, "left_4": 0.52}, {"left_1": 0.51}),
            ({"right_1": 0.52}, {"right_1": 0.54, "right_2": 0.52, "right_4": 0.52}, {"right_1": 0.51}),
            ({"left_1": 0.515, "right_1": 0.515}, {"left_1": 0.535, "right_1": 0.535, "waist": 0.515}, {"left_1": 0.5, "right_1": 0.5}),
        ]
        form_catalog_ref = ctx.get("form_catalog")
        if isinstance(form_catalog_ref, dict) and form_catalog_ref.get("forms"):
            ref_forms = form_catalog_ref["forms"]
            min_ref_dur = min(float(f.get("reference_duration_s") or 7.0) for f in ref_forms)
            closing_form = next((f for f in ref_forms if str(f.get("form_id")) == "12"), ref_forms[0])
            clips = []
            cursor = 0.0
            slot = 0
            while duration - cursor >= min_ref_dur - 1e-6:
                remaining = duration - cursor
                picked = None
                for offset in range(len(ref_forms)):
                    cand = ref_forms[(slot + offset) % len(ref_forms)]
                    cand_dur = float(cand.get("reference_duration_s") or 7.0)
                    if cand_dur <= remaining + 1e-6:
                        picked = cand
                        break
                if picked is None:
                    picked = min(ref_forms, key=lambda f: float(f.get("reference_duration_s") or 7.0))
                ref_dur = float(picked.get("reference_duration_s") or 7.0)
                clip_start = round(cursor, 6)
                clip_len = math.floor((duration - clip_start) * 1_000_000.0 + 1e-9) / 1_000_000.0 if remaining <= ref_dur + 1e-6 else round(ref_dur, 6)
                clips.append({
                    "id": f"mock-form-{picked['form_id']}-{slot + 1}",
                    "kind": "form",
                    "form_id": str(picked["form_id"]),
                    "at": clip_start,
                    "duration_s": clip_len,
                })
                cursor = round(clip_start + clip_len, 6)
                slot += 1
            tail_rem = math.floor((duration - round(cursor, 6)) * 1_000_000.0 + 1e-9) / 1_000_000.0
            if tail_rem > 0.02:
                tail_form = closing_form if clips else ref_forms[0]
                clip_start = round(cursor, 6)
                clips.append({
                    "id": f"mock-form-{tail_form['form_id']}-{slot + 1}",
                    "kind": "form",
                    "form_id": str(tail_form["form_id"]),
                    "at": clip_start,
                    "duration_s": math.floor((duration - clip_start) * 1_000_000.0 + 1e-9) / 1_000_000.0,
                })
        else:
            clips = []
            cursor = 0.0
            for idx in range(target_count):
                anchor_t = line_anchors[idx % len(line_anchors)][1] if idx < len(line_anchors) else cursor
                start = max(cursor, min(anchor_t, duration - 4.0 * phase_d - 0.05))
                if start + 4.0 * phase_d > duration - 0.02:
                    break
                prep_d, peak_d, retr_d = templates[idx % len(templates)]
                # Keep every offset anchored around profile neutral within ±0.04
                def shift(delta_map):
                    channels = ["left_1", "left_2", "left_3", "left_4", "neck_yaw", "waist", "right_1", "right_2", "right_3", "right_4"]
                    return {ch: round(max(0.0, min(1.0, neutral[channels.index(ch)] + (val - 0.5))), 4) for ch, val in delta_map.items()}

                clips.append({
                    "id": f"mock-gesture-{idx + 1}",
                    "kind": "gesture",
                    "at": round(start, 3),
                    "prepare_s": phase_d,
                    "stroke_s": phase_d,
                    "hold_s": phase_d,
                    "retract_s": phase_d,
                    "prepare": shift(prep_d),
                    "peak": shift(peak_d),
                    "retract": shift(retr_d),
                })
                cursor = start + 4.0 * phase_d + 0.04

        cues = [{"kind": "preset", "name": presets[0], "at": {"anchor": "program.start", "offset_s": 0.0}, "duration": min(0.8, max(0.2, duration * 0.2)), "intensity": 0.25, "note": "开场静观"}]
        if len(line_anchors) >= 2 and len(presets) >= 2:
            mid_t = line_anchors[len(line_anchors) // 2][1]
            if 0.1 < mid_t < duration - 0.3:
                cues.append({
                    "kind": "preset",
                    "name": presets[1],
                    "at": round(mid_t, 3),
                    "duration": min(0.9, max(0.2, duration - mid_t - 0.05)),
                    "intensity": 0.35,
                    "note": "诗意展开",
                })
        return {
            "content": json.dumps({"body_program": {"neck_owner": "body", "clips": clips}, "face_cues": cues}, ensure_ascii=False),
            "usage": {"total_tokens": 0},
        }


def _build_project_file(
    work_dir: Path,
    *,
    title: str,
    poem_path: Path,
    audio_path: Path,
    timeline_path: Path,
    sdk_root: Path,
    body_profile_path: Path,
    reviewed_for_hardware: bool = False,
    form_catalog_path: Path | None = None,
    head_offset_gain: float | None = None,
) -> Path:
    project_path = work_dir / "program-project.json"
    payload = {
        "schema": "vf-program-project-1",
        "title": f"{title} · 音频、表情与上肢节目",
        "poem": str(poem_path.resolve()),
        "audio": str(audio_path.resolve()),
        "face_timeline": str(timeline_path.resolve()),
        "sdk_root": str(sdk_root.resolve()),
        "body_profile": str(body_profile_path.resolve()),
        "gaze": {"yaw": 0.0, "pitch": 0.0},
        "head_control_mode": "autonomous_mouth_v1",
        "hardware": {
            "reviewed_for_hardware": bool(reviewed_for_hardware),
            "note": (
                "已标注硬件复核。" if reviewed_for_hardware
                else "未手工标注硬件复核；实机播放时受 ±0.05 中性安全包络约束。"
            ),
        },
    }
    if form_catalog_path is not None:
        payload["form_catalog"] = str(form_catalog_path.resolve())
        if head_offset_gain is not None:
            payload["head_offset_gain"] = float(head_offset_gain)
    audio_report = timeline_path.resolve().parent / "audio_report.json"
    if audio_report.is_file():
        payload["audio_pipeline_revision"] = read_json(audio_report).get("pipeline_revision")
    character_timeline_path = timeline_path.resolve().parent / "text_timeline.json"
    if character_timeline_path.is_file():
        payload["text_timeline"] = str(character_timeline_path)
    write_json(project_path, payload)
    return project_path


def find_reusable_program(
    title: str,
    lines: list[str],
    programs_root: Path | None,
    *,
    program_out: Path | None = None,
    form_catalog_sha256: str | None = None,
    expected_audio_sha256: str | None = None,
) -> tuple[Path, dict] | None:
    """Return an existing verified program matching this poem so we never rebuild unnecessarily."""
    raw_lines = [str(line) for line in lines if isinstance(line, str)]
    spoken_lines = [line.strip() for line in raw_lines if line.strip()]
    if not spoken_lines:
        return None
    candidate_hashes = {
        hashlib.sha256(json.dumps(raw_lines, ensure_ascii=False).encode("utf-8")).hexdigest(),
        hashlib.sha256(json.dumps(spoken_lines, ensure_ascii=False).encode("utf-8")).hexdigest(),
    }
    clean_title = (title or "").strip()

    candidates: list[Path] = []
    seen: set[Path] = set()
    if program_out is not None:
        out_resolved = Path(program_out).resolve()
        if (out_resolved / "program_manifest.json").is_file():
            candidates.append(out_resolved)
            seen.add(out_resolved)

    if programs_root is not None:
        root_resolved = Path(programs_root).resolve()
        if root_resolved.is_dir():
            discovered = []
            for manifest in root_resolved.rglob("program_manifest.json"):
                pkg_dir = manifest.parent.resolve()
                if pkg_dir in seen or any(part.is_symlink() for part in [pkg_dir, *pkg_dir.parents]):
                    continue
                try:
                    mtime = manifest.stat().st_mtime
                except OSError:
                    mtime = 0.0
                discovered.append((mtime, pkg_dir))
            discovered.sort(key=lambda item: item[0], reverse=True)
            for _, pkg_dir in discovered:
                candidates.append(pkg_dir)
                seen.add(pkg_dir)

    for candidate_dir in candidates:
        try:
            loaded = load_program(candidate_dir)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if loaded.get("body_sha256") not in candidate_hashes:
            continue
        if not _uses_current_audio_pipeline(loaded) or not _uses_current_mouth(loaded) or not _uses_default_head(loaded):
            continue
        if form_catalog_sha256 and not _uses_form_catalog(loaded, form_catalog_sha256):
            continue
        if expected_audio_sha256 and (loaded.get("provenance") or {}).get("source_audio_sha256") != expected_audio_sha256:
            continue
        pkg_title = str(loaded.get("title") or "").strip()
        if not clean_title or not pkg_title or clean_title == pkg_title or pkg_title.startswith(clean_title) or clean_title in pkg_title:
            return candidate_dir, loaded
    return None


def _uses_current_audio_pipeline(program: dict) -> bool:
    from .cangwu_audio import enabled
    from .recitation_options import PIPELINE_REVISION
    return not enabled() or program.get("provenance", {}).get("audio_pipeline_revision") == PIPELINE_REVISION


def _uses_current_mouth(program: dict) -> bool:
    from .mouth_program import BILABIAL_CLOSURE_MODE
    # Historical programs remain explicitly playable. Fresh production uses
    # the local 60/80 ms closure strategy rather than the earlier 80 ms mode.
    mouth = program.get("mouth")
    return mouth is None or mouth.get("bilabial_closure_mode") == BILABIAL_CLOSURE_MODE


def _uses_default_head(program: dict) -> bool:
    return program.get("head_control_mode") == "autonomous_mouth_v1"


def _uses_form_catalog(program: dict, catalog_sha256: str) -> bool:
    return (program.get("provenance", {}).get("form_catalog_sha256") == catalog_sha256
            and program.get("mouth") is not None
            and bool(program.get("body", {}).get("events")))


def run_live_pipeline(
    *,
    work_dir: Path,
    topic: str | None = None,
    max_lines: int = 8,
    extra_requirements: str = "",
    aesthetic: bool = False,
    poem_path: Path | None = None,
    audio_dir: Path | None = None,
    program_out: Path | None = None,
    sdk_root: Path = DEFAULT_LOCAL_SDK,
    body_profile: Path = DEFAULT_BODY_PROFILE,
    form_catalog: Path | None = None,
    body_source: str = "forms",
    genre: str = "gushi",
    voice_engine: str = "auto",
    env_file: Path = DEFAULT_ENV_FILE,
    model: str | None = None,
    plan_retries: int = 2,
    overwrite: bool = False,
    mode: str = "simulate",
    transport: str = "auto",
    host: str | None = None,
    user: str = "robot",
    port: int = 22,
    identity: Path | None = None,
    password_env: str | None = None,
    password_stdin: bool = False,
    remote_sdk: str = DEFAULT_REMOTE_SDK,
    remote_root: str = DEFAULT_REMOTE_ROOT,
    domain_id: int = 100,
    dds_profile: str | None = None,
    telemetry: Path = DEFAULT_TELEMETRY,
    allow_unreviewed_safe: bool = True,
    fast_simulate: bool = False,
    dry_run_live: bool = False,
    client_factory=None,
    progress_cb=None,
    on_program_ready=None,
    on_telemetry_event=None,
    mock_choreography: bool = False,
    existing_program_dir: Path | None = None,
    programs_root: Path | None = None,
    ssh_runner=None,
    cancel_event=None,
) -> dict:
    """Execute the full non-blocking robot performance pipeline and update status.txt."""
    if mode not in ("build-only", "simulate", "live"):
        raise ValueError("mode must be one of build-only, simulate, live")
    if body_source not in ("forms", "llm"):
        raise ValueError("body_source must be forms or llm")
    if mode == "live" and not host:
        raise ValueError("live 模式必须显式传入 --host（不进入交互等待）")

    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    program_out = Path(program_out).resolve() if program_out else (REPO_ROOT / "var" / "programs" / work_dir.name).resolve()
    explicit_audio_dir = audio_dir is not None
    audio_dir = Path(audio_dir).resolve() if audio_dir else (work_dir / "audio").resolve()
    resolved_poem = Path(poem_path).resolve() if poem_path else (work_dir / "creation" / "poem.json").resolve()

    state = {
        "run_id": work_dir.name,
        "mode": mode,
        "host": host,
        "status": "running",
        "current_stage": "initializing",
        "completed_stages": [],
        "started_at_utc": _utc_now(),
        "updated_at_utc": _utc_now(),
        "updated_at_local": _local_now(),
        "poem_title": None,
        "poem_path": str(resolved_poem),
        "voice_engine": voice_engine,
        "audio_path": None,
        "duration_s": None,
        "program_dir": str(program_out),
        "reused_program": False,
        "preview_html": None,
        "transport": transport,
        "hardware_review_mode": "unreviewed_safe_bounds" if allow_unreviewed_safe else "strict_reviewed_only",
        "execution_status": "pending",
        "last_error": None,
        "stage_history": [],
    }

    def mark(stage: str, stage_state: str, detail: str = "") -> None:
        if mode=='live' and cancel_event is not None and cancel_event.is_set():
            raise InterruptedError('用户已请求立即停止，本次播放已取消')
        state["current_stage"] = f"{stage}: {stage_state}" + (f" ({detail})" if detail else "")
        state["stage_history"].append({
            "at_local": _local_now(),
            "stage": stage,
            "state": stage_state,
            "detail": detail,
        })
        if stage_state == "done" and stage not in state["completed_stages"]:
            state["completed_stages"].append(stage)
        write_pipeline_status(work_dir, state)
        if progress_cb is not None:
            try:
                progress_cb({
                    "event": "pipeline_stage",
                    "stage": stage,
                    "state": stage_state,
                    "detail": detail,
                    "completed_stages": list(state["completed_stages"]),
                    "poem_title": state.get("poem_title"),
                    "program_id": state.get("program_id"),
                })
            except Exception:
                pass

    def _make_client():
        if client_factory is not None:
            return client_factory()
        if mock_choreography:
            return _MockChoreographyClient()
        from poetry_agent.client import DeepSeekClient, load_env
        load_env(Path(env_file))
        return DeepSeekClient(model=model)

    write_pipeline_status(work_dir, state)
    password_runner = ssh_runner
    try:
        program = None
        reused = False
        catalog = None
        catalog_sha256 = None
        # Explicit playback preserves the selected sealed package. New production
        # validates the default catalog before any paid creation or audio request.
        if existing_program_dir is None and body_source == "forms":
            from .form_catalog import load_catalog
            from verseforge_config import load_config
            mark("catalog", "running", "checking 22-form body/head package")
            catalog = load_catalog(form_catalog or load_config().get("form_catalog") or None)
            form_catalog = catalog.path
            catalog_sha256 = file_hash(catalog.path)
            state["body_source"] = "forms"
            state["form_catalog_sha256"] = catalog_sha256
            # Never overwrite or implicitly replay an old free-form program.
            original_out = program_out
            suffix = 0
            while (program_out / "program_manifest.json").is_file() and not overwrite:
                cached_program = load_program(program_out)
                if (_uses_form_catalog(cached_program, catalog_sha256)
                        and _uses_current_mouth(cached_program)
                        and _uses_default_head(cached_program)
                        and _uses_current_audio_pipeline(cached_program)):
                    break
                suffix += 1
                program_out = original_out.with_name(f"{original_out.name}-forms-{suffix}")
            state["program_dir"] = str(program_out)
            mark("catalog", "done", f"{len(catalog)} forms; mouth channels excluded")
        if existing_program_dir is not None:
            reused_dir = Path(existing_program_dir).resolve()
            mark("poem", "skipped", f"using existing program {reused_dir.name}")
            mark("audio", "skipped", "reusing verified program")
            mark("plan", "skipped", "reusing verified program")
            mark("build", "running", f"verifying {reused_dir.name}")
            program = load_program(reused_dir)
            program_out = reused_dir
            reused = True
            title = str(program.get("title") or reused_dir.name)
            state["poem_title"] = title
            state["program_dir"] = str(program_out)
            state["duration_s"] = program.get("duration_s")
            state["voice_engine"] = "reused (verified package)"
            state["audio_path"] = (program.get("audio") or {}).get("path")
            state["reused_program"] = True
            mark("build", "done", f"reused {len(program['body']['events'])} body events")
        else:
            # 1. Poem creation or verification
            mark("poem", "running")
            if topic and (overwrite or not resolved_poem.is_file()):
                mark("poem", "running", f"composing topic={topic}")
                _create_poem_from_topic(
                    topic=topic,
                    genre=genre,
                    max_lines=max_lines,
                    extra_requirements=extra_requirements,
                    aesthetic=aesthetic,
                    out_path=resolved_poem,
                    client=_make_client(),
                    max_attempts=1 + max(0, plan_retries),
                )
            if not resolved_poem.is_file():
                raise FileNotFoundError(f"Poem JSON not found: {resolved_poem}（可传 --topic 从头创作新诗）")
            raw_poem = read_json(resolved_poem)
            poem_obj = raw_poem.get("poem", raw_poem)
            title = poem_obj.get("title")
            lines = poem_obj.get("lines")
            if not isinstance(title, str) or not title.strip() or not isinstance(lines, list) or not lines:
                raise ValueError("Poem JSON must contain non-empty title and lines")
            state["poem_title"] = title
            mark("poem", "done", f"{title} ({len(lines)} lines)")

            # Check reusable verified package before audio/plan/build unless overwrite=True
            from .cangwu_audio import enabled as cangwu_enabled
            # The web cache is revision-specific. A generic poem-text match could reuse
            # a verified package built with SAPI or an earlier summer-wood checkpoint.
            if not overwrite and not explicit_audio_dir and not (voice_engine in ("auto", "xiamu", "native") and cangwu_enabled()):
                matched = find_reusable_program(
                    title,
                    lines,
                    programs_root if programs_root is not None else (REPO_ROOT / "var" / "programs"),
                    program_out=program_out,
                    form_catalog_sha256=catalog_sha256,
                )
                if matched is not None:
                    reused_dir, program = matched
                    program_out = reused_dir
                    reused = True
                    state["program_dir"] = str(program_out)
                    state["duration_s"] = program.get("duration_s")
                    state["voice_engine"] = "reused (verified package)"
                    state["audio_path"] = (program.get("audio") or {}).get("path")
                    state["reused_program"] = True
                    mark("audio", "skipped", f"reusing verified program {reused_dir.name}")
                    mark("plan", "skipped", f"reusing verified program {reused_dir.name}")
                    mark("build", "done", f"reused {reused_dir.name} ({len(program['body']['events'])} body events)")

            if not reused:
                # 2. Audio & face_timeline
                mark("audio", "running")
                if topic and overwrite and audio_dir.exists():
                    import shutil
                    shutil.rmtree(audio_dir)
                wav_path, timeline_path, actual_voice = _ensure_audio(
                    resolved_poem, audio_dir, genre=genre, voice_engine=voice_engine
                )
                wav_sha = file_hash(wav_path)
                timeline = read_json(timeline_path)
                state["voice_engine"] = actual_voice
                state["audio_path"] = str(wav_path)
                state["duration_s"] = timeline.get("duration")
                mark("audio", "done", f"duration={state['duration_s']}s, voice={actual_voice}")

                # 3 & 4. Plan + Build + Verify (reuse existing verified package unless overwrite=True or audio/catalog changed)
                reusable_existing = None
                if not overwrite and (program_out / "program_manifest.json").is_file():
                    try:
                        candidate_existing = load_program(program_out)
                        audio_matches = (candidate_existing.get("provenance") or {}).get("source_audio_sha256") == wav_sha
                        catalog_matches = catalog_sha256 is None or _uses_form_catalog(candidate_existing, catalog_sha256)
                        if audio_matches and catalog_matches and _uses_current_audio_pipeline(candidate_existing) and _uses_current_mouth(candidate_existing) and _uses_default_head(candidate_existing):
                            reusable_existing = candidate_existing
                    except (OSError, ValueError, KeyError, TypeError):
                        reusable_existing = None
                if reusable_existing is not None:
                    mark("plan", "skipped", "reusing verified program")
                    mark("build", "running", "verifying existing program")
                    program = reusable_existing
                    reused = True
                    state["reused_program"] = True
                    mark("build", "done", f"reused {len(program['body']['events'])} body events")
                else:
                    mark("plan", "running", f"max_attempts={1 + max(0, plan_retries)}")
                    effective_body_profile = Path(body_profile)
                    if (
                        body_source == "forms"
                        and catalog is not None
                        and effective_body_profile.resolve() == DEFAULT_BODY_PROFILE.resolve()
                        and DEFAULT_POEM22_BODY_PROFILE.is_file()
                    ):
                        is_real_poem_pkg = "poem_action_package" in str(catalog.path)
                        if not is_real_poem_pkg:
                            try:
                                raw_cat = read_json(catalog.path)
                                is_real_poem_pkg = isinstance(raw_cat.get("body"), dict) and "default" in raw_cat["body"]
                            except Exception:
                                is_real_poem_pkg = False
                        if is_real_poem_pkg:
                            effective_body_profile = DEFAULT_POEM22_BODY_PROFILE
                    reviewed_flag = bool(read_json(effective_body_profile).get("reviewed_for_hardware", False))
                    project_path = _build_project_file(
                        work_dir,
                        title=title,
                        poem_path=resolved_poem,
                        audio_path=wav_path,
                        timeline_path=timeline_path,
                        sdk_root=Path(sdk_root),
                        body_profile_path=effective_body_profile,
                        reviewed_for_hardware=reviewed_flag,
                        form_catalog_path=Path(form_catalog) if form_catalog else None,
                        head_offset_gain=1.0 if (reviewed_flag and form_catalog) else None,
                    )
                    plan_out = program_out.with_name(program_out.name + "-plan")
                    client = None
                    if catalog is not None and client_factory is None and not mock_choreography:
                        try:
                            client = _make_client()
                        except Exception:
                            mark("plan", "running", "no API key; falling back to local 22-form planner")
                            from .form_catalog import write_form_project
                            planned_project = write_form_project(project_path, catalog, plan_out)
                            client = False
                    if client is not False:
                        if client is None:
                            client = _make_client()
                        if catalog is not None and client_factory is None and not mock_choreography:
                            try:
                                planned_project = plan_project(
                                    project_path,
                                    client,
                                    plan_out,
                                    max_attempts=1 + max(0, plan_retries),
                                    overwrite=True,
                                    sanitize=True,
                                )
                            except (ValueError, KeyError, TypeError, RuntimeError, TimeoutError, OSError) as exc:
                                mark("plan", "running", f"22-form agent failed ({exc}); falling back to local complete 22-form planner")
                                from .form_catalog import write_form_project
                                planned_project = write_form_project(project_path, catalog, plan_out)
                        else:
                            planned_project = plan_project(
                                project_path,
                                client,
                                plan_out,
                                max_attempts=1 + max(0, plan_retries),
                                overwrite=True,
                                sanitize=True,
                            )
                    mark("plan", "done", str(plan_out.name))

                    mark("build", "running")
                    program = build_program(planned_project, program_out, overwrite=True)
                    program = load_program(program_out)
                    if (program.get("provenance") or {}).get("source_audio_sha256") != wav_sha:
                        raise RuntimeError("Built program source_audio_sha256 does not match selected audio WAV")
                    mark("build", "done", f"face_frames={len(program['face']['frames'])}, body_events={len(program['body']['events'])}")

        # 5. Preview HTML & notify ready (auto-open display stage synchronously before execution)
        mark("preview", "running")
        preview_path = program_out.with_name(program_out.name + "-preview.html")
        if not preview_path.is_file() or overwrite or not reused:
            write_preview(program, preview_path)
        program_id = file_hash(program_out / "program_manifest.json")
        state["program_id"] = program_id
        state["preview_html"] = str(preview_path)
        mark("preview", "done", preview_path.name)
        if on_program_ready is not None:
            on_program_ready({
                "program_dir": str(program_out),
                "program_id": program_id,
                "title": program.get("title", title),
                "duration_s": program.get("duration_s"),
                "preview_html": str(preview_path),
                "mode": mode,
            })

        # 6. Execute (build-only / simulate / live)
        execution_report = None
        signal_verification = {
            "mode": mode,
            "transport": transport,
            "host": host,
            "program_id": program_id,
            "session_id": None,
            "counts": {"audio_chunks": 0, "face": 0, "body": 0, "body_frames": 0},
            "hal_feedback_count": 0,
            "telemetry_file": str(telemetry) if telemetry else None,
            "dispatched_verified": False,
        }
        if mode == "build-only":
            state["execution_status"] = "skipped (build-only)"
            mark("execute", "skipped", "build-only")
        elif mode == "simulate":
            mark("execute", "running", "simulate (dry-run)")
            from .robot_runtime import DryRunTransport, TelemetryJournal, play_program
            journal = TelemetryJournal(telemetry) if telemetry else None

            def _emit_sim(row):
                if journal:
                    journal.append(row)
                if row.get("session_id"):
                    signal_verification["session_id"] = row["session_id"]
                if isinstance(row.get("counts"), dict):
                    signal_verification["counts"] = dict(row["counts"])
                if on_telemetry_event is not None:
                    try:
                        on_telemetry_event(row)
                    except Exception:
                        pass

            execution_report = play_program(
                program,
                DryRunTransport(),
                realtime=not fast_simulate,
                emit=_emit_sim,
            )
            report_path = work_dir / "simulate-report.json"
            write_json(report_path, execution_report)
            state["execution_status"] = execution_report.get("status", "unknown")
            signal_verification["transport"] = execution_report.get("transport", "dry_run")
            signal_verification["session_id"] = execution_report.get("session_id") or signal_verification["session_id"]
            signal_verification["counts"] = dict(execution_report.get("counts") or signal_verification["counts"])
            counts = signal_verification["counts"]
            signal_verification["dispatched_verified"] = bool(
                execution_report.get("status") == "dispatched"
                and (counts.get("audio_chunks", 0) > 0 or counts.get("face", 0) > 0 or counts.get("body", 0) > 0)
            )
            mark("execute", "done", f"simulate={state['execution_status']}")
        else:
            mark("execute", "running", f"live host={host}")
            config = RobotConnection(
                host=host,
                user=user,
                port=port,
                identity=str(identity) if identity else None,
                remote_sdk=remote_sdk,
                remote_root=remote_root,
                domain_id=domain_id,
                dds_profile=dds_profile,
            )
            if not dry_run_live and password_runner is None and (password_env or password_stdin):
                if password_env:
                    secret = os.environ.get(password_env, "")
                    if not secret:
                        raise ValueError(f"环境变量 {password_env} 未设置或为空")
                else:
                    secret = getpass.getpass("SSH password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")
                password_runner = ParamikoRunner(config, secret)
                del secret

            def _track_live_event(row):
                if row.get("session_id"):
                    signal_verification["session_id"] = row["session_id"]
                if isinstance(row.get("counts"), dict):
                    signal_verification["counts"] = dict(row["counts"])
                if row.get("event") == "hal_feedback":
                    signal_verification["hal_feedback_count"] += 1
                if row.get("transport"):
                    signal_verification["transport"] = row["transport"]
                if on_telemetry_event is not None:
                    try:
                        on_telemetry_event(row)
                    except Exception:
                        pass

            deployer = RobotDeployer(
                config,
                telemetry=telemetry,
                on_event=_track_live_event,
                **({"run": password_runner, "popen": password_runner.popen} if password_runner else {}),
            )
            try:
                sdk = inspect_local_sdk(Path(sdk_root))
            except (ValueError, OSError) as exc:
                sdk = {"sdk_root": str(Path(sdk_root)), "warning": f"local SDK not inspected ({exc}); using remote_sdk={remote_sdk}"}
            deployment = build_deployment(program_out)
            steps = [{"local_sdk": sdk}]
            mark("upload", "running", f"release={deployment['release']}")
            steps.append(deployer.upload(deployment, dry_run=dry_run_live))
            mark("upload", "done", deployment["release"])
            mark("check", "running", f"transport={transport}")
            steps.append(deployer.check(deployment, program=True, dry_run=dry_run_live, transport=transport))
            mark("check", "done")
            mark("play", "running", f"transport={transport}, {'allow_unreviewed_safe' if allow_unreviewed_safe else 'strict'}")
            play_res = deployer.play(
                deployment,
                dry_run=dry_run_live,
                allow_unreviewed_safe=allow_unreviewed_safe,
                transport=transport,
                **({'reset_stop_marker':False} if cancel_event is not None else {}),
            )
            steps.append(play_res)
            execution_report = {"operation": "live_play", "host": host, "dry_run": dry_run_live, "steps": steps}
            write_json(work_dir / "live-execution-report.json", execution_report)
            state["execution_status"] = play_res.get("status", "unknown")
            signal_verification["session_id"] = play_res.get("session_id") or signal_verification["session_id"]
            signal_verification["dispatched_verified"] = bool(
                not dry_run_live
                and play_res.get("status") == "remote_command_completed"
                and play_res.get("runtime_status") in ("dispatched", "dispatched_unconfirmed")
            )
            mark("play", "done", f"status={state['execution_status']}")
            mark("execute", "done", f"live={state['execution_status']}")

        state["signal_verification"] = signal_verification
        state["status"] = "completed"
        state["current_stage"] = "completed"
        write_pipeline_status(work_dir, state)
        return {
            "status": "completed",
            "status_file": str(work_dir / "status.txt"),
            "program_dir": str(program_out),
            "program_id": program_id,
            "reused_program": reused,
            "preview_html": state["preview_html"],
            "execution": execution_report,
            "signal_verification": signal_verification,
            "state": state,
        }
    except KeyboardInterrupt:
        state["status"] = "interrupted"
        state["last_error"] = "KeyboardInterrupt"
        write_pipeline_status(work_dir, state)
        raise
    except Exception as exc:
        state["status"] = "failed"
        state["last_error"] = f"{type(exc).__name__}: {exc}"
        write_pipeline_status(work_dir, state)
        raise
    finally:
        if password_runner and password_runner is not ssh_runner:
            password_runner.close()
