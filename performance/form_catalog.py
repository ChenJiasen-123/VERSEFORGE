"""Bridge the external 22-form poem action package into the local program timeline.

The package (``poem_action_package``) owns 22 authored body/head forms.  This
module only *reads* its manifest and turns each form into local, validated
timeline material:

* body keyframes -> native 10-channel ``pose`` clips (existing body compiler)
* head keyframes -> a separate head-offset track baked onto face channels
  26..28 (gimbals + neck yaw) at build time

The lip/mouth track is deliberately out of scope.  Mouth channels 12..25 are
owned by :mod:`performance.mouth_program`; no function here may write them and
the loader rejects manifests that mention lip/mouth/jaw/viseme channels.

The package is optional.  When it is absent the rest of VERSEFORGE behaves
exactly as before.  Point ``VF_POEM_ACTION_PACKAGE`` (or a project's
``form_catalog`` field) at the package directory or its ``actions.json``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Iterable

from .body_program import BODY_CHANNELS

HEAD_CHANNELS = ("yaw", "pitch", "tilt")          # package order
HEAD_FACE_INDEX = {"tilt": 26, "pitch": 27, "yaw": 28}
MOUTH_CHANNELS = tuple(range(12, 26))             # never touched
BODY_NECK_INDEX = BODY_CHANNELS.index("neck_yaw")
FORM_SCHEMA = "vf-poem-form-catalog-1"
PACKAGE_ENV = "VF_POEM_ACTION_PACKAGE"
_LIP_TOKENS = ("lip", "mouth", "jaw", "viseme", "tongue")
_TIME_KEYS = ("t", "time", "at", "offset_s", "offset", "timestamp", "start", "start_s",
              "t_ms", "time_ms", "frame", "frame_index", "f")
_POS_KEYS = ("positions", "position", "pose", "values", "value", "channels", "body")
_BODY_KEYS = ("body_keyframes", "body_frames", "body", "keyframes", "frames", "poses", "motion")
_HEAD_KEYS = ("head_keyframes", "head_offset", "head_offsets", "head", "choreo_offset", "head_choreo")


class CatalogError(ValueError):
    """Raised when a package manifest cannot be trusted."""


def _norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CatalogError(f"{label} 必须是有限数字")
    return float(value)


def _floor6(value: float) -> float:
    return math.floor(float(value) * 1_000_000.0 + 1e-9) / 1_000_000.0


def _find(mapping: dict, names: Iterable[str]) -> Any:
    normalized = {_norm(k): v for k, v in mapping.items()}
    for name in names:
        if _norm(name) in normalized:
            return normalized[_norm(name)]
    return None


def _key_tokens(key: Any) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"_", str(key))
    return [part for part in re.split(r"[^A-Za-z0-9]+", text.lower()) if part]


def _is_lip_key(key: Any) -> bool:
    tokens = _key_tokens(key)
    return any(token == bad or token.startswith(bad) for token in tokens for bad in _LIP_TOKENS)


def _strip_lip_keys(value: Any, dropped: list[str], path: str = "actions") -> Any:
    """Remove mouth/lip fields instead of importing them.

    Some package builds bundle a lip track next to body/head.  VERSEFORGE never
    consumes it: mouth channels are owned by ``mouth_program``.  Dropping the
    fields keeps the body/head bridge usable while making the exclusion explicit
    in the catalog report.
    """
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if _is_lip_key(key):
                dropped.append(f"{path}.{key}")
                continue
            cleaned[key] = _strip_lip_keys(item, dropped, f"{path}.{key}")
        return cleaned
    if isinstance(value, list):
        return [_strip_lip_keys(item, dropped, f"{path}[{index}]") for index, item in enumerate(value)]
    return value


def _as_pose(value: Any, label: str) -> list[float]:
    if isinstance(value, dict):
        lowered = {_norm(k): v for k, v in value.items()}
        missing = [c for c in BODY_CHANNELS if _norm(c) not in lowered]
        unknown = [k for k in value if _norm(k) not in {_norm(c) for c in BODY_CHANNELS}]
        if unknown:
            raise CatalogError(f"{label}: 未知身体通道 {unknown}")
        if missing:
            raise CatalogError(f"{label}: 缺少身体通道 {missing}")
        value = [lowered[_norm(c)] for c in BODY_CHANNELS]
    if not isinstance(value, list) or len(value) != len(BODY_CHANNELS):
        raise CatalogError(f"{label}: 身体姿态必须是 {len(BODY_CHANNELS)} 个归一化数值，拒绝 14/32 路输入")
    out = [_finite(v, label) for v in value]
    if any(v < 0.0 or v > 1.0 for v in out):
        raise CatalogError(f"{label}: 身体姿态必须归一化到 [0, 1]")
    return out


def _as_head(value: Any, label: str) -> list[float]:
    if value is None:
        return [0.0, 0.0, 0.0]
    if isinstance(value, dict):
        lowered = {_norm(k): v for k, v in value.items()}
        if all(_norm(c) in lowered for c in HEAD_CHANNELS):
            value = [lowered[_norm(c)] for c in HEAD_CHANNELS]
        elif "offset" in lowered:
            value = lowered["offset"]
        elif "value" in lowered:
            value = lowered["value"]
        elif "head" in lowered:
            return _as_head(lowered["head"], label)
        elif "choreooffset" in lowered:
            return _as_head(lowered["choreooffset"], label)
    if not isinstance(value, list) or len(value) != 3:
        raise CatalogError(f"{label}: 头部偏移必须是 [yaw, pitch, tilt] 三个数")
    out = [_finite(v, label) for v in value]
    if any(v < -1.0 or v > 1.0 for v in out):
        raise CatalogError(f"{label}: 头部偏移超出 [-1, 1]")
    return out


def _time_of(frame: dict, label: str, default: float | None = None) -> float:
    found = _find(frame, _TIME_KEYS)
    if found is None:
        if default is None:
            raise CatalogError(f"{label}: 关键帧缺少时间")
        return float(default)
    normal = {_norm(k): k for k in frame}
    key = next((normal[_norm(name)] for name in _TIME_KEYS if _norm(name) in normal), "")
    value = _finite(found, label)
    if _norm(key) in ("tms", "timems"):
        return value / 1000.0
    if _norm(key) in ("frame", "frameindex", "f"):
        return value / 30.0
    return value


def _frame_pairs(raw: Any, label: str, *, arity: int) -> list[tuple[float, Any]]:
    """Normalize common keyframe containers into [(t, payload), ...]."""
    if raw is None:
        return []
    if isinstance(raw, dict):
        # {t: pose} or {channel: [values...], times: [...]}
        times = _find(raw, ("times", "time", "t"))
        if isinstance(times, list):
            payload = _find(raw, _POS_KEYS)
            rows = []
            if isinstance(payload, dict) and payload and all(isinstance(v, list) for v in payload.values()):
                for index, stamp in enumerate(times):
                    frame = {name: values[index] for name, values in payload.items()
                             if isinstance(values, list) and index < len(values)}
                    rows.append((_finite(stamp, label), frame))
                return rows
            if payload is None:
                columns = {name: values for name, values in raw.items()
                           if isinstance(values, list) and len(values) == len(times)
                           and _norm(name) not in {_norm(k) for k in ("times", "time", "t")}}
                if columns:
                    for index, stamp in enumerate(times):
                        rows.append((_finite(stamp, label), {name: values[index] for name, values in columns.items()}))
                    return rows
            for index, stamp in enumerate(times):
                value = payload[index] if isinstance(payload, list) and index < len(payload) else raw
                rows.append((_finite(stamp, label), value))
            return rows
        pairs = []
        for key, value in raw.items():
            try:
                stamp = float(key)
            except (TypeError, ValueError):
                continue
            if isinstance(value, (dict, list)):
                pairs.append((stamp, value))
        if pairs:
            return sorted(pairs, key=lambda item: item[0])
        if all(_norm(k) in {_norm(c) for c in BODY_CHANNELS} for k in raw):
            return [(0.0, raw)]
        raise CatalogError(f"{label}: 无法识别关键帧对象")
    if not isinstance(raw, list):
        raise CatalogError(f"{label}: 关键帧必须是列表")
    if len(raw) == arity and all(not isinstance(v, (list, dict)) for v in raw):
        return [(0.0, raw)]
    rows: list[tuple[float, Any]] = []
    for index, frame in enumerate(raw):
        if isinstance(frame, dict):
            rows.append((_time_of(frame, f"{label}[{index}]", default=float(index)),
                         _find(frame, _POS_KEYS) if _find(frame, _POS_KEYS) is not None else frame))
        elif isinstance(frame, (list, tuple)) and len(frame) == 2 and arity != 2:
            rows.append((_finite(frame[0], f"{label}[{index}]"), frame[1]))
        elif isinstance(frame, (list, tuple)) and len(frame) == arity:
            rows.append((float(index), frame))
        else:
            raise CatalogError(f"{label}[{index}]: 无法识别关键帧")
    return rows


@dataclass(frozen=True)
class Form:
    index: int
    form_id: str
    name: str
    duration_s: float
    body: tuple[tuple[float, tuple[float, ...]], ...]
    head: tuple[tuple[float, tuple[float, float, float]], ...] = ()
    handler: str | None = None
    source: dict = field(default_factory=dict, compare=False)

    def body_at(self, t: float) -> list[float]:
        return _sample(self.body, t)

    def head_at(self, t: float) -> list[float]:
        return _sample(self.head, t) if self.head else [0.0, 0.0, 0.0]


@dataclass(frozen=True)
class FormCatalog:
    forms: tuple[Form, ...]
    path: Path | None = None
    package_dir: Path | None = None
    schema: str = FORM_SCHEMA
    package_version: str | None = None
    dropped_lip_fields: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.forms)

    def get(self, form_id: Any) -> Form:
        key = str(form_id).strip()
        upper_key = key.upper()
        for form in self.forms:
            if (
                form.form_id == key
                or str(form.index) == key
                or form.name == key
                or (form.source.get("key") and str(form.source.get("key")).upper() == upper_key)
                or (form.source.get("normal_name") and form.source.get("normal_name") == key)
            ):
                return form
        raise CatalogError(f"动作包中没有第 {form_id} 式")

    def summary(self) -> list[dict]:
        return [
            {
                "form_id": f.form_id,
                "index": f.index,
                "name": f.name,
                "duration_s": round(f.duration_s, 3),
                "has_head": bool(f.head),
            }
            for f in self.forms
        ]


def _sample(rows: tuple[tuple[float, tuple], ...], t: float) -> list[float]:
    if not rows:
        raise CatalogError("关键帧为空")
    if t <= rows[0][0]:
        return list(rows[0][1])
    for (t0, a), (t1, b) in zip(rows, rows[1:]):
        if t <= t1:
            if t1 <= t0:
                return list(b)
            p = (t - t0) / (t1 - t0)
            return [x + (y - x) * p for x, y in zip(a, b)]
    return list(rows[-1][1])


def _synthesize_real_body(
    raw_body: dict,
    item: dict,
    name: str,
    duration: float,
    handler: str | None,
    default_pose: list[float],
    ready_pose: list[float],
) -> list[tuple[float, list[float]]]:
    """Synthesize body keyframes for poem_action_package/manifest/actions.json."""
    pose_raw = raw_body.get("pose")
    pose = _as_pose(pose_raw, f"{name}.body.pose") if pose_raw is not None else list(default_pose)
    if isinstance(raw_body.get("keys"), list) and raw_body["keys"]:
        return [
            (max(0.0, float(t)), _as_pose(p, f"{name}.body@{t}"))
            for t, p in _frame_pairs(raw_body["keys"], f"{name}.body.keys", arity=len(BODY_CHANNELS))
        ]
    head_dict = item.get("head") if isinstance(item.get("head"), dict) else {}
    mode = str(raw_body.get("mode") or "").strip()

    if handler == "sweep_full":
        sweep_r_start = [0.15, 0.55, 0.85, 0.90, 0.64, 0.76, 1.00, 1.00, 1.00, 1.00]
        sweep_r_end = [0.08, 0.58, 0.82, 0.88, 0.36, 0.24, 1.00, 1.00, 1.00, 1.00]
        sweep_l_start = [1.00, 1.00, 1.00, 1.00, 0.36, 0.24, 0.15, 0.55, 0.85, 0.90]
        sweep_l_end = [1.00, 1.00, 1.00, 1.00, 0.64, 0.76, 0.08, 0.58, 0.82, 0.88]
        return_pose = [0.00, 0.50, 0.00, 0.50, 0.50, 0.50, 0.00, 0.50, 0.00, 0.50]
        rows = [
            (0.00, default_pose),
            (0.75, sweep_r_start),
            (1.10, sweep_r_start),
            (2.90, sweep_r_end),
            (3.50, sweep_r_end),
            (4.25, sweep_l_start),
            (4.60, sweep_l_start),
            (6.40, sweep_l_end),
            (7.00, sweep_l_end),
            (9.50, return_pose),
            (13.20, return_pose),
            (13.60, default_pose),
            (14.00, default_pose),
        ]
        return [(t, list(p)) for t, p in rows if t <= duration + 1e-6]

    def _with_waist_neck(w: float, n: float) -> list[float]:
        vec = list(pose)
        vec[5] = min(1.0, max(0.0, float(w)))
        vec[4] = min(1.0, max(0.0, float(n)))
        return vec

    if handler == "turn_left":
        wt = head_dict.get("waist_track") or [0.46, 0.24]
        nt = head_dict.get("neck_track") or [0.52, 0.10]
        t_mid = min(3.0, duration * 0.5)
        return [(0.0, _with_waist_neck(wt[0], nt[0])), (t_mid, _with_waist_neck(wt[1], nt[1])),
                (duration, _with_waist_neck(wt[1], nt[1]))]

    if handler == "turn_right":
        wt = head_dict.get("waist_track") or [0.24, 0.76]
        nt = head_dict.get("neck_track") or [0.10, 0.90]
        t_mid = min(4.0, duration * 0.6)
        return [(0.0, _with_waist_neck(wt[0], nt[0])), (t_mid, _with_waist_neck(wt[1], nt[1])),
                (duration, _with_waist_neck(wt[1], nt[1]))]

    if handler == "side_face_nod":
        neck_kfs = head_dict.get("neck_keyframes") or [
            [0.0, 0.9], [0.5, 0.9], [2.0, 0.1], [3.0, 0.1],
            [4.3, 0.9], [5.3, 0.9], [6.3, 0.52], [7.0, 0.52],
        ]
        rows = []
        for t_raw, neck_val in neck_kfs:
            t_val = min(duration, max(0.0, float(t_raw)))
            if rows and t_val - rows[-1][0] < 1e-6:
                continue
            vec = list(pose)
            vec[4] = min(1.0, max(0.0, float(neck_val)))
            rows.append((t_val, vec))
        return rows or [(0.0, list(pose)), (duration, list(pose))]

    if handler in ("raise_fast_return_left", "raise_fast_return_right", "raise_fast_return_both"):
        t_rise = min(0.8, duration * 0.2)
        t_ret = min(5.5, max(t_rise + 0.5, duration * 0.78))
        return [(0.0, list(default_pose)), (t_rise, list(pose)), (t_ret, list(default_pose)),
                (duration, list(default_pose))]

    if handler == "wave_out":
        wave_in = [0.02, 0.56, 0.84, 1.0, 0.5, 0.48, 0.02, 0.56, 0.84, 1.0]
        wave_out = [0.65, 0.72, 0.94, 1.0, 0.5, 0.47, 0.65, 0.72, 0.94, 1.0]
        rows = [
            (0.0, list(default_pose)),
            (0.8, wave_in),
            (2.0, wave_out),
            (3.0, wave_in),
            (4.2, wave_out),
            (5.2, wave_in),
            (6.0, list(ready_pose)),
            (duration, list(default_pose)),
        ]
        return [row for row in rows if row[0] <= duration + 1e-6]

    if handler in ("quick_left_face", "quick_right_face"):
        default_end = 0.05 if handler == "quick_left_face" else 0.95
        wt = head_dict.get("waist_track") or [0.5, default_end]
        nt = head_dict.get("neck_track") or [0.5, default_end]
        turn_pose = _with_waist_neck(wt[-1], nt[-1])
        return [(0.0, list(default_pose)), (0.8, turn_pose), (1.5, list(turn_pose)),
                (5.5, list(default_pose)), (duration, list(default_pose))]

    if mode == "hold_no_return":
        return [(0.0, list(pose)), (duration, list(pose))]

    t_enter = min(1.5, duration * 0.25)
    t_leave = max(t_enter + 0.1, max(duration - 1.5, duration * 0.75))
    if t_leave >= duration - 0.05:
        return [(0.0, list(default_pose)), (t_enter, list(pose)), (duration, list(default_pose))]
    return [(0.0, list(default_pose)), (t_enter, list(pose)), (t_leave, list(pose)), (duration, list(default_pose))]


def _synthesize_real_head(
    raw_head: dict,
    item: dict,
    duration: float,
    handler: str | None,
) -> list[tuple[float, list[float]]]:
    """Synthesize [yaw, pitch, tilt] offsets in [-0.45, 0.45] from real controller specs."""
    controller = str(raw_head.get("controller") or raw_head.get("type") or "").strip()
    hp = item.get("head_profile") or [0.5, 0.5, 0.5]
    ty, ps, tp = [max(-0.45, min(0.45, float(v) - 0.5)) for v in hp[:3]]

    def _clamp_vec(vec: list[float]) -> list[float]:
        return [max(-0.45, min(0.45, float(v))) for v in vec]

    if controller == "global_pchip":
        if item.get("key") == "PALMS":
            rows = [(0.0, [0.0, 0.0, 0.0]), (1.0, [ty, ps, 0.0]), (4.5, [ty, tp, 0.0]),
                    (5.5, [ty, tp, 0.0]), (duration, [0.0, 0.0, 0.0])]
        elif handler == "raise_fast_return_both":
            rows = [(0.0, [0.0, 0.0, 0.0]), (1.0, [0.0, 0.45, 0.0]),
                    (5.5, [0.0, 0.0, 0.0]), (duration, [0.0, 0.0, 0.0])]
        elif handler in ("raise_fast_return_left", "raise_fast_return_right"):
            rows = [(0.0, [0.0, 0.0, 0.0]), (1.0, [ty, tp, 0.0]),
                    (5.5, [0.0, 0.0, 0.0]), (duration, [0.0, 0.0, 0.0])]
        else:
            rows = [(0.0, [0.0, 0.0, 0.0]), (1.5, [ty, tp, 0.0]),
                    (5.5, [ty, tp, 0.0]), (duration, [0.0, 0.0, 0.0])]
    elif controller == "global_pchip_sweep":
        rows = [(0.0, [0.0, 0.0, 0.0]), (1.1, [-0.45, 0.0, 0.0]), (3.5, [-0.45, 0.0, 0.0]),
                (6.4, [0.45, 0.0, 0.0]), (7.0, [0.45, 0.0, 0.0]), (9.5, [0.0, 0.0, 0.0]),
                (duration, [0.0, 0.0, 0.0])]
    elif controller == "nod":
        kfs = raw_head.get("keyframes") or [[0.5, 0.5], [2.0, 0.25], [3.5, 0.5], [5.0, 0.25], [6.5, 0.5], [7.0, 0.5]]
        rows = [(float(t), [0.0, float(p) - 0.5, 0.0]) for t, p in kfs]
        if not rows or rows[0][0] > 1e-6:
            rows.insert(0, (0.0, [0.0, 0.0, 0.0]))
    elif controller == "body_neck_turn":
        tilt = float(raw_head.get("tilt", 0.0))
        amp = float(raw_head.get("nod_amplitude", 0.25))
        rows = [(0.0, [0.0, 0.0, 0.0]), (1.5, [0.0, 0.0, tilt]), (2.8, [0.0, -amp, tilt]),
                (4.1, [0.0, 0.0, tilt]), (5.4, [0.0, -amp, tilt]), (6.7, [0.0, 0.0, 0.0]),
                (duration, [0.0, 0.0, 0.0])]
    elif controller == "body_neck_sideface":
        tilt = float(raw_head.get("tilt", 0.1))
        amp = float(raw_head.get("nod_amplitude", 0.18))
        rows = [(0.0, [0.0, 0.0, 0.0]), (1.0, [0.0, 0.0, -tilt]), (2.5, [0.0, -amp, tilt]),
                (3.5, [0.0, 0.0, tilt]), (4.8, [0.0, -amp, -tilt]), (5.8, [0.0, 0.0, -tilt]),
                (duration, [0.0, 0.0, 0.0])]
    elif controller == "sine_nod":
        cycles = max(1, int(raw_head.get("cycles", 3)))
        center = float(raw_head.get("center", 0.425))
        amp = float(raw_head.get("amplitude", 0.075))
        n_pts = 2 * cycles + 1
        rows = []
        for i in range(n_pts):
            t_val = duration * i / (n_pts - 1)
            pitch_off = (center + amp * math.cos(2.0 * math.pi * cycles * t_val / duration)) - 0.5
            rows.append((t_val, [0.0, pitch_off, 0.0]))
    elif controller == "quick_face":
        tilt = float(raw_head.get("tilt", 0.3))
        rows = [(0.0, [0.0, 0.0, 0.0]), (0.8, [0.0, 0.0, tilt]), (1.5, [0.0, 0.0, tilt]),
                (6.0, [0.0, 0.0, 0.0]), (duration, [0.0, 0.0, 0.0])]
    else:
        rows = [(0.0, [0.0, 0.0, 0.0]), (duration, [0.0, 0.0, 0.0])]

    cleaned: list[tuple[float, list[float]]] = []
    for t_val, vec in rows:
        t_clamped = min(duration, max(0.0, float(t_val)))
        if cleaned and t_clamped - cleaned[-1][0] < 1e-6:
            continue
        cleaned.append((t_clamped, _clamp_vec(vec)))
    if not cleaned:
        cleaned = [(0.0, [0.0, 0.0, 0.0]), (duration, [0.0, 0.0, 0.0])]
    elif cleaned[-1][0] < duration - 1e-6:
        cleaned.append((duration, [0.0, 0.0, 0.0]))
    return cleaned


def _parse_form(
    item: Any,
    ordinal: int,
    *,
    default_duration: float,
    default_pose: list[float] | None = None,
    ready_pose: list[float] | None = None,
) -> Form:
    if not isinstance(item, dict):
        raise CatalogError(f"第 {ordinal} 式必须是对象")
    index_raw = _find(item, ("index", "form_id", "id", "form", "no", "number"))
    if index_raw is None:
        index = ordinal
    else:
        digits = re.search(r"\d+", str(index_raw))
        index = int(digits.group()) if digits else ordinal
    name = _find(item, ("name", "title", "label", "式名"))
    name = str(name).strip() if isinstance(name, (str, int, float)) and str(name).strip() else f"第{index}式"
    duration = _find(item, ("duration_s", "duration_sec", "duration", "seconds", "length_s", "时长"))
    duration = _finite(duration, f"{name}.duration") if duration is not None else default_duration
    if not 0.2 <= duration <= 120:
        raise CatalogError(f"{name}.duration 超出 [0.2, 120] 秒")
    handler = _find(item, ("handler", "handler_name", "runtime"))
    handler = str(handler) if isinstance(handler, str) and handler.strip() else None

    base_default = list(default_pose) if default_pose is not None else [0.5] * len(BODY_CHANNELS)
    base_ready = list(ready_pose) if ready_pose is not None else list(base_default)

    raw_body = _find(item, _BODY_KEYS)
    if raw_body is None and isinstance(item.get("keyframes"), dict):
        raw_body = _find(item["keyframes"], _BODY_KEYS)
    if raw_body is None:
        raise CatalogError(f"{name}: 缺少身体关键帧")
    body_rows = []
    if (
        isinstance(raw_body, dict)
        and _find(raw_body, ("times", "time", "t")) is None
        and ("pose" in raw_body or "mode" in raw_body or "keys" in raw_body)
    ):
        for t, payload in _synthesize_real_body(raw_body, item, name, duration, handler, base_default, base_ready):
            body_rows.append((max(0.0, t), tuple(_as_pose(payload, f"{name}.body@{t}"))))
    else:
        for t, payload in _frame_pairs(raw_body, f"{name}.body", arity=len(BODY_CHANNELS)):
            if t < -1e-6 or t > duration + 1e-6:
                raise CatalogError(f"{name}.body: 关键帧时间 {t} 超出时长 {duration}")
            body_rows.append((max(0.0, t), tuple(_as_pose(payload, f"{name}.body@{t}"))))
    if not body_rows:
        raise CatalogError(f"{name}: 身体关键帧为空")
    if len(body_rows) == 1:
        body_rows.append((duration, body_rows[0][1]))
    body_rows.sort(key=lambda row: row[0])
    if body_rows[0][0] > 1e-6:
        body_rows.insert(0, (0.0, body_rows[0][1]))
    for (t0, _), (t1, _) in zip(body_rows, body_rows[1:]):
        if t1 - t0 < 1e-6:
            raise CatalogError(f"{name}.body: 关键帧时间必须严格递增")

    raw_head = _find(item, _HEAD_KEYS)
    if raw_head is None and isinstance(item.get("keyframes"), dict):
        raw_head = _find(item["keyframes"], _HEAD_KEYS)
    head_rows = []
    if (
        isinstance(raw_head, dict)
        and _find(raw_head, ("times", "time", "t")) is None
        and ("controller" in raw_head or "type" in raw_head)
    ):
        for t, payload in _synthesize_real_head(raw_head, item, duration, handler):
            head_rows.append((max(0.0, t), tuple(_as_head(payload, f"{name}.head@{t}"))))
    else:
        for t, payload in _frame_pairs(raw_head, f"{name}.head", arity=3) if raw_head is not None else []:
            if t < -1e-6 or t > duration + 1e-6:
                raise CatalogError(f"{name}.head: 关键帧时间 {t} 超出时长 {duration}")
            head_rows.append((max(0.0, t), tuple(_as_head(payload, f"{name}.head@{t}"))))
    head_rows.sort(key=lambda row: row[0])
    if head_rows and head_rows[0][0] > 1e-6:
        head_rows.insert(0, (0.0, head_rows[0][1]))
    if head_rows and len(head_rows) == 1:
        head_rows.append((duration, head_rows[0][1]))

    return Form(
        index=index,
        form_id=str(index),
        name=name,
        duration_s=duration,
        body=tuple(body_rows),
        head=tuple(head_rows),
        handler=handler,
        source={
            "key": str(item.get("key") or ""),
            "normal_name": str(item.get("normal_name") or ""),
            "description": str(item.get("description") or ""),
        },
    )


def _collection(data: Any) -> tuple[list[Any], dict]:
    meta: dict[str, Any] = {}
    if isinstance(data, list):
        return data, meta
    if not isinstance(data, dict):
        raise CatalogError("actions.json 顶层必须是对象或数组")
    meta = {k: v for k, v in data.items() if k not in ("actions", "forms", "items", "gallery", "式")}
    for key in ("actions", "forms", "items", "gallery", "式"):
        found = _find(data, (key,))
        if isinstance(found, list):
            return found, meta
        if isinstance(found, dict):
            if all(isinstance(v, dict) for v in found.values()):
                rows = []
                for name, value in found.items():
                    row = dict(value)
                    row.setdefault("name", name)
                    rows.append(row)
                return rows, meta
            return [found], meta
    if all(isinstance(v, dict) for v in data.values()):
        return list(data.values()), meta
    raise CatalogError("actions.json 中找不到 22 式动作列表")


def _manifest_path(path: Path) -> Path:
    if path.is_file():
        return path
    for relative in ("manifest/actions.json", "actions.json", "manifest/forms.json"):
        candidate = path / relative
        if candidate.is_file():
            return candidate
    raise CatalogError(f"{path} 下没有 manifest/actions.json")


def find_package(explicit: str | Path | None = None) -> Path | None:
    """Locate the package without guessing outside the repository or env."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.exists():
            raise CatalogError(f"指定的动作包路径不存在: {path}")
        return path
    env = os.environ.get(PACKAGE_ENV)
    if env:
        path = Path(env).expanduser()
        if path.exists():
            return path
    repo = Path(__file__).resolve().parents[1]
    for relative in (
        "poem_action_package",
        "third_party/poem_action_package",
        "var/poem_action_package",
        "tmp/poem_action_package",
    ):
        candidate = repo / relative
        if candidate.exists():
            return candidate
    return None


def _extract_default_pose(meta: dict) -> list[float]:
    body_meta = meta.get("body")
    if isinstance(body_meta, dict) and isinstance(body_meta.get("default"), list) and len(body_meta["default"]) == len(BODY_CHANNELS):
        try:
            return _as_pose(body_meta["default"], "body.default")
        except CatalogError:
            pass
    return [0.5] * len(BODY_CHANNELS)


def _extract_ready_pose(rows: list[Any], default_pose: list[float]) -> list[float]:
    for item in rows:
        if not isinstance(item, dict):
            continue
        idx = _find(item, ("index", "form_id", "id", "form", "no", "number"))
        key = str(item.get("key") or "").upper()
        if str(idx) == "1" or key == "READY":
            raw_body = _find(item, _BODY_KEYS)
            if isinstance(raw_body, dict) and isinstance(raw_body.get("pose"), list) and len(raw_body["pose"]) == len(BODY_CHANNELS):
                try:
                    return _as_pose(raw_body["pose"], "READY.body.pose")
                except CatalogError:
                    pass
    return list(default_pose)


def load_catalog(path: str | Path | None = None, *, expected_forms: int | None = 22) -> FormCatalog:
    target = find_package(path)
    if target is None:
        raise CatalogError(
            f"找不到 22 式动作包；设置 {PACKAGE_ENV} 指向 poem_action_package 目录或 actions.json"
        )
    manifest = _manifest_path(target)
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as error:
        raise CatalogError(f"无法读取 {manifest}: {error}") from error
    dropped: list[str] = []
    rows, meta = _collection(_strip_lip_keys(data, dropped))
    default_pose = _extract_default_pose(meta)
    ready_pose = _extract_ready_pose(rows, default_pose)
    forms = [
        _parse_form(item, i + 1, default_duration=7.0, default_pose=default_pose, ready_pose=ready_pose)
        for i, item in enumerate(rows)
    ]
    forms.sort(key=lambda form: form.index)
    if expected_forms is not None and len(forms) != expected_forms:
        raise CatalogError(f"动作包应有 {expected_forms} 式，实际解析到 {len(forms)} 式")
    seen = set()
    for form in forms:
        if form.form_id in seen:
            raise CatalogError(f"重复的动作编号: {form.form_id}")
        seen.add(form.form_id)
    version = _find(meta, ("version", "package_version", "schema_version"))
    package_dir = manifest.parent.parent if manifest.name == "actions.json" and manifest.parent.name == "manifest" else manifest.parent
    return FormCatalog(forms=tuple(forms), path=manifest, package_dir=package_dir,
                       package_version=str(version) if version is not None else None,
                       dropped_lip_fields=tuple(dropped))


def resolve_time(at: Any, anchors: dict[str, float] | None = None) -> float:
    if isinstance(at, dict):
        anchor = at.get("anchor")
        if not isinstance(anchor, str) or not anchor:
            raise CatalogError("时间锚点必须包含非空 anchor")
        if not anchors or anchor not in anchors:
            raise CatalogError(f"未知时间锚点: {anchor}")
        return float(anchors[anchor]) + _finite(at.get("offset_s", 0), "offset_s")
    return _finite(at, "at")


def _coalesce_segments(rows: list[tuple[float, Any]], length: float) -> list[tuple[float, float, Any]]:
    """Build contiguous [s0, s1, target] segments >= 0.02s covering [0, length]."""
    raw: list[tuple[float, float, Any]] = []
    for i in range(len(rows) - 1):
        t0, _ = rows[i]
        t1, target = rows[i + 1]
        if t1 > t0:
            raw.append((t0, t1, target))
    if rows[-1][0] < length - 0.02:
        raw.append((rows[-1][0], length, rows[-1][1]))
    if not raw:
        raw = [(0.0, length, rows[-1][1])]

    coalesced: list[tuple[float, float, Any]] = []
    pending_start: float | None = None
    for s0, s1, target in raw:
        if pending_start is None:
            pending_start = s0
        if s1 - pending_start >= 0.02:
            coalesced.append((pending_start, s1, target))
            pending_start = None
    if pending_start is not None:
        if coalesced:
            prev_s0, _, _ = coalesced[-1]
            coalesced[-1] = (prev_s0, length, rows[-1][1])
        else:
            coalesced.append((0.0, length, rows[-1][1]))
    elif coalesced and length - coalesced[-1][1] > 1e-6:
        prev_s0, _, _ = coalesced[-1]
        coalesced[-1] = (prev_s0, length, rows[-1][1])
    return coalesced


def expand_form_program(
    body_program: dict,
    catalog: FormCatalog,
    anchors: dict[str, float],
    duration: float,
    *,
    neutral: list[float] | None = None,
    gain: float = 1.0,
    max_amplitude: float | None = 0.05,
    force_neutral_neck: bool = True,
    max_velocity_per_s: float | list[float] | None = None,
    limits: list[list[float]] | None = None,
) -> tuple[dict, list[dict]]:
    """Expand ``kind="form"`` clips into local pose clips plus a head track.

    Returns ``(body_program, head_events)``.  The returned body program contains
    only pose clips the existing native compiler already understands.
    """
    if not isinstance(body_program, dict):
        raise CatalogError("body_program 必须是对象")
    neutral = list(neutral) if neutral is not None else [0.5] * len(BODY_CHANNELS)
    if len(neutral) != len(BODY_CHANNELS):
        raise CatalogError("neutral 必须是 10 路身体姿态")
    if not 0.0 < gain <= 2.0:
        raise CatalogError("动作幅度 gain 必须在 (0, 2]")
    if max_amplitude is not None and not 0.0 < max_amplitude <= 1.0:
        raise CatalogError("max_amplitude 必须在 (0, 1]")
    max_vel: list[float] | None = None
    if max_velocity_per_s is not None:
        if isinstance(max_velocity_per_s, (int, float)):
            max_vel = [float(max_velocity_per_s)] * len(BODY_CHANNELS)
        else:
            max_vel = [float(v) for v in max_velocity_per_s]
        if len(max_vel) != len(BODY_CHANNELS):
            raise CatalogError("max_velocity_per_s 必须是标量或 10 路列表")

    clips = body_program.get("clips") or []
    if not isinstance(clips, list):
        raise CatalogError("body_program.clips 必须是列表")
    if any(isinstance(clip, dict) and clip.get("kind") == "form" for clip in clips):
        if body_program.get("neck_owner") not in (None, "body"):
            raise CatalogError("22 式动作需要 neck_owner=body；颈部由身体与头部轨道统一协调")
        body_program = {**body_program, "neck_owner": "body"}

    resolved_clips: list[tuple[float, int, dict]] = []
    for idx, raw in enumerate(clips):
        if not isinstance(raw, dict):
            raise CatalogError("每个 body clip 必须是对象")
        clip_start = resolve_time(raw.get("at", 0.0), anchors)
        resolved_clips.append((clip_start, idx, raw))
    resolved_clips.sort(key=lambda item: (item[0], item[1]))

    expanded: list[dict] = []
    head_events: list[dict] = []
    prev_pose = list(neutral)
    prev_end = 0.0
    prev_head_end = 0.0

    for start, _, raw in resolved_clips:
        kind = raw.get("kind")
        if kind != "form":
            expanded.append(raw)
            if isinstance(raw.get("duration_s"), (int, float)):
                prev_end = max(prev_end, round(start + float(raw["duration_s"]), 6))
            continue
        form = catalog.get(raw.get("form_id", raw.get("form")))
        length = _finite(raw.get("duration_s", form.duration_s), f"{form.name}.duration_s")
        if length <= 0 or length > form.duration_s + 1e-6:
            raise CatalogError(f"{form.name}: 节目内时长必须在 (0, {form.duration_s}]")
        if start < -1e-6 or start + length > duration + 1e-6:
            raise CatalogError(f"{form.name}: 动作超出节目时间轴")
        local_gain = _finite(raw.get("gain", gain), f"{form.name}.gain")
        if not 0.0 < local_gain <= 2.0:
            raise CatalogError(f"{form.name}: gain 必须在 (0, 2]")
        prefix = str(raw.get("id") or f"form-{form.index}")
        scale = length / form.duration_s
        rows = [(t * scale, pos) for t, pos in form.body]

        def _pose(values):
            pose = []
            for n, v in zip(neutral, values):
                delta = (v - n) * local_gain
                if max_amplitude is not None:
                    delta = min(max_amplitude, max(-max_amplitude, delta))
                pose.append(min(1.0, max(0.0, n + delta)))
            if limits is not None:
                for ch_idx, (lo, hi) in enumerate(limits):
                    pose[ch_idx] = min(float(hi), max(float(lo), pose[ch_idx]))
            if force_neutral_neck:
                pose[BODY_NECK_INDEX] = neutral[BODY_NECK_INDEX]
            return [round(value, 6) for value in pose]

        duration_cap = _floor6(duration)
        emitted: list[dict] = []
        for s0, s1, raw_pos in _coalesce_segments(rows, length):
            abs_start = round(start + s0, 6)
            if abs_start < prev_end:
                if prev_end - abs_start <= 1e-5:
                    abs_start = round(prev_end + 1e-6, 6) if prev_end > round(prev_end, 6) else round(prev_end, 6)
                else:
                    raise CatalogError(f"{form.name}: 身体动作时间重叠")
            abs_end = min(duration_cap, round(start + s1, 6))
            span = round(abs_end - abs_start, 6)
            if abs_start + span > duration:
                span = _floor6(duration - abs_start)
            if span < 0.02:
                continue
            target = _pose(raw_pos)
            if max_vel is not None:
                steps = max(2, int(math.floor(span * 1000 / 10 + 1e-10)))
                actual_duration = steps * 0.01
                for ch_idx in range(len(BODY_CHANNELS)):
                    if force_neutral_neck and ch_idx == BODY_NECK_INDEX:
                        continue
                    max_delta = max_vel[ch_idx] * actual_duration * 0.98
                    diff = target[ch_idx] - prev_pose[ch_idx]
                    if abs(diff) > max_delta:
                        target[ch_idx] = prev_pose[ch_idx] + math.copysign(max_delta, diff)
                    target[ch_idx] = round(min(1.0, max(0.0, target[ch_idx])), 6)
            emitted.append({
                "id": f"{prefix}-pose-{len(emitted) + 1}",
                "kind": "pose",
                "at": abs_start,
                "duration_s": span,
                "positions": target,
                "form_group": prefix,
                "form_id": form.form_id,
                "form_name": form.name,
            })
            prev_pose = list(target)
            prev_end = abs_start + span
        expanded.extend(emitted)

        if form.head:
            head_rows = [(t * scale, off) for t, off in form.head]
            for s0, s1, raw_off in _coalesce_segments(head_rows, length):
                abs_start = round(start + s0, 6)
                if abs_start < prev_head_end:
                    if prev_head_end - abs_start <= 1e-5:
                        abs_start = prev_head_end
                    else:
                        raise CatalogError("头部事件重叠；22 式动作不能在同一时间抢控头部")
                abs_end = min(duration_cap, round(start + s1, 6))
                span = round(abs_end - abs_start, 6)
                if abs_start + span > duration:
                    span = _floor6(duration - abs_start)
                if span < 0.02:
                    continue
                head_events.append({
                    "t": abs_start,
                    "duration_s": span,
                    "offset": [round(min(1.0, max(-1.0, value)), 6) for value in raw_off],
                    "form_id": form.form_id,
                    "form_name": form.name,
                })
                prev_head_end = round(abs_start + span, 6)
    head_events.sort(key=lambda event: event["t"])
    for previous, current in zip(head_events, head_events[1:]):
        if current["t"] < previous["t"] + previous["duration_s"] - 1e-6:
            raise CatalogError("头部事件重叠；22 式动作不能在同一时间抢控头部")
    return {**body_program, "clips": expanded}, head_events


def validate_head_events(events: Any, duration: float) -> list[dict]:
    if events in (None, []):
        return []
    if not isinstance(events, list):
        raise CatalogError("head_offsets 必须是列表")
    out = []
    previous_end = 0.0
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise CatalogError(f"head_offsets[{index}] 必须是对象")
        t = _finite(event.get("t"), f"head_offsets[{index}].t")
        length = _finite(event.get("duration_s"), f"head_offsets[{index}].duration_s")
        if t < -1e-9 or t < previous_end - 1e-6 or length <= 0 or t + length > duration + 1e-6:
            raise CatalogError(f"head_offsets[{index}] 时间非法或重叠")
        offset = _as_head(event.get("offset"), f"head_offsets[{index}].offset")
        out.append({"t": round(t, 6), "duration_s": round(length, 6), "offset": offset,
                    "form_id": str(event.get("form_id", "")),
                    "form_name": str(event.get("form_name", ""))})
        previous_end = t + length
    return out


def _sample_head(events: list[dict], t: float) -> list[float]:
    if not events:
        return [0.0, 0.0, 0.0]
    if t < events[0]["t"] - 1e-9:
        return [0.0, 0.0, 0.0]
    previous = [0.0, 0.0, 0.0]
    for event in events:
        start = event["t"]
        end = start + event["duration_s"]
        if t < start - 1e-9:
            return previous
        current = event["offset"]
        if t <= end + 1e-9:
            if end - start <= 1e-9:
                return list(current)
            p = min(1.0, max(0.0, (t - start) / (end - start)))
            return [a + (b - a) * p for a, b in zip(previous, current)]
        previous = current
    return list(previous)


def apply_head_offsets(frames: list[dict], events: list[dict], *, gain: float = 0.28,
                       include_yaw: bool = False) -> int:
    """Add form head offsets to face gimbal channels only.

    By default only tilt/pitch (26/27) move.  Channel 28 (neck_yaw) is the same
    physical motor as body channel 4, so yaw stays frozen unless the caller has
    explicitly verified that both tracks agree.  Channels 0..25 (including every
    mouth channel 12..25) are asserted to stay bit-identical.
    """
    if not events:
        return 0
    if not 0.0 < gain <= 1.0:
        raise CatalogError("head offset gain 必须在 (0, 1]")
    channels = [("tilt", 26), ("pitch", 27)]
    if include_yaw:
        channels.append(("yaw", 28))
    changed = 0
    for frame in frames:
        positions = frame.get("positions")
        if not isinstance(positions, list) or len(positions) != 32:
            raise CatalogError("face frame 必须是 32 通道")
        before = list(positions)
        t = _finite(frame.get("t"), "face frame t")
        offset = dict(zip(HEAD_CHANNELS, _sample_head(events, t)))
        for channel, index in channels:
            positions[index] = round(min(1.0, max(0.0, before[index] + offset[channel] * gain)), 6)
        if any(positions[i] != before[i] for i in range(26)):
            raise CatalogError("头部偏移意外改写了面部/口型通道")
        if not include_yaw and positions[28] != before[28]:
            raise CatalogError("头部偏航默认冻结，不得改写 neck_yaw")
        if any(positions[i] != before[i] for i in range(29, 32)):
            raise CatalogError("头部偏移意外改写了保留通道")
        if positions != before:
            changed += 1
    return changed


def plan_forms_for_lines(
    catalog: FormCatalog,
    line_starts: list[float],
    duration: float,
    *,
    max_forms: int | None = None,
    poem_lines: list[str] | None = None,
    tail_after_forms: bool = False,
) -> dict:
    """Plan continuous, uninterrupted 22-form choreography across [0.0, duration].

    Uses complete, uncut original forms (`7.0s` / `14.0s`) back-to-back with
    zero dead gaps. Only if the remaining tail at the very end is shorter than
    the minimum form duration does it append a single Form 12 (`DEFAULT_FORM`)
    closing settle (capped only by remaining duration).
    """
    if max_forms is not None and max_forms < 1:
        raise CatalogError("max_forms 必须 >= 1")
    if duration <= 0.02:
        raise CatalogError("节目时长过短，无法编排动作")
    _ = line_starts
    by_index = {form.index: form for form in catalog.forms}
    min_form_dur = min(form.duration_s for form in catalog.forms)

    middle_pool = [2, 4, 3, 6, 7, 8, 9, 14, 15, 16, 17, 18, 19, 20, 5, 21, 22, 13, 11, 10]
    if poem_lines:
        digest = hashlib.sha256("\n".join(poem_lines).encode("utf-8")).digest()
        rot = int.from_bytes(digest[:4], "big") % len(middle_pool)
        rotated_pool = middle_pool[rot:] + middle_pool[:rot]
    else:
        rotated_pool = list(middle_pool)
    pool_pos = 0

    def _pick_form(slot: int, remaining: float, prev_index: int | None) -> Form:
        nonlocal pool_pos
        if len(catalog) == 22 and all(idx in by_index for idx in range(1, 23)):
            if slot == 0 and remaining >= by_index[1].duration_s - 1e-6:
                return by_index[1]
            if slot > 0 and remaining < 14.0 - 1e-6 and remaining >= 7.0 - 1e-6:
                closing = 10 if prev_index != 10 else 12
                return by_index[closing]
            for _ in range(len(rotated_pool)):
                candidate_idx = rotated_pool[pool_pos % len(rotated_pool)]
                pool_pos += 1
                if candidate_idx == prev_index:
                    continue
                candidate_form = by_index[candidate_idx]
                if candidate_form.duration_s > remaining + 1e-6:
                    continue
                return candidate_form
            return by_index[2 if prev_index != 2 else 4]
        fitting = [f for f in catalog.forms if f.duration_s <= remaining + 1e-6]
        search_pool = fitting if fitting else catalog.forms
        for offset in range(len(search_pool)):
            candidate = search_pool[(slot + offset) % len(search_pool)]
            if len(search_pool) == 1 or candidate.index != prev_index:
                return candidate
        return search_pool[slot % len(search_pool)]

    chosen: list[dict] = []
    cursor = 0.0
    slot = 0
    prev_index: int | None = None
    while duration - cursor >= min_form_dur - 1e-6 and (max_forms is None or len(chosen) < max_forms):
        remaining = duration - cursor
        form = _pick_form(slot, remaining, prev_index)
        clip_start = round(cursor, 6)
        if remaining <= form.duration_s + 1e-6:
            clip_len = _floor6(duration - clip_start)
        else:
            clip_len = round(form.duration_s, 6)
        if clip_len < 0.02:
            break
        chosen.append({
            "id": f"form-{form.index}-{slot + 1}",
            "kind": "form",
            "form_id": form.form_id,
            "at": clip_start,
            "duration_s": clip_len,
        })
        cursor = round(clip_start + clip_len, 6)
        prev_index = form.index
        slot += 1

    tail_remaining = _floor6(duration - round(cursor, 6))
    if tail_remaining > 0.02 and (max_forms is None or len(chosen) < max_forms):
        if chosen or tail_after_forms:
            tail_form = by_index.get(12) or min(catalog.forms, key=lambda f: f.duration_s)
        else:
            tail_form = by_index.get(1) or catalog.forms[0]
        clip_start = round(cursor, 6)
        chosen.append({
            "id": f"form-{tail_form.index}-{slot + 1}",
            "kind": "form",
            "form_id": tail_form.form_id,
            "at": clip_start,
            "duration_s": _floor6(duration - clip_start),
        })
    return {"neck_owner": "body", "clips": chosen}


def catalog_reference_payload(catalog: FormCatalog) -> dict:
    """Return a non-lip 22-form action reference payload for the choreography agent."""
    return {
        "schema": catalog.schema,
        "path": str(catalog.path) if catalog.path else None,
        "count": len(catalog),
        "continuous_required": True,
        "lip_track_excluded": True,
        "forms": [
            {
                "form_id": f.form_id,
                "index": f.index,
                "key": f.source.get("key", ""),
                "name": f.name,
                "normal_name": f.source.get("normal_name", ""),
                "description": f.source.get("description", ""),
                "reference_duration_s": round(f.duration_s, 3),
                "has_head": bool(f.head),
            }
            for f in catalog.forms
        ],
    }


def describe_catalog(catalog: FormCatalog) -> dict:
    return {
        "schema": catalog.schema,
        "path": str(catalog.path) if catalog.path else None,
        "package_version": catalog.package_version,
        "count": len(catalog),
        "dropped_lip_fields": list(catalog.dropped_lip_fields),
        "forms": catalog.summary(),
    }


def _main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="检查 22 式动作包并转换为本地时间轴")
    parser.add_argument("path", nargs="?", help="动作包目录或 actions.json")
    parser.add_argument("--allow-any-count", action="store_true", help="测试/预览时允许非 22 式")
    parser.add_argument("--json", action="store_true", help="输出完整解析结果")
    args = parser.parse_args(argv)
    catalog = load_catalog(args.path, expected_forms=None if args.allow_any_count else 22)
    report = describe_catalog(catalog)
    if args.json:
        report = {**report, "forms": [
            {**row, "body_keyframes": len(form.body), "head_keyframes": len(form.head)}
            for row, form in zip(report["forms"], catalog.forms)
        ]}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())


def write_form_project(project_path: str | Path, catalog: FormCatalog, output: str | Path,
                       *, max_forms: int | None = None) -> Path:
    """Write a project that uses forms for the body track and keeps face/mouth as-is."""
    import shutil

    project_path = Path(project_path).resolve()
    project = json.loads(project_path.read_text(encoding="utf-8-sig"))
    base = project_path.parent
    timeline_path = (base / project["face_timeline"]).resolve()
    timeline = json.loads(timeline_path.read_text(encoding="utf-8-sig"))
    duration = _finite(timeline.get("duration"), "timeline.duration")
    onsets = timeline.get("onsets")
    if not isinstance(onsets, list) or not onsets:
        anchors = timeline.get("anchors") or {}
        onsets = [value for key, value in sorted(anchors.items()) if re.fullmatch(r"line\.\d+\.start", key)]
    poem_lines: list[str] | None = None
    if project.get("poem"):
        poem_data = json.loads((base / project["poem"]).resolve().read_text(encoding="utf-8-sig"))
        poem_obj = poem_data.get("poem", poem_data)
        raw_lines = poem_obj.get("display_lines", poem_obj.get("lines")) or []
        poem_lines = [str(s).strip() for s in raw_lines if isinstance(s, str) and s.strip()]
    plan = plan_forms_for_lines(
        catalog,
        [float(v) for v in onsets],
        duration,
        max_forms=max_forms,
        poem_lines=poem_lines,
    )

    out = Path(output).resolve()
    if out.exists() and any(out.iterdir()):
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "body-program.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    project = dict(project)
    for key in ("poem", "audio", "face_timeline", "text_timeline", "sdk_root", "body_profile"):
        if project.get(key):
            project[key] = str((base / project[key]).resolve())
    if not timeline.get("cues"):
        from .program import _load_face_presets
        sdk_path = Path(project["sdk_root"]) if project.get("sdk_root") else None
        cfg, _, _ = _load_face_presets(sdk_path)
        updated_timeline = dict(timeline)
        updated_timeline["cues"] = [{
            "t": 0.0,
            "duration": min(0.8, duration),
            "positions": list(cfg["neutral"]),
            "note": "neutral face base",
        }]
        local_timeline = out / "face_timeline.json"
        local_timeline.write_text(json.dumps(updated_timeline, ensure_ascii=False, indent=2), encoding="utf-8")
        project["face_timeline"] = "face_timeline.json"
    project["body_program"] = "body-program.json"
    project["form_catalog"] = str(catalog.path) if catalog.path else ""
    target = out / "project.json"
    target.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    return target
