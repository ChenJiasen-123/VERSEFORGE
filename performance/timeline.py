"""Acoustic-Clock Alignment Bus (`timeline.py`).

Resolves symbolic `PerformanceScore` cues onto the physical `AcousticClock` emitted
by the Voice module so Face and Upper-Limb tracks stay locked to real vocal timing.
"""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import AcousticClock, LineTimingAnchor, PerformanceScore


@dataclass(frozen=True)
class CueWindow:
    prep_start_s: float
    onset_s: float
    stroke_s: float
    hold_end_s: float
    end_s: float
    retract_end_s: float


def validate_clock(score: PerformanceScore, clock: AcousticClock) -> AcousticClock:
    if len(clock.anchors) != len(score.line_scores):
        raise ValueError("声学时钟锚点数量与总谱行数不一致")
    if clock.total_duration_s <= 0:
        raise ValueError("声学时钟总时长必须大于 0")
    prev_end = 0.0
    for idx, anchor in enumerate(clock.anchors):
        if anchor.line_index != idx:
            raise ValueError("声学时钟锚点索引不连续")
        if anchor.onset_s < prev_end - 1e-3 or anchor.end_s <= anchor.onset_s:
            raise ValueError(f"第 {idx} 行声学时间戳乱序或时长非正")
        prev_end = anchor.end_s
    if prev_end > clock.total_duration_s + 1e-2:
        raise ValueError("末句结束时间超出音频总时长")
    return clock


def estimate_clock_from_score(score: PerformanceScore) -> AcousticClock:
    """Build a synthetic `AcousticClock` directly from score target durations (dry-run mode)."""
    anchors: list[LineTimingAnchor] = []
    t = score.head_silence_s
    for row in score.line_scores:
        onset = round(t, 3)
        dur = row.voice.target_seconds
        end = round(onset + dur, 3)
        gap_s = round(row.voice.gap_after_ms / 1000.0, 3)
        peak_offset = round(dur * row.upper_limb.stroke_focus_ratio, 3)
        anchors.append(
            LineTimingAnchor(
                line_index=row.line_index,
                onset_s=onset,
                end_s=end,
                gap_after_s=gap_s,
                peak_offset_s=peak_offset,
            )
        )
        t = end + gap_s
    total = round(t + score.tail_silence_s, 3)
    n_frames = max(1, int(round(total * score.fps)))
    env = [0.0] * n_frames
    for anchor, row in zip(anchors, score.line_scores):
        f_start = max(0, int(anchor.onset_s * score.fps))
        f_end = min(n_frames, int(anchor.end_s * score.fps))
        span = max(1, f_end - f_start)
        # Normalize target dB (-26..-17) into smooth syllable-like speech envelope 0.25..0.85
        level = max(0.2, min(0.95, (row.voice.target_db + 30.0) / 14.0))
        for k in range(f_start, f_end):
            rel = (k - f_start) / span
            arch = 4.0 * rel * (1.0 - rel)  # parabolic phrase contour
            env[k] = round(level * (0.35 + 0.65 * arch), 4)
    return AcousticClock(total_duration_s=total, fps=score.fps, anchors=anchors, envelope=env)


def resolve_cue_window(
    clock: AcousticClock,
    line_index: int,
    *,
    prep_lead_ms: int,
    stroke_focus_ratio: float,
    hold_ratio: float,
) -> CueWindow:
    """Map symbolic gesture/face phases onto bounded, non-overlapping timestamps."""
    anchor = clock.anchors[line_index]
    earliest = 0.15 if line_index == 0 else round(clock.anchors[line_index - 1].end_s + 0.08, 3)
    prep_start = round(max(earliest, anchor.onset_s - prep_lead_ms / 1000.0), 3)

    line_dur = anchor.end_s - anchor.onset_s
    stroke_s = round(anchor.onset_s + line_dur * max(0.1, min(0.85, stroke_focus_ratio)), 3)
    remaining = max(0.08, anchor.end_s - stroke_s)
    hold_end_s = round(min(anchor.end_s, stroke_s + remaining * max(0.1, min(0.95, hold_ratio))), 3)

    if line_index + 1 < len(clock.anchors):
        next_onset = clock.anchors[line_index + 1].onset_s
        retract_limit = max(anchor.end_s + 0.05, next_onset - 0.12)
    else:
        retract_limit = clock.total_duration_s - 0.2

    retract_end_s = round(min(retract_limit, anchor.end_s + min(1.4, anchor.gap_after_s * 0.75)), 3)
    retract_end_s = max(hold_end_s + 0.05, retract_end_s)

    return CueWindow(
        prep_start_s=prep_start,
        onset_s=anchor.onset_s,
        stroke_s=stroke_s,
        hold_end_s=hold_end_s,
        end_s=anchor.end_s,
        retract_end_s=retract_end_s,
    )
