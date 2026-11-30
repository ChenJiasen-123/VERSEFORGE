"""Ingest and normalize poem outputs from VFEngine (Studio, CLI, Classical Agent, or raw JSON).

Responsibilities:
- Parse modern poems (including RPE-GA v6 empty-string stanza breaks) and classical forms.
- Lock original text with SHA-256 (`poetry_agent.context_review.body_hash`) so downstream
  choreography and TTS pronunciation fixes can never alter poem text.
- Harvest upstream modern-poetry generation signals (`expansion_output` anchors, `brief`
  expression plans, `style_engine` diagnostics, and `poetry_agent.style.stylometry` surface
  features) into `UpstreamReference` for the Choreographer.
- Extract contextual pronunciation hints (`reading_review` or explicit polyphone table).
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from poetry_agent.context_review import body_hash
from poetry_agent.style import stylometry
from .contracts import PoemPacket, SpokenLine, UpstreamReference

SUPPORTED_GENRES = ("modern", "wujue", "qijue", "wulv", "qilv", "ci")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")

DEFAULT_CLASSICAL_POLYPHONES: dict[str, str] = {
    "更声": "耕声",
    "旧裳": "旧常",
    "衣裳": "衣常",
    "寒裳": "寒常",
    "不成行": "不成杭",
    "泪成行": "泪成杭",
    "雁行": "雁杭",
}


def _extract_spoken_lines(raw_lines: list[str]) -> list[SpokenLine]:
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ValueError("诗稿缺少有效 lines 列表")
    for item in raw_lines:
        if not isinstance(item, str) or "\n" in item or "\r" in item:
            raise ValueError("诗稿 lines 须为单行字符串数组")

    if not any(text.strip() for text in raw_lines):
        raise ValueError("诗稿正文不能为空")

    spoken: list[SpokenLine] = []
    stanza_idx = 0
    pending_break = False

    for raw_idx, raw_text in enumerate(raw_lines):
        stripped = raw_text.strip()
        if not stripped:
            if spoken:
                pending_break = True
            continue
        if pending_break:
            spoken[-1] = SpokenLine(
                line_index=spoken[-1].line_index,
                raw_line_index=spoken[-1].raw_line_index,
                stanza_index=spoken[-1].stanza_index,
                is_stanza_end=True,
                text=spoken[-1].text,
                char_count=spoken[-1].char_count,
            )
            stanza_idx += 1
            pending_break = False

        han_count = len(_HAN_RE.findall(stripped))
        spoken.append(
            SpokenLine(
                line_index=len(spoken),
                raw_line_index=raw_idx,
                stanza_index=stanza_idx,
                is_stanza_end=False,
                text=stripped,
                char_count=max(1, han_count),
            )
        )

    spoken[-1] = SpokenLine(
        line_index=spoken[-1].line_index,
        raw_line_index=spoken[-1].raw_line_index,
        stanza_index=spoken[-1].stanza_index,
        is_stanza_end=True,
        text=spoken[-1].text,
        char_count=spoken[-1].char_count,
    )
    return spoken


def _extract_pronunciation_hints(payload: dict[str, Any], genre: str, raw_lines: list[str]) -> dict[str, str]:
    hints: dict[str, str] = {}
    body_text = "\n".join(raw_lines)
    if genre != "modern":
        for phrase, alias in DEFAULT_CLASSICAL_POLYPHONES.items():
            if phrase in body_text:
                hints[phrase] = alias

    explicit = payload.get("pronunciation_fixes") or payload.get("pronunciation_aliases")
    if isinstance(explicit, dict):
        for key, val in explicit.items():
            if isinstance(key, str) and key:
                if isinstance(val, str) and val:
                    hints[key] = val
                elif isinstance(val, list) and val and isinstance(val[0], str):
                    hints[key] = val[0]
    return hints


def _extract_upstream_reference(
    payload: dict[str, Any],
    genre: str,
    raw_lines: list[str],
    spoken_lines: list[SpokenLine],
) -> UpstreamReference:
    """Harvest upstream VFEngine planning & stylometry data without requiring extra LLM calls."""
    ref = UpstreamReference()

    # 1. Expansion anchor (`studio.py` -> `expansion_output.adopted_anchor`)
    exp = payload.get("expansion_output")
    if isinstance(exp, dict) and isinstance(exp.get("adopted_anchor"), dict):
        anchor = exp["adopted_anchor"]
        ref.entry_anchor = str(anchor.get("entry_anchor") or "")
        ref.world_scale = str(anchor.get("world_scale") or "")
        ref.stance_and_relation = str(anchor.get("stance_and_relation") or "")
        ref.arc_turn = str(anchor.get("arc_turn") or "")

    # 2. Studio expression plan (`brief.expression_options[selected_direction]`)
    brief = payload.get("brief")
    if isinstance(brief, dict):
        options = brief.get("expression_options")
        sel = brief.get("selected_direction", 0)
        if isinstance(options, list) and isinstance(sel, int) and 0 <= sel < len(options):
            opt = options[sel]
            if isinstance(opt, dict):
                ref.experience = str(opt.get("experience") or "")
                ref.movement = str(opt.get("movement") or "")
                ref.present_detail = str(opt.get("present_detail") or "")

    # 3. Style engine diagnostics (`style_engine.final_diagnostics`) + surface stylometry
    se = payload.get("style_engine")
    if isinstance(se, dict):
        ref.style_mode = str(se.get("mode") or "")
        diag = se.get("final_diagnostics")
        if isinstance(diag, dict):
            attr = diag.get("attribution")
            if isinstance(attr, dict):
                ref.attribution_label = str(attr.get("label") or "")
                ref.attribution_confidence = float(attr.get("confidence") or 0.0)

    if genre == "modern":
        prof = stylometry.profile("\n".join(raw_lines))
        ref.unpunctuated_break_rate = round(float(prof.get("unpunctuated_break_rate", 0.0)), 3)
        ref.mid_line_space_rate = round(float(prof.get("mid_line_space_rate", 0.0)), 3)
        ref.anaphora_rate = round(float(prof.get("anaphora_rate", 0.0)), 3)
        ref.first_last_return = round(float(prof.get("first_last_return", 0.0)), 3)

    # 4. Per-line observable delivery cues
    line_cues: list[dict[str, Any]] = []
    for sp in spoken_lines:
        t = sp.text
        has_end_punct = bool(t) and t[-1] in stylometry.LINE_END_PUNCT
        line_cues.append({
            "line_index": sp.line_index,
            "unpunctuated_break": not has_end_punct,
            "mid_line_space": bool(re.search(r"[\u4e00-\u9fff]\s+[\u4e00-\u9fff]", t)),
            "is_question": ("？" in t or "?" in t),
            "is_exclaim": ("！" in t or "!" in t),
            "is_imperative": t.startswith(stylometry.IMPERATIVE_START),
        })
    ref.line_cues = line_cues
    return ref


def load_poem_packet(
    source: dict[str, Any] | str | Path,
    *,
    genre_override: str | None = None,
    allow_unverified: bool = True,
) -> PoemPacket:
    """Convert any VFEngine output payload or JSON path into a normalized `PoemPacket`."""
    if isinstance(source, (str, Path)):
        payload = json.loads(Path(source).read_text(encoding="utf-8-sig"))
    elif isinstance(source, dict):
        payload = source
    else:
        raise TypeError("诗稿输入须为字典或 JSON 文件路径")

    if "cases" in payload and isinstance(payload["cases"], list) and payload["cases"]:
        first = payload["cases"][0]
        if isinstance(first, list) and len(first) == 3 and isinstance(first[2], dict):
            case_id, case_genre, poem_obj = first
            payload = {"run_id": str(case_id), "genre": str(case_genre), "poem": poem_obj}

    if "poem" in payload and isinstance(payload["poem"], dict):
        poem_obj = payload["poem"]
        if "protocol" in payload and str(payload["protocol"]).startswith("studio"):
            source_protocol = str(payload["protocol"])
        elif "kernel" in payload or "source_selection" in payload:
            source_protocol = "classical_agent"
        else:
            source_protocol = "vf_cli_run"
    elif "title" in payload and ("lines" in payload or "display_lines" in payload):
        poem_obj = {
            "title": payload["title"],
            "lines": payload.get("display_lines") or payload["lines"],
        }
        source_protocol = "raw_poem"
    else:
        raise ValueError("无法从输入中识别 VFEngine 诗稿字段（需包含 poem 或 title/lines）")

    if not allow_unverified:
        status = payload.get("status")
        if status not in (None, "completed", "constraints_passed", "ready_to_submit"):
            raise ValueError(f"诗稿尚未通过上游约束门禁（status={status}），拒绝进入舞台编排")

    title = poem_obj.get("title")
    raw_lines = poem_obj.get("lines")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("诗稿缺少有效标题")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ValueError("诗稿缺少有效 lines")

    genre = (
        genre_override
        or payload.get("genre")
        or (payload.get("task") or {}).get("genre")
        or (payload.get("brief") or {}).get("genre")
        or "modern"
    )
    if genre not in SUPPORTED_GENRES:
        raise ValueError(f"不支持的诗体类型: {genre}")

    spoken_lines = _extract_spoken_lines(raw_lines)
    digest = body_hash(raw_lines)
    poem_id = str(payload.get("run_id") or payload.get("id") or digest[:12] or uuid4().hex[:12])
    hints = _extract_pronunciation_hints(payload, genre, raw_lines)
    upstream_ref = _extract_upstream_reference(payload, genre, raw_lines, spoken_lines)

    style_meta: dict[str, Any] = {}
    for key in ("style_engine", "expansion_output", "model", "prompt_version", "status"):
        if key in payload and payload[key] is not None:
            style_meta[key] = payload[key]

    return PoemPacket(
        poem_id=poem_id,
        title=title.strip(),
        raw_lines=list(raw_lines),
        spoken_lines=spoken_lines,
        genre=genre,
        body_sha256=digest,
        source_protocol=source_protocol,
        pronunciation_hints=hints,
        upstream_ref=upstream_ref,
        style_metadata=style_meta,
    )
