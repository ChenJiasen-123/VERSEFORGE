"""Stage Choreographer (编排层): maps a `PoemPacket` into a unified `PerformanceScore`.

Produces coordinated symbolic directives for Voice, Facial Expression, and Upper-Limb
before audio synthesis, consuming upstream VFEngine signals (`packet.upstream_ref`:
expansion anchors, expression plans, style attribution, and modern-poetry stylometry cues).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict
import json
from typing import Any

from .contracts import (
    FaceIntent,
    LineScore,
    PerformanceScore,
    PoemPacket,
    SCORE_SCHEMA_VERSION,
    SpokenLine,
    UpperLimbIntent,
    UpstreamReference,
    VoiceIntent,
)

ALLOWED_ROLES = ("opening", "develop", "turn", "climax", "closure")
ALLOWED_RHYTHMS = ("low_restrained", "solemn", "gentle_flow", "bright_rising")
ALLOWED_INTONATIONS = ("fall", "rise", "sustain", "curve")
ALLOWED_HANDEDNESS = ("none", "left", "right", "both")
ALLOWED_RETRACT = ("full_neutral", "half_suspend", "carry_over")


def validate_score(packet: PoemPacket, score: PerformanceScore) -> PerformanceScore:
    """Fail-closed validation ensuring text immutability and parameter bounds."""
    if score.body_sha256 != packet.body_sha256 or score.raw_lines != packet.raw_lines:
        raise ValueError("编排总谱篡改了原诗正文或哈希校验不一致")
    if score.rhythm_profile not in ALLOWED_RHYTHMS:
        raise ValueError(f"未知节奏型: {score.rhythm_profile}")
    if len(score.line_scores) != len(packet.spoken_lines):
        raise ValueError("编排总谱行数与可朗读诗行数不一致")
    if not (5.0 <= score.fps <= 120.0):
        raise ValueError("帧率 fps 超出合理范围 (5..120)")

    for sp_line, row in zip(packet.spoken_lines, score.line_scores):
        if row.line_index != sp_line.line_index or row.display_text != sp_line.text:
            raise ValueError(f"第 {sp_line.line_index} 行正文与原诗逐字核对失败")
        if row.role not in ALLOWED_ROLES:
            raise ValueError(f"非法戏剧段落角色: {row.role}")

        v = row.voice
        if not (-35 <= v.rate_percent <= 10):
            raise ValueError("声音语速 rate_percent 超出范围 (-35..10)")
        if not (0.6 <= v.target_seconds <= 15.0):
            raise ValueError("单句目标时长 target_seconds 超出范围 (0.6..15.0)")
        if not (150 <= v.gap_after_ms <= 6000):
            raise ValueError("句末停连 gap_after_ms 超出范围 (150..6000)")
        if not (-36.0 <= v.target_db <= -10.0):
            raise ValueError("目标电平 target_db 超出范围 (-36..-10 dB)")
        if v.intonation not in ALLOWED_INTONATIONS:
            raise ValueError(f"非法句调类型: {v.intonation}")

        f = row.face
        if not (0.0 <= f.intensity <= 1.0):
            raise ValueError("表情强度 intensity 超出范围 (0..1)")
        if not (-1.0 <= f.gaze_yaw <= 1.0 and -1.0 <= f.gaze_pitch <= 1.0):
            raise ValueError("视线方向 gaze 超出范围 (-1..1)")
        if not (0 <= f.anticipation_ms <= 1000):
            raise ValueError("表情前导提前量 anticipation_ms 超出范围 (0..1000)")

        u = row.upper_limb
        if u.handedness not in ALLOWED_HANDEDNESS:
            raise ValueError(f"非法上肢惯用手配置: {u.handedness}")
        if not (0.0 <= u.amplitude <= 1.0):
            raise ValueError("上肢动作幅度 amplitude 超出范围 (0..1)")
        if not (0 <= u.prep_lead_ms <= 1200):
            raise ValueError("上肢起势提前量 prep_lead_ms 超出范围 (0..1200)")
        if not (0.0 <= u.stroke_focus_ratio <= 1.0 and 0.0 <= u.hold_ratio <= 1.0):
            raise ValueError("上肢相位比例超出范围 (0..1)")
        if u.retract_mode not in ALLOWED_RETRACT:
            raise ValueError(f"非法归位模式: {u.retract_mode}")
        if not (-0.3 <= u.torso_lean <= 0.3):
            raise ValueError("躯干俯仰耦合超出范围 (-0.3..0.3)")

    return score


class BaseChoreographer(ABC):
    """Abstract interface for unified poem-to-stage choreography."""

    choreographer_id: str = "base"

    @abstractmethod
    def plan(self, packet: PoemPacket) -> PerformanceScore:
        raise NotImplementedError


class RuleChoreographer(BaseChoreographer):
    """Reference rule choreographer consuming `PoemPacket.upstream_ref` without API calls.

    Demonstrates how upstream VFEngine modern-poetry signals feed the three tracks:
    - `stance_and_relation` (e.g. 俯身 / 仰望 / 平视) biases baseline gaze pitch & global tone.
    - `line_cues[i]["unpunctuated_break"]` (跨行无标点) switches Voice to `sustain` (扬停)
      and Upper-Limb `retract_mode` to `carry_over` so gestures bridge across enjambed lines.
    - `first_last_return` echoes the opening gesture on the closure line for structural symmetry.
    """

    choreographer_id = "rule-dramaturgy-v1"

    def __init__(self, *, fps: float = 30.0, rhythm_profile: str | None = None):
        if rhythm_profile is not None and rhythm_profile not in ALLOWED_RHYTHMS:
            raise ValueError(f"未知节奏型: {rhythm_profile}")
        self.fps = float(fps)
        self.rhythm_profile = rhythm_profile

    def _infer_rhythm(self, packet: PoemPacket) -> str:
        if self.rhythm_profile:
            return self.rhythm_profile
        label = packet.upstream_ref.attribution_label
        if label == "beidao":
            return "solemn"
        if label == "shuting":
            return "gentle_flow"
        return "low_restrained"

    def _stance_pitch_bias(self, ref: UpstreamReference) -> float:
        stance = ref.stance_and_relation
        if any(k in stance for k in ("俯", "低语", "大地", "脚下")):
            return -0.08
        if any(k in stance for k in ("仰", "远", "天空", "星")):
            return 0.08
        return 0.0

    def _assign_role(self, index: int, total: int) -> str:
        if total == 1:
            return "closure"
        if index == 0:
            return "opening"
        if index == total - 1:
            return "closure"
        ratio = index / (total - 1)
        if 0.45 <= ratio < 0.68:
            return "turn"
        if 0.68 <= ratio < 0.92:
            return "climax"
        return "develop"

    def _build_line_score(
        self,
        sp: SpokenLine,
        total: int,
        packet: PoemPacket,
        pitch_bias: float,
    ) -> LineScore:
        role = self._assign_role(sp.line_index, total)
        ref = packet.upstream_ref
        cue = ref.line_cues[sp.line_index] if sp.line_index < len(ref.line_cues) else {}
        is_classical = packet.genre != "modern"
        enjambed = bool(cue.get("unpunctuated_break")) and not sp.is_stanza_end and not is_classical

        sec_per_char = 0.41 if is_classical else 0.32
        role_dur_scale = {"opening": 1.02, "develop": 1.00, "turn": 0.95, "climax": 1.05, "closure": 1.15}[role]
        extra_caesura = 0.25 if cue.get("mid_line_space") else 0.0
        target_s = round(max(1.2, min(8.0, sp.char_count * sec_per_char * role_dur_scale + extra_caesura)), 2)

        base_gap = 1350 if is_classical else 900
        if sp.line_index == total - 1:
            gap_ms = 2600 if is_classical else 2000
        elif sp.is_stanza_end:
            gap_ms = int(base_gap * 1.45)
        elif enjambed:
            gap_ms = int(base_gap * 0.65)  # 跨行扬停缩短停顿，保持语流不断
        else:
            gap_ms = base_gap

        target_db = {"opening": -21.5, "develop": -23.2, "turn": -19.2, "climax": -18.4, "closure": -24.5}[role]
        rate_percent = {"opening": -18, "develop": -15, "turn": -10, "climax": -12, "closure": -24}[role]
        if cue.get("is_question"):
            intonation = "rise"
        elif enjambed:
            intonation = "sustain"
        else:
            intonation = "fall"

        inhale = sp.line_index == 0 or role == "turn" or (sp.line_index > 0 and sp.stanza_index > 0 and role == "climax")
        tone_hint = ref.stance_and_relation or ("低沉克制、层次分明" if is_classical else "自然舒展、克制内敛")
        fixes = {src: alias for src, alias in packet.pronunciation_hints.items() if src in sp.text}

        voice = VoiceIntent(
            instruct=tone_hint,
            rate_percent=rate_percent,
            target_seconds=target_s,
            gap_after_ms=gap_ms,
            target_db=target_db,
            inhale_before=inhale,
            intonation=intonation,
            pronunciation_fixes=fixes,
        )

        face_map: dict[str, tuple[str, float, float, float, bool]] = {
            "opening": ("凝思", 0.42, 0.00, -0.04, False),
            "develop": ("难过" if is_classical else "凝思", 0.55, -0.06, -0.08, False),
            "turn": ("远望", 0.65, 0.08, 0.22, True),
            "climax": ("庄重", 0.72, 0.04, 0.14, True),
            "closure": ("自然", 0.38, 0.00, -0.18, False),
        }
        preset, intensity, yaw, pitch, no_blink = face_map[role]
        face = FaceIntent(
            preset=preset,
            intensity=intensity,
            gaze_yaw=yaw,
            gaze_pitch=round(max(-1.0, min(1.0, pitch + pitch_bias)), 3),
            anticipation_ms=320 if sp.line_index > 0 else 200,
            transition_s=1.5 if role == "closure" else 1.1,
            suppress_blink=no_blink,
        )

        if sp.is_stanza_end or role == "closure":
            retract = "full_neutral"
        elif enjambed:
            retract = "carry_over"
        else:
            retract = "half_suspend"

        closure_gesture = "chest_gather" if ref.first_last_return >= 0.5 else "palm_settle"
        limb_map: dict[str, tuple[str, str, float, float]] = {
            "opening": ("chest_gather", "right", 0.28, 0.02),
            "develop": ("subtle_side_sweep", "left" if sp.line_index % 2 else "right", 0.32, 0.00),
            "turn": ("horizon_reach", "right", 0.52, 0.06),
            "climax": ("open_offer", "both", 0.58, 0.08),
            "closure": (closure_gesture, "both", 0.25, -0.04),
        }
        gesture, hand, amp, lean = limb_map[role]
        upper_limb = UpperLimbIntent(
            gesture=gesture,
            handedness=hand,
            amplitude=amp,
            prep_lead_ms=420 if sp.line_index > 0 else 300,
            stroke_focus_ratio=0.42 if is_classical else 0.48,
            hold_ratio=0.38,
            retract_mode=retract,
            torso_lean=lean,
        )

        return LineScore(
            line_index=sp.line_index,
            stanza_index=sp.stanza_index,
            is_stanza_end=sp.is_stanza_end,
            role=role,
            display_text=sp.text,
            voice=voice,
            face=face,
            upper_limb=upper_limb,
            note=f"stanza={sp.stanza_index + 1} role={role}" + (" enjambed" if enjambed else ""),
        )

    def plan(self, packet: PoemPacket) -> PerformanceScore:
        total = len(packet.spoken_lines)
        pitch_bias = self._stance_pitch_bias(packet.upstream_ref)
        rhythm = self._infer_rhythm(packet)
        rows = [self._build_line_score(sp, total, packet, pitch_bias) for sp in packet.spoken_lines]

        global_tone = (
            packet.upstream_ref.stance_and_relation
            or packet.upstream_ref.experience
            or ("悲秋克制、层层推进" if packet.genre != "modern" else "沉静内敛、意象递进")
        )
        score = PerformanceScore(
            schema_version=SCORE_SCHEMA_VERSION,
            poem_id=packet.poem_id,
            title=packet.title,
            genre=packet.genre,
            body_sha256=packet.body_sha256,
            raw_lines=list(packet.raw_lines),
            global_tone=global_tone,
            rhythm_profile=rhythm,
            head_silence_s=2.2 if packet.genre != "modern" else 1.6,
            tail_silence_s=2.8 if packet.genre != "modern" else 2.0,
            fps=self.fps,
            line_scores=rows,
            upstream_ref=packet.upstream_ref,
            choreographer_id=self.choreographer_id,
        )
        return validate_score(packet, score)


LLM_CHOREO_SYSTEM = """你是诗歌舞台总导演，负责结合上游创作元数据（upstream_ref）将诗歌编排为【声音】【面部表情】【上肢动作】三轨总谱。
铁律：
1. 严禁增删或修改任何原诗文字；line_scores 必须与输入 spoken_lines 一一对应。
2. 充分参考 upstream_ref 中的发话姿态(stance_and_relation)、转折方向(arc_turn)、无标点跨行(unpunctuated_break)等信号。
3. role 仅限 opening|develop|turn|climax|closure；handedness 仅限 none|left|right|both；
   gesture 仅限 rest_neutral|chest_gather|subtle_side_sweep|horizon_reach|open_offer|palm_settle；
   retract_mode 仅限 full_neutral|half_suspend|carry_over；intonation 仅限 fall|rise|sustain|curve。
只返回符合 PerformanceScore 结构的 JSON 对象。"""


class LLMChoreographer(BaseChoreographer):
    """LLM-driven stage director with `UpstreamReference` context and deterministic fallback."""

    choreographer_id = "llm-director-v1"

    def __init__(self, client: Any, *, fallback_to_rule: bool = True, fps: float = 30.0):
        self.client = client
        self.fallback_to_rule = fallback_to_rule
        self.baseline = RuleChoreographer(fps=fps)

    def plan(self, packet: PoemPacket) -> PerformanceScore:
        seed_score = self.baseline.plan(packet)
        payload = {
            "poem": {
                "title": packet.title,
                "genre": packet.genre,
                "spoken_lines": [asdict(s) for s in packet.spoken_lines],
            },
            "upstream_ref": asdict(packet.upstream_ref),
            "template_score": seed_score.to_dict(),
        }
        try:
            resp = self.client.complete(
                LLM_CHOREO_SYSTEM,
                json.dumps(payload, ensure_ascii=False),
                timeout=60,
                max_tokens=4096,
                thinking="disabled",
            )
            parsed = json.loads(resp["content"])
            parsed["poem_id"] = packet.poem_id
            parsed["title"] = packet.title
            parsed["genre"] = packet.genre
            parsed["body_sha256"] = packet.body_sha256
            parsed["raw_lines"] = list(packet.raw_lines)
            parsed["upstream_ref"] = asdict(packet.upstream_ref)
            parsed["choreographer_id"] = self.choreographer_id
            candidate = PerformanceScore.from_dict(parsed)
            return validate_score(packet, candidate)
        except Exception:
            if not self.fallback_to_rule:
                raise
            return seed_score
