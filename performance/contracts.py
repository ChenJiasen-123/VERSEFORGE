"""Core data contracts for the VFEngine -> Choreography -> Voice / Face / Upper-Limb pipeline.

All stage modules communicate strictly through these serializable contracts so that
Voice, Facial Expression, and Upper-Limb teams can iterate on backends independently.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

SCORE_SCHEMA_VERSION = "vf-perf-score-1.0"
BUNDLE_SCHEMA_VERSION = "vf-stage-bundle-1.0"


@dataclass(frozen=True)
class SpokenLine:
    line_index: int
    raw_line_index: int
    stanza_index: int
    is_stanza_end: bool
    text: str
    char_count: int


@dataclass
class UpstreamReference:
    """Structured reference signals extracted from VFEngine upstream modern/classical data.

    Captures expansion anchors (`expand_v1`), studio expression plans (`native_studio`),
    RPE-GA style diagnostics (`style_engine`), and surface stylometry (`poetry_agent.style.stylometry`)
    so the Choreographer can reference poetic stance, enjambment, and arc without re-parsing.
    """
    # Expansion anchor (`expansion_output.adopted_anchor`)
    entry_anchor: str = ""
    world_scale: str = ""
    stance_and_relation: str = ""
    arc_turn: str = ""
    # Studio expression plan (`brief.expression_options[selected]`)
    experience: str = ""
    movement: str = ""
    present_detail: str = ""
    # Style engine & stylometry signals (`style_engine.final_diagnostics` / `stylometry.profile`)
    style_mode: str = ""
    attribution_label: str = ""
    attribution_confidence: float = 0.0
    unpunctuated_break_rate: float = 0.0
    mid_line_space_rate: float = 0.0
    anaphora_rate: float = 0.0
    first_last_return: float = 0.0
    # Per-spoken-line observable cues (e.g. unpunctuated break, mid-line space, question/imperative)
    line_cues: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PoemPacket:
    """Normalized, text-locked poem artifact ingested from VFEngine."""
    poem_id: str
    title: str
    raw_lines: list[str]
    spoken_lines: list[SpokenLine]
    genre: str
    body_sha256: str
    source_protocol: str
    pronunciation_hints: dict[str, str] = field(default_factory=dict)
    upstream_ref: UpstreamReference = field(default_factory=UpstreamReference)
    style_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VoiceIntent:
    instruct: str
    rate_percent: int
    target_seconds: float
    gap_after_ms: int
    target_db: float
    inhale_before: bool = False
    intonation: str = "fall"  # fall | rise | sustain | curve
    pronunciation_fixes: dict[str, str] = field(default_factory=dict)


@dataclass
class FaceIntent:
    preset: str = "自然"
    intensity: float = 0.5
    gaze_yaw: float = 0.0      # -1.0 .. 1.0
    gaze_pitch: float = 0.0    # -1.0 (down) .. 1.0 (up/far)
    anticipation_ms: int = 320
    transition_s: float = 1.2
    suppress_blink: bool = False


@dataclass
class UpperLimbIntent:
    gesture: str = "rest_neutral"
    handedness: str = "none"         # none | left | right | both
    amplitude: float = 0.35          # 0.0 .. 1.0 poetic restraint scale
    prep_lead_ms: int = 450          # preparation phase lead before vocal onset
    stroke_focus_ratio: float = 0.45 # 0.0 .. 1.0 where stroke apex lands in line
    hold_ratio: float = 0.35         # fraction of line duration held after stroke
    retract_mode: str = "full_neutral"  # full_neutral | half_suspend | carry_over
    torso_lean: float = 0.0          # -0.3 .. 0.3 subtle waist pitch coupling


@dataclass
class LineScore:
    line_index: int
    stanza_index: int
    is_stanza_end: bool
    role: str  # opening | develop | turn | climax | closure
    display_text: str
    voice: VoiceIntent
    face: FaceIntent
    upper_limb: UpperLimbIntent
    note: str = ""


@dataclass
class PerformanceScore:
    """Symbolic multi-modal stage score produced by the Choreographer before synthesis."""
    schema_version: str
    poem_id: str
    title: str
    genre: str
    body_sha256: str
    raw_lines: list[str]
    global_tone: str
    rhythm_profile: str  # low_restrained | solemn | gentle_flow | bright_rising
    head_silence_s: float
    tail_silence_s: float
    fps: float
    line_scores: list[LineScore]
    upstream_ref: UpstreamReference = field(default_factory=UpstreamReference)
    choreographer_id: str = "rule-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PerformanceScore":
        rows = [
            LineScore(
                line_index=row["line_index"],
                stanza_index=row["stanza_index"],
                is_stanza_end=row["is_stanza_end"],
                role=row["role"],
                display_text=row["display_text"],
                voice=VoiceIntent(**row["voice"]),
                face=FaceIntent(**row["face"]),
                upper_limb=UpperLimbIntent(**row["upper_limb"]),
                note=row.get("note", ""),
            )
            for row in data["line_scores"]
        ]
        raw_ref = data.get("upstream_ref") or {}
        ref = UpstreamReference(**raw_ref) if isinstance(raw_ref, dict) else UpstreamReference()
        return cls(
            schema_version=data.get("schema_version", SCORE_SCHEMA_VERSION),
            poem_id=data["poem_id"],
            title=data["title"],
            genre=data["genre"],
            body_sha256=data["body_sha256"],
            raw_lines=list(data["raw_lines"]),
            global_tone=data["global_tone"],
            rhythm_profile=data["rhythm_profile"],
            head_silence_s=float(data["head_silence_s"]),
            tail_silence_s=float(data["tail_silence_s"]),
            fps=float(data.get("fps", 30.0)),
            line_scores=rows,
            upstream_ref=ref,
            choreographer_id=data.get("choreographer_id", "unknown"),
        )


@dataclass
class LineTimingAnchor:
    line_index: int
    onset_s: float
    end_s: float
    gap_after_s: float
    peak_offset_s: float


@dataclass
class AcousticClock:
    """Measured acoustic timing emitted by the Voice module to anchor Face & Upper-Limb."""
    total_duration_s: float
    fps: float
    anchors: list[LineTimingAnchor]
    envelope: list[float]  # 0.0 .. 1.0 speech energy envelope sampled at `fps`

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VoiceArtifact:
    backend: str
    stage_wav_path: str | None
    robot_wav_path: str | None
    sample_rate: int
    pcm_sha256: str | None
    clock: AcousticClock
    extra_files: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FaceCue:
    t: float
    kind: str  # preset | frame
    duration: float
    name: str | None = None
    intensity: float = 1.0
    positions: list[float] | None = None
    gaze_yaw: float = 0.0
    gaze_pitch: float = 0.0
    suppress_blink: bool = False
    note: str = ""


@dataclass
class FaceTrack:
    backend: str
    fps: float
    duration_s: float
    channels: list[str]
    cues: list[FaceCue]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LimbKeyframe:
    t: float
    phase: str  # rest | prep | stroke | hold | retract
    duration: float
    gesture: str
    handedness: str
    positions: list[float]
    line_index: int | None = None
    note: str = ""


@dataclass
class UpperLimbTrack:
    backend: str
    fps: float
    duration_s: float
    channels: list[str]
    max_joint_vel_per_s: float
    keyframes: list[LimbKeyframe]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GateReport:
    passed: bool
    body_sha256: str
    issues: list[str]
    checked_tracks: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StageBundle:
    schema_version: str
    bundle_dir: str
    poem: PoemPacket
    score: PerformanceScore
    voice: VoiceArtifact
    face: FaceTrack
    upper_limb: UpperLimbTrack
    gate: GateReport

    def to_manifest(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "bundle_dir": self.bundle_dir,
            "poem_id": self.poem.poem_id,
            "title": self.poem.title,
            "genre": self.poem.genre,
            "body_sha256": self.poem.body_sha256,
            "source_protocol": self.poem.source_protocol,
            "duration_s": self.voice.clock.total_duration_s,
            "fps": self.score.fps,
            "gate": self.gate.to_dict(),
            "artifacts": {
                "score": "performance_score.json",
                "clock": "audio/acoustic_clock.json",
                "stage_wav": self.voice.stage_wav_path,
                "robot_wav": self.voice.robot_wav_path,
                "face_track": "tracks/face_track.json",
                "upper_limb_track": "tracks/upper_limb_track.json",
            },
        }
