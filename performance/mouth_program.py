"""Compile Mandarin finals into a 32-channel mouth program, stdlib only.

The base pose table, per-final tracks and source timing ratios originate
from the reference implementation in
``workspace/oralmotion``:

* ``oralmotion.py`` -- ``POSES``, ``_track`` and the ``_target_pose`` formula.
* ``inventory.py``  -- ``TRACKS`` / ``UNFILMED`` interpolation points.
* ``source_timing.py`` -- ``OBSERVED`` (annotated 0.2 s contact sheets) and
  ``DONOR`` fallbacks.

Nothing from that directory is imported and no third-party package is used, so
the module loads on the robot next to the other build-side performance code.
The uang track includes a wider, held jaw target following live feedback on
chuang/guang. The tables are nominal visemes, not hardware calibration: the profile that
owns servo travel is still the SDK's.

Pipeline: ``build_mouth_input`` (text -> per-character clips) ->
``compile_mouth_program`` (clips -> deterministic events) ->
``overlay_mouth_frames`` (events -> 32-channel frames). Mouth channels are
12..25; 20/22 are the smile axes owned by expression presets and are never
written here.

The reference tracks only describe finals, so a syllable spelled with a
bilabial initial (b/p/m) keeps its lips *closed* for a short hold at the
front of its clip before the vowel opens. Without it every character looked
equally open and 报/妈/白 lost the press that makes those initials read.
"""
from __future__ import annotations

import bisect
import json
import math
from pathlib import Path
from typing import NamedTuple

SCHEMA = "vf-mouth-program-1"
AUTHORING_SCHEMA = "vf-mouth-authoring-1"
MOUTH_CHANNELS = (12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25)
PRESERVED_CHANNELS = (20, 22)   # smile axes belong to expression presets
DEFAULT_CHANNELS = (12, 15, 17, 18, 21, 23, 24, 25)   # oralmotion calibrated_lips=False
CALIBRATED_CHANNELS = (12, 13, 14, 15, 16, 17, 18, 19, 21, 23, 24, 25)

__all__ = [
    "SCHEMA", "AUTHORING_SCHEMA", "MOUTH_CHANNELS", "PRESERVED_CHANNELS",
    "DEFAULT_CHANNELS", "CALIBRATED_CHANNELS", "FINALS", "BILABIALS",
    "BILABIAL_CLOSURE_MODE",
    "CLOSURE_SECONDS", "final_from_syllable", "initial_from_syllable",
    "pinyin_for_char", "build_mouth_input", "compile_mouth_program",
    "overlay_mouth_frames", "validate_mouth_program",
]

_EPS = 1e-9


class _Pose(NamedTuple):
    """Nominal viseme amounts; mirrors oralmotion.py's Viseme dataclass."""

    jaw: float
    lip_height: float
    spread: float
    round: float


# Base poses from oralmotion.py; uang_open follows live chuang/guang feedback.
POSES = {
    "closed": _Pose(0.0, 0.0, 0.0, 0.0),  # legacy package playback
    "a": _Pose(.76, .30, .21, .02),
    "uang_open": _Pose(1.0, .30, .21, .02),
    "o": _Pose(.43, .11, .00, .58),
    "o_solo": _Pose(.342, .11, .00, .86),
    "e": _Pose(.35, .16, .24, .00),
    "i": _Pose(.19, .06, .55, .00),
    "u": _Pose(.15, .01, .00, .76),
    "v": _Pose(.24, .03, .08, .62),
    "n_end": _Pose(.16, .04, .13, .02),
    "ng_end": _Pose(.28, .09, .15, .02),
    "ng_open": _Pose(.42, .17, .17, .03),
    "i_ng": _Pose(.18, .05, .43, .02),
    "ong_round": _Pose(.31, .08, .02, .65),
    "ong_end": _Pose(.21, .05, .03, .48),
    "v_end": _Pose(.20, .04, .06, .51),
    "ao_end": _Pose(.34, .09, .05, .55),
    "schwa": _Pose(.30, .10, .15, .06),
    "er_open": _Pose(.39, .13, .11, .10),
    "e_near": _Pose(.41, .16, .35, .00),
}

SINGLE_POSES = ("a", "e", "i", "o", "u", "v")

# Copied from inventory.py. Timings are retimed for synthesis, not verbatim stamps.
TRACKS = {
    "ai": ((0., "a"), (.52, "a"), (1., "i")),
    "an": ((0., "a"), (.63, "a"), (1., "n_end")),
    "ang": ((0., "a"), (.76, "a"), (1., "ng_open")),
    "ao": ((0., "a"), (.48, "a"), (1., "ao_end")),
    "ei": ((0., "e_near"), (.53, "e_near"), (1., "i")),
    "en": ((0., "schwa"), (.62, "schwa"), (1., "n_end")),
    "eng": ((0., "schwa"), (.62, "schwa"), (1., "ng_end")),
    "er": ((0., "er_open"), (1., "schwa")),
    "ie": ((0., "i"), (.42, "i"), (1., "e_near")),
    "in": ((0., "i"), (.62, "i"), (1., "n_end")),
    "ing": ((0., "i"), (.28, "i"), (.49, "i_ng"), (1., "i_ng")),
    "iu": ((0., "i"), (.29, "i"), (.56, "o"), (1., "u")),  # written iu, expanded iou
    "ong": ((0., "ong_round"), (.44, "ong_round"), (1., "ong_end")),
    "ou": ((0., "o"), (.42, "o"), (1., "u")),
    "ue": ((0., "v"), (.45, "v"), (1., "e_near")),  # source label ue = üe
    "ui": ((0., "u"), (.29, "u"), (.59, "e_near"), (1., "i")),  # written ui, expanded uei
    "un": ((0., "u"), (.30, "u"), (.66, "e_near"), (1., "n_end")),  # written un, uen
    "vn": ((0., "v"), (.56, "v"), (.79, "v_end"), (.91, "i_ng"), (1., "n_end")),
}

# Copied from inventory.py UNFILMED: inferred shapes, explicitly not observed.
UNFILMED = {
    "ia": ((0., "i"), (1., "a")), "iao": ((0., "i"), (.44, "a"), (1., "ao_end")),
    "ian": ((0., "i"), (.46, "e_near"), (1., "n_end")),
    "iang": ((0., "i"), (.48, "a"), (1., "ng_open")),
    "iong": ((0., "v"), (.50, "ong_round"), (1., "ong_end")),
    "ua": ((0., "u"), (1., "a")), "uo": ((0., "u"), (1., "o")),
    "uai": ((0., "u"), (.47, "a"), (1., "i")),
    "uan": ((0., "u"), (.46, "a"), (1., "n_end")),
    # Reach the open nucleus early and keep it visible at natural speech speed.
    "uang": ((0., "u"), (.20, "uang_open"), (.82, "uang_open"), (1., "ng_open")),
    "ueng": ((0., "u"), (.50, "schwa"), (1., "ng_end")),
    "van": ((0., "v"), (.48, "e_near"), (1., "n_end")),
    "eh": ((0., "e_near"), (1., "e_near")),  # ê, distinct from the e demo
}

# The 37 supported finals: 6 single-vowel poses + 18 filmed tracks + 13 inferred.
FINALS = tuple(sorted(SINGLE_POSES + tuple(TRACKS) + tuple(UNFILMED)))

# Copied from source_timing.py OBSERVED: onset, settled, release, closed seconds.
_SOURCE_TIMING = {
    "a": (.6, 1.2, 3.4, 4.2), "ai": (.8, 1.6, 3.4, 4.4), "an": (.6, 1.2, 2.6, 4.0),
    "ang": (.6, 1.2, 3.0, 4.2), "ao": (.2, .8, 2.6, 3.4), "e": (.6, 1.2, 3.4, 4.2),
    "ei": (.2, .8, 2.4, 2.8), "en": (.6, 1.0, 2.0, 3.6), "eng": (.2, .8, 1.6, 3.0),
    "er": (.6, 1.0, 2.8, 3.8), "i": (.6, 1.6, 3.4, 4.2), "ie": (.6, 1.2, 3.2, 4.0),
    "in": (.2, .8, 1.8, 3.4), "ing": (.2, .8, 2.8, 3.8), "iu": (.2, .8, 2.6, 3.4),
    "o": (.2, .8, 2.8, 3.8), "ong": (.6, 1.2, 3.6, 4.4), "ou": (.6, 1.2, 2.6, 3.6),
    "u": (.6, 1.6, 3.4, 4.0), "ue": (.6, 1.2, 3.2, 3.8), "ui": (1.0, 1.6, 3.2, 4.0),
    "un": (.2, .8, 2.4, 3.2), "v": (.4, 1.2, 3.2, 4.0), "vn": (.6, 1.2, 3.0, 4.0),
}
# Copied from source_timing.py DONOR.
_TIMING_DONOR = {
    "ia": "ie", "iao": "ao", "ian": "an", "iang": "ang", "iong": "ong",
    "ua": "ue", "uo": "ou", "uai": "ui", "uan": "un", "uang": "ang",
    "ueng": "eng", "van": "vn", "eh": "e",
}


def _phases(final):
    """(attack, hold, release) fractions of a clip, from the source ratios."""
    source = _SOURCE_TIMING.get(final)
    if source is None:
        source = _SOURCE_TIMING.get(_TIMING_DONOR.get(final), _SOURCE_TIMING["a"])
    onset, settled, release, closed = source
    total = closed - onset
    return (settled - onset) / total, (release - settled) / total, (closed - release) / total


_PHASES = {final: _phases(final) for final in FINALS}

# Common readings chosen for poems; the first table consulted (see _reading).
POLYPHONES = {
    "行": "xing2", "长": "chang2", "重": "zhong4", "曲": "qu1", "了": "le5",
    "还": "hai2", "朝": "chao2", "落": "luo4", "空": "kong1", "间": "jian1",
    "看": "kan4", "思": "si1", "处": "chu4", "觉": "jue2", "得": "de5",
    "地": "di4", "着": "zhe5", "为": "wei2", "与": "yu3", "相": "xiang1",
    "将": "jiang1", "数": "shu4", "少": "shao3", "应": "ying1", "华": "hua2",
    "发": "fa1", "尽": "jin4", "更": "geng4", "难": "nan2", "结": "jie2",
    "曾": "ceng2", "从": "cong2", "分": "fen1", "和": "he2", "中": "zhong1",
    "一": "yi1", "不": "bu4", "的": "de5", "女": "nv3", "绿": "lv4",
}

_CEDICT_PATH = (Path(__file__).resolve().parents[1]
                / "third_party" / "cc-cedict" / "single-character-entries.json")
_READING_TABLE = None

# Syntactic initials, longest first so zh/ch/sh win over z/c/s.
INITIALS = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l",
            "g", "k", "h", "j", "q", "x", "r", "z", "c", "s")
# zhi/chi/shi/ri/zi/ci/si use an apical vowel that the 37 finals do not contain.
APICAL_INITIALS = frozenset(("zh", "ch", "sh", "r", "z", "c", "s"))
# Bilabials close the lips before the vowel. The reference tracks only describe
# finals, so the closure is authored here as a short hold, not a new final.
BILABIALS = frozenset(("b", "p", "m"))
CLOSURE_SECONDS = {"b": .06, "p": .06, "m": .08}
# A very short character span must not be swallowed by its own consonant.
MAX_CLOSURE_FRACTION = .40
BILABIAL_CLOSURE_MODE = "local-bpm-20261205-v1"
# y/w spellings are not initials; restore the underlying final instead.
ZERO_INITIAL = {
    "yi": "i", "ya": "ia", "ye": "ie", "yao": "iao", "you": "iu",
    "yan": "ian", "yin": "in", "yang": "iang", "ying": "ing", "yong": "iong",
    "yu": "v", "yue": "ue", "yuan": "van", "yun": "vn",
    "wu": "u", "wa": "ua", "wo": "uo", "wai": "uai", "wei": "ui",
    "wan": "uan", "wen": "un", "wang": "uang", "weng": "ueng",
}
# Written contractions and the ü spelling that follows l/n.
ABBREVIATIONS = {"iou": "iu", "uei": "ui", "uen": "un", "ve": "ue"}
TONE_MARKS = {
    "ā": "a", "á": "a", "ǎ": "a", "à": "a",
    "ē": "e", "é": "e", "ě": "e", "è": "e",
    "ī": "i", "í": "i", "ǐ": "i", "ì": "i",
    "ō": "o", "ó": "o", "ǒ": "o", "ò": "o",
    "ū": "u", "ú": "u", "ǔ": "u", "ù": "u",
    "ǖ": "ü", "ǘ": "ü", "ǚ": "ü", "ǜ": "ü",
    "ń": "n", "ň": "n", "ǹ": "n", "ḿ": "m",
}


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _unit(value, label):
    number = _finite(value, label)
    if not 0 <= number <= 1:
        raise ValueError(f"{label} must be within [0, 1]")
    return number


def _seconds(value, label, duration):
    number = _finite(value, label)
    if not 0 <= number <= duration:
        raise ValueError(f"{label} must be within [0, {duration}]")
    return number


def _plain_pinyin(reading):
    """Lowercase, toneless, ü -> v, u: -> v, punctuation removed."""
    text = reading.strip().lower()
    text = "".join(TONE_MARKS.get(char, char) for char in text)
    text = text.replace("u:", "v").replace("ü", "v")  # before ':' is dropped
    return "".join(char for char in text if char.isalpha())


def _normalized_syllable(syllable):
    if not isinstance(syllable, str):
        raise ValueError("syllable must be a string")
    normalized = _plain_pinyin(syllable)
    if not normalized:
        raise ValueError("syllable is empty")
    return normalized


def _parse_core(syllable):
    """Return (initial, final, used_fallback) for a normalized syllable."""
    if syllable in ZERO_INITIAL:
        return "", ZERO_INITIAL[syllable], False
    initial = ""
    rest = syllable
    for candidate in INITIALS:
        if syllable.startswith(candidate) and len(syllable) > len(candidate):
            initial, rest = candidate, syllable[len(candidate):]
            break
    if not initial and syllable[0] in "yw":
        # Nonstandard y/w spelling: drop the glide and treat the rest as inferred.
        rest = syllable[1:]
        if rest in FINALS:
            return "", rest, True
        return "", "e", True
    if initial in ("j", "q", "x") and rest.startswith("u"):
        rest = "v" + rest[1:]  # ju -> jv, juan -> jvan, jun -> jvn
    rest = ABBREVIATIONS.get(rest, rest)
    if initial in APICAL_INITIALS and rest == "i":
        return initial, "e", True  # apical vowel: pronounceable approximation, marked
    if rest in FINALS:
        return initial, rest, False
    return initial, "e", True


def _split_syllable(syllable):
    """(initial, final, used_fallback): erhua and ê first, then the core parser."""
    text = _normalized_syllable(syllable)
    if "ê" in syllable.lower():
        return "", "eh", False
    if text.endswith("r") and len(text) > 2 and text != "er":
        initial, trimmed, trimmed_fallback = _parse_core(text[:-1])
        if trimmed in FINALS and not trimmed_fallback:
            return initial, trimmed, False  # erhua: huar -> hua -> ua
    return _parse_core(text)


def _split_final(syllable):
    """(final, used_fallback) for a numbered pinyin syllable."""
    return _split_syllable(syllable)[1:]


def initial_from_syllable(syllable: str) -> str:
    """Return the onset consonant of a numbered pinyin syllable, '' if none."""
    return _split_syllable(syllable)[0]


def final_from_syllable(syllable: str) -> str:
    """Return one of the 37 supported final keys for a numbered pinyin syllable."""
    return _split_final(syllable)[0]


def _readings():
    """Load {character: [numbered readings]} from the bundled CC-CEDICT extract."""
    global _READING_TABLE
    if _READING_TABLE is None:
        table = {}
        try:
            data = json.loads(_CEDICT_PATH.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            data = []
        if isinstance(data, list):
            for row in data:
                if not isinstance(row, dict):
                    continue
                char = row.get("simplified")
                reading = row.get("pinyin_numbered")
                if not isinstance(char, str) or len(char) != 1 or not isinstance(reading, str):
                    continue
                reading = reading.strip()
                if not reading or not reading[0].islower():
                    continue  # capitalised duplicate rows carry no new reading
                table.setdefault(char, []).append(reading)
        _READING_TABLE = table
    return _READING_TABLE


def _reading(char, polyphones=None):
    """(numbered reading or None, source) for one character."""
    if not isinstance(char, str) or len(char) != 1:
        raise ValueError("pinyin_for_char expects exactly one character")
    if isinstance(polyphones, dict):
        value = polyphones.get(char)
        if isinstance(value, str) and value.strip():
            return value.strip().lower(), "polyphone"
    value = POLYPHONES.get(char)
    if value:
        return value, "polyphone"
    entries = _readings().get(char) or ()
    if entries:
        return entries[0], "cedict"
    return None, "fallback"


def pinyin_for_char(char: str, *, polyphones: dict | None = None) -> str | None:
    """Lowercase, toneless pinyin (ü -> v) or None when the dictionary has no reading."""
    reading, _ = _reading(char, polyphones)
    return _plain_pinyin(reading) if reading else None


def _track(final):
    if final == "o":
        return ((0., "o_solo"), (1., "o_solo"))
    if final in TRACKS:
        return TRACKS[final]
    if final in UNFILMED:
        return UNFILMED[final]
    return ((0., final), (1., final))


def _target_pose(name, base, gain, calibrated_lips):
    """Copy of oralmotion.py:_target_pose; only mouth channels move."""
    if name == "lip_close":
        # Bilabial press: no jaw, no spread, upper lip slightly down onto the
        # lower lip with a little protrusion. Every axis is one the viseme
        # table already writes, so no new channel is invented for closure.
        goals = {12: .14, 15: .14, 17: .46, 18: .10, 24: .0, 25: .0}
        if calibrated_lips:
            goals.update({13: .44, 16: .17, 19: .17})
    else:
        pose = POSES[name]
        goals = {
            24: pose.jaw, 25: pose.jaw,
            12: .20 + pose.lip_height, 15: .20 + pose.lip_height,
            17: .50 + pose.lip_height * .45,
            18: pose.round * .58, 21: .20 + pose.spread, 23: .20 + pose.spread,
        }
        if calibrated_lips:
            goals.update({13: .50 + pose.lip_height * .55, 14: pose.round,
                          16: .20 + pose.lip_height * .55, 19: .20 + pose.lip_height * .55})
        if name == "o_solo":
            # Hardware candidate: small jaw, lowered upper sides, raised/protruded
            # lower centre. Never depends on unverified corner translation.
            goals = {12: .07, 15: .07, 17: .24, 18: .83, 24: pose.jaw, 25: pose.jaw}
    out = list(base)
    for index, goal in goals.items():
        out[index] += (goal - base[index]) * gain
    return out


def _stages(final, base, gain, calibrated_lips, closure=0.0):
    """[(start_fraction, end_fraction, left_vector, right_vector)] for one clip.

    ``closure`` is the share of the clip spent on a bilabial closure hold. It is
    carved out of the front of the clip and the final's own attack/hold/release
    ratios are rescaled over what is left, so the vowel keeps its shape instead
    of being shifted later or clipped.
    """
    poses = [(x, _target_pose(name, base, gain, calibrated_lips))
             for x, name in _track(final)]
    attack, hold, _release = _PHASES[final]
    clamp = min(max(closure, 0.0), MAX_CLOSURE_FRACTION)
    stages = []
    opening = list(base)
    if clamp > 0:
        opening = _target_pose("lip_close", base, gain, calibrated_lips)
        press = clamp * .65  # lips travel together, then hold the press
        stages.append((0.0, press, base, opening))
        stages.append((press, clamp, opening, opening))
    attack_end = clamp + (1.0 - clamp) * attack
    stages.append((clamp, attack_end, opening, poses[0][1]))
    hold_end = clamp + (1.0 - clamp) * (attack + hold)
    span = poses[-1][0] - poses[0][0]
    clock = attack_end
    if span > 0:
        for (x0, left), (x1, right) in zip(poses, poses[1:]):
            width = (x1 - x0) / span * hold * (1.0 - clamp)
            stages.append((clock, clock + width, left, right))
            clock += width
    # A single-pose final keeps its pose for the whole hold fraction;
    # attack/hold/release always split the clip by the source ratios.
    stages.append((hold_end, 1.0, poses[-1][1], base))
    return stages


def _closure_fraction(initial, span):
    """Share of a clip's span spent with closed lips for a bilabial initial."""
    if not isinstance(initial, str) or initial not in BILABIALS or span <= 0:
        return 0.0
    return min(CLOSURE_SECONDS[initial] / span, MAX_CLOSURE_FRACTION)


def _closure_seconds(initial, span):
    """Absolute bilabial closure in seconds, after the short-clip clamp."""
    return round(_closure_fraction(initial, span) * span, 6)


def _bilabial_initial(pinyin):
    """Only b/p/m syllable onsets; an unknown reading is never guessed."""
    if not isinstance(pinyin, str) or not pinyin.strip():
        return None
    syllable = _normalized_syllable(pinyin)
    return syllable[0] if len(syllable) > 1 and syllable[0] in "bpm" else None


def _legacy_closure_seconds(span):
    # Fit inside the existing character window. Long vowels cannot prolong the
    # consonant indefinitely; short syllables retain at least 75% for the final.
    return round(min(.080, span * .25), 6)


def _event_stages(event, base, gain, calibrated_lips):
    stages = _stages(event["final"], base, gain, calibrated_lips)
    closure = event.get("closure_s", 0.0)
    if not closure:
        return stages
    fraction = closure / event["duration_s"]
    closed = _target_pose("closed", base, gain, calibrated_lips)
    return [(0.0, fraction, closed, closed)] + [
        (fraction + (1 - fraction) * start,
         fraction + (1 - fraction) * end,
         closed if i == 0 else left, right)
        for i, (start, end, left, right) in enumerate(stages)
    ]


def _sample(stages, base, x):
    x = min(max(x, 0.0), 1.0)
    for start, end, left, right in stages:
        if end <= start:
            continue
        if x <= end + 1e-12:
            u = min(max((x - start) / (end - start), 0.0), 1.0)
            s = u * u * (3 - 2 * u)  # smoothstep
            return [a + (b - a) * s for a, b in zip(left, right)]
    return list(base)


def _peaks(final):
    """Nominal (jaw, round, spread) peaks of a final's poses, base independent."""
    poses = [POSES[name] for _, name in _track(final)]
    return (min(max(max(p.jaw for p in poses), 0.0), 1.0),
            min(max(max(p.round for p in poses), 0.0), 1.0),
            min(max(max(p.spread for p in poses), 0.0), 1.0))


def _line_end(index, anchors, line_ends, duration):
    if line_ends is not None and index < len(line_ends) and line_ends[index] is not None:
        return _seconds(line_ends[index], f"line_ends[{index}]", duration)
    following = f"line.{index + 2}.start"
    if following in anchors:
        return _seconds(anchors[following], following, duration)
    if "poem.end" in anchors:
        return _seconds(anchors["poem.end"], "poem.end", duration)
    return duration


def build_mouth_input(lines, anchors, text, duration, *, line_ends=None,
                      polyphones=None, calibrated_lips=False, intensity=1.0) -> dict:
    """Turn poem lines into one clip per spoken character.

    Character filtering matches performance/program.py::character_timeline:
    blank lines are skipped, only ``ch.isalnum()`` characters are kept and
    ``line_index`` counts the remaining lines.
    """
    duration = _finite(duration, "duration")
    if duration <= 0:
        raise ValueError("duration must be positive")
    if not isinstance(lines, (list, tuple)) or any(not isinstance(line, str) for line in lines):
        raise ValueError("lines must be a list of strings")
    if not isinstance(anchors, dict):
        raise ValueError("anchors must be an object")
    if not isinstance(calibrated_lips, bool):
        raise ValueError("calibrated_lips must be boolean")
    intensity = _unit(intensity, "intensity")
    if polyphones is not None and not isinstance(polyphones, dict):
        raise ValueError("polyphones must be an object")
    if line_ends is not None and not isinstance(line_ends, (list, tuple)):
        raise ValueError("line_ends must be a list")

    spoken = [line for line in lines if line.strip()]
    windows = []
    for index in range(len(spoken)):
        key = f"line.{index + 1}.start"
        if key not in anchors:
            raise ValueError(f"Missing anchor {key}")
        start = _seconds(anchors[key], key, duration)
        end = _line_end(index, anchors, line_ends, duration)
        if end <= start:
            raise ValueError(f"line {index + 1} has no time span")
        windows.append((start, end))

    expected = [(line_index, char_index, char)
                for line_index, line in enumerate(spoken)
                for char_index, char in enumerate(c for c in line if c.isalnum())]
    counts = [sum(1 for c in line if c.isalnum()) for line in spoken]

    rows = None
    if text is not None:
        if not isinstance(text, dict):
            raise ValueError("text must be an object")
        rows = text.get("chars")
        if not isinstance(rows, list) or not rows:
            raise ValueError("text requires a nonempty chars list")
        if len(rows) != len(expected):
            raise ValueError("Character timeline does not match the spoken poem")

    clips = []
    previous_end = 0.0
    for position, (line_index, char_index, char) in enumerate(expected):
        if rows is not None:
            row = rows[position]
            if not isinstance(row, dict) or row.get("char") != char:
                raise ValueError("Character timeline does not match the spoken poem")
            if row.get("line_index", line_index) != line_index or \
                    row.get("char_index", char_index) != char_index:
                raise ValueError("Character timeline does not match the spoken poem")
            start = _finite(row.get("start_s"), f"char {position} start")
            end = _finite(row.get("end_s"), f"char {position} end")
            if not 0 <= start <= duration:
                raise ValueError(f"char {position} starts outside [0, {duration}]")
            end = min(end, duration)
        else:
            line_start, line_end = windows[line_index]
            step = (line_end - line_start) / counts[line_index]
            start = line_start + char_index * step
            end = line_start + (char_index + 1) * step
        start = max(start, previous_end)
        end = min(end, duration)
        if end <= start:
            continue  # degenerate span: no lip target, never a fake clip
        start, end = round(start, 6), round(end, 6)
        if end <= start:
            continue
        reading, source = _reading(char, polyphones)
        if reading is None:
            initial, final, fallback = "", "e", True
        else:
            initial, final, fallback = _split_syllable(reading)
        clips.append({
            "id": f"L{line_index + 1}C{char_index + 1}",
            "char": char,
            "line_index": line_index,
            "char_index": char_index,
            "start_s": start,
            "end_s": end,
            "pinyin": reading,
            "initial": initial or None,
            "final": final,
            "pinyin_confidence": "fallback" if (reading is None or fallback) else source,
        })
        previous_end = end
    return {"schema": AUTHORING_SCHEMA, "calibrated_lips": calibrated_lips,
            "intensity": intensity, "bilabial_closure": True,
            "bilabial_closure_mode": BILABIAL_CLOSURE_MODE, "clips": clips}


def compile_mouth_program(mouth_input: dict, duration: float, fps: float = 30.0) -> dict:
    """Compile authoring clips into an ordered, reproducible event list."""
    duration = _finite(duration, "duration")
    if duration <= 0:
        raise ValueError("duration must be positive")
    fps = _finite(fps, "fps")
    if not 1 <= fps <= 60:
        raise ValueError("fps must be within [1, 60]")
    if not isinstance(mouth_input, dict):
        raise ValueError("mouth input must be an object")
    if mouth_input.get("schema") != AUTHORING_SCHEMA:
        raise ValueError(f"mouth input schema must be {AUTHORING_SCHEMA!r}")
    calibrated = mouth_input.get("calibrated_lips", False)
    if not isinstance(calibrated, bool):
        raise ValueError("calibrated_lips must be boolean")
    intensity = _unit(mouth_input.get("intensity", 1.0), "intensity")
    closure_enabled = mouth_input.get("bilabial_closure", False)
    if not isinstance(closure_enabled, bool):
        raise ValueError("bilabial_closure must be boolean")
    mode = mouth_input.get("bilabial_closure_mode")
    if mode not in (None, BILABIAL_CLOSURE_MODE):
        raise ValueError("unsupported bilabial_closure_mode")
    local_mode = mode == BILABIAL_CLOSURE_MODE
    if local_mode and not closure_enabled:
        raise ValueError("local bilabial mode requires bilabial_closure")
    clips = mouth_input.get("clips")
    if not isinstance(clips, list):
        raise ValueError("mouth input clips must be a list")
    channels = list(CALIBRATED_CHANNELS if calibrated else DEFAULT_CHANNELS)

    events = []
    previous_end = None
    for position, clip in enumerate(clips):
        if not isinstance(clip, dict):
            raise ValueError(f"clip {position} must be an object")
        start = _finite(clip.get("start_s"), f"clip {position} start")
        end = _finite(clip.get("end_s"), f"clip {position} end")
        if not 0 <= start <= duration or not 0 <= end <= duration:
            raise ValueError(f"clip {position} must stay within [0, {duration}]")
        if end <= start:
            raise ValueError(f"clip {position} must have a positive span")
        if previous_end is not None and start < previous_end - _EPS:
            raise ValueError("mouth clips must not overlap")
        previous_end = end
        final = clip.get("final")
        if final not in FINALS:
            raise ValueError(f"clip {position} has an unsupported final")
        char = clip.get("char")
        if not isinstance(char, str) or not char:
            raise ValueError(f"clip {position} requires a character")
        line_index = clip.get("line_index")
        char_index = clip.get("char_index")
        for label, value in (("line_index", line_index), ("char_index", char_index)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"clip {position} {label} must be a non-negative integer")
        pinyin = clip.get("pinyin")
        if pinyin is not None and not isinstance(pinyin, str):
            raise ValueError(f"clip {position} pinyin must be a string or null")
        onset = clip.get("initial") or None
        if local_mode and onset is not None and onset not in INITIALS:
            raise ValueError(f"clip {position} initial is not a Mandarin initial")
        reason = clip.get("pinyin_confidence")
        if reason not in ("cedict", "polyphone", "fallback"):
            raise ValueError(f"clip {position} pinyin_confidence is invalid")
        opened, rounded, spread = _peaks(final)
        events.append({
            "t": round(start, 6),
            "duration_s": round(end - start, 6),
            "char": char,
            "line_index": line_index,
            "char_index": char_index,
            "pinyin": pinyin,
            "final": final,
            "open": round(opened, 6),
            "round": round(rounded, 6),
            "spread": round(spread, 6),
        })
        if local_mode:
            # Use the serialized span: fractional microseconds cannot drift
            # between compilation and later package validation.
            events[-1].update(initial=onset,
                closure_s=_closure_seconds(onset, events[-1]["duration_s"]))
        else:
            # Reproduce historical packages byte-for-byte on recompilation.
            initial = _bilabial_initial(pinyin) if closure_enabled else None
            closure = _legacy_closure_seconds(end - start) if initial else 0.0
            if closure:
                events[-1].update(initial=initial, closure_s=closure)
    result = {"schema_version": SCHEMA, "source": "oralmotion", "fps": fps,
            "duration_s": duration, "channels": channels, "intensity": intensity,
            "events": events}
    # Absent on historical authoring files: their recompilation stays identical.
    if closure_enabled:
        result["bilabial_closure"] = True
    if local_mode:
        result["bilabial_closure_mode"] = BILABIAL_CLOSURE_MODE
    return result


def validate_mouth_program(data: dict, duration: float, fps: float = 30.0) -> None:
    """Raise ValueError unless the program is ordered, in bounds and mouth-only."""
    if not isinstance(data, dict):
        raise ValueError("mouth program must be an object")
    if data.get("schema_version") != SCHEMA:
        raise ValueError(f"mouth program schema_version must be {SCHEMA!r}")
    if data.get("source") != "oralmotion":
        raise ValueError("mouth program source must be 'oralmotion'")
    closure_enabled = data.get("bilabial_closure", False)
    if not isinstance(closure_enabled, bool):
        raise ValueError("bilabial_closure must be boolean")
    mode = data.get("bilabial_closure_mode")
    if mode not in (None, BILABIAL_CLOSURE_MODE):
        raise ValueError("unsupported bilabial_closure_mode")
    local_mode = mode == BILABIAL_CLOSURE_MODE
    if local_mode and not closure_enabled:
        raise ValueError("local bilabial mode requires bilabial_closure")
    duration = _finite(duration, "duration")
    fps = _finite(fps, "fps")
    if fps <= 0:
        raise ValueError("fps must be positive")
    if abs(_finite(data.get("duration_s"), "mouth program duration") - duration) > .01:
        raise ValueError("mouth program duration differs from the performance")
    if abs(_finite(data.get("fps"), "mouth program fps") - fps) > 1e-9:
        raise ValueError("mouth program fps differs from the performance")
    channels = data.get("channels")
    if not isinstance(channels, list) or not channels:
        raise ValueError("mouth program channels must be a nonempty list")
    seen = set()
    for index in channels:
        if isinstance(index, bool) or not isinstance(index, int) or index not in MOUTH_CHANNELS:
            raise ValueError("mouth channels must be indices 12..25")
        if index in PRESERVED_CHANNELS:
            raise ValueError("mouth program must not write expression channels 20/22")
        if index in seen:
            raise ValueError("mouth channels must be unique")
        seen.add(index)
    events = data.get("events")
    if not isinstance(events, list):
        raise ValueError("mouth program events must be a list")
    previous_end = None
    for position, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"mouth event {position} must be an object")
        start = _finite(event.get("t"), f"mouth event {position} t")
        if not 0 <= start <= duration:
            raise ValueError(f"mouth event {position} starts outside the performance")
        span = _finite(event.get("duration_s"), f"mouth event {position} duration")
        if span <= 0:
            raise ValueError(f"mouth event {position} duration must be positive")
        if start + span > duration + .001:
            raise ValueError(f"mouth event {position} exceeds the performance")
        if previous_end is not None and start < previous_end - _EPS:
            raise ValueError("mouth events must be ordered and must not overlap")
        previous_end = start + span
        if not isinstance(event.get("char"), str) or not event["char"]:
            raise ValueError(f"mouth event {position} requires a character")
        if event.get("final") not in FINALS:
            raise ValueError(f"mouth event {position} has an unsupported final")
        pinyin = event.get("pinyin")
        if pinyin is not None and not isinstance(pinyin, str):
            raise ValueError(f"mouth event {position} pinyin must be a string or null")
        if local_mode:
            initial = event.get("initial") or None
            if initial is not None and initial not in INITIALS:
                raise ValueError(f"mouth event {position} initial is not a Mandarin initial")
            closure = _finite(event.get("closure_s") or 0.0, f"mouth event {position} closure_s")
            if not 0 <= closure <= span + .001:
                raise ValueError(f"mouth event {position} closure_s exceeds its clip")
        else:
            initial = _bilabial_initial(pinyin) if closure_enabled else None
            expected_closure = _legacy_closure_seconds(span) if initial else 0.0
            if expected_closure:
                if event.get("initial") != initial or abs(
                        _finite(event.get("closure_s"), "closure_s") - expected_closure) > 1e-6:
                    raise ValueError("bilabial closure differs from syllable timing")
            elif "initial" in event or "closure_s" in event:
                raise ValueError("closure is only supported for enabled b/p/m syllables")
        for label in ("line_index", "char_index"):
            value = event.get(label)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"mouth event {position} {label} must be a non-negative integer")
        for label in ("open", "round", "spread"):
            _unit(event.get(label), f"mouth event {position} {label}")


def _frame_positions(value):
    if not isinstance(value, list) or len(value) != 32:
        raise ValueError("frame positions must contain exactly 32 numbers")
    return [_unit(v, f"positions[{i}]") for i, v in enumerate(value)]


def overlay_mouth_frames(frames: list[dict], mouth_program: dict) -> int:
    """Write mouth trajectories into 30 fps frames; return the frames changed.

    Only the program's mouth channels are touched (never 0-11, 20, 22, 26-31).
    Each clip rebases on its own first frame and returns to that base. Enabled
    b/p/m onsets start closed before opening to the final; other syllables keep
    their original base-to-final path. Frames outside the clip remain untouched.
    """
    if not isinstance(frames, list):
        raise ValueError("frames must be a list")
    if not isinstance(mouth_program, dict):
        raise ValueError("mouth program must be an object")
    duration = _finite(mouth_program.get("duration_s"), "mouth program duration")
    fps = _finite(mouth_program.get("fps"), "mouth program fps")
    validate_mouth_program(mouth_program, duration, fps)
    channels = mouth_program["channels"]
    calibrated = any(index in (13, 14, 16, 19) for index in channels)
    gain = _unit(mouth_program.get("intensity", 1.0), "intensity")

    times = []
    for position, row in enumerate(frames):
        if not isinstance(row, dict):
            raise ValueError(f"frame {position} must be an object")
        times.append(_finite(row.get("t"), f"frame {position} time"))
        _frame_positions(row.get("positions"))
    if any(later < earlier for earlier, later in zip(times, times[1:])):
        raise ValueError("frame times must be ascending")

    changed = 0
    for event in mouth_program["events"]:
        start = float(event["t"])
        end = start + float(event["duration_s"])
        first = bisect.bisect_left(times, start - _EPS)
        last = bisect.bisect_right(times, end + _EPS)
        if last <= first:
            continue
        base = list(frames[first]["positions"])
        local_mode = mouth_program.get("bilabial_closure_mode") == BILABIAL_CLOSURE_MODE
        stages = (_stages(event["final"], base, gain, calibrated,
                          _closure_fraction(event.get("initial"), end - start))
                  if local_mode else _event_stages(event, base, gain, calibrated))
        for index in range(first, last):
            if not local_mode and index == first and event.get("closure_s"):
                # Ensure even a short consonant gets a closed sample at 30fps.
                # Sub-frame vowels cannot be resolved independently at this fps.
                value = _target_pose("closed", base, gain, calibrated)
            elif index == first or index == last - 1:
                value = base  # the trajectory returns to base at both ends
            else:
                value = _sample(stages, base,
                                 (times[index] - start) / (end - start) if end > start else 0.0)
            positions = frames[index]["positions"]
            touched = False
            for channel in channels:
                updated = min(max(value[channel], 0.0), 1.0)
                if abs(updated - positions[channel]) > _EPS:
                    positions[channel] = updated
                    touched = True
            if touched:
                changed += 1
    return changed
