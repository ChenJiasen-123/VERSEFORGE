"""给 recitation.py 输出生成逐字时间轴（v2，修正漂移）。

v1 的 bug：累加 seg*.wav 原始时长，但 full.wav 每段都做过 trim_tail 裁尾，
导致累计漂移、末字超出录音结尾。

v2 做法：
1. 对 full.wav 整体跑 whisper 词级时间戳（绝对时间，和录音一致，不会漂移）；
2. 对齐到全文文字；
3. 段边界用 trim_tail 复现（和 recitation.py 一致）；
4. 输出时间轴 + 音频哈希 + 时长 + 越界检查。
"""
import argparse
import hashlib
import json
import os
import wave
from difflib import SequenceMatcher

import numpy as np
import librosa
from faster_whisper import WhisperModel

PUNCT = "，。！？；：、,.!?;:/《》〈〉【】…—~「」『』（）()“”‘’ "


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wav_duration(path):
    w = wave.open(path); d = w.getnframes() / w.getframerate(); w.close(); return d


def trim_tail(y, sr, keep_ms=60):
    """与 recitation.py 完全一致：裁掉尾部静音。"""
    frame = int(sr * 0.02)
    nf = len(y) // frame
    rms = np.sqrt(np.mean(y[: nf * frame].reshape(nf, frame) ** 2, axis=1))
    thr = 10 ** (-50 / 20)
    idx = np.where(rms > thr)[0]
    if len(idx) == 0:
        return y
    end = int((idx[-1] + 1) * frame) + int(sr * keep_ms / 1000)
    return y[: min(len(y), end)]


def align_chars(whisper_words, full_text):
    """把 whisper 词级时间戳对齐到全文（绝对时间）。"""
    orig = [c for c in full_text if c not in PUNCT]
    ws = [w for w in whisper_words if w[0].strip()]
    if not ws or not orig:
        return []
    flat = []
    for w in ws:
        cs = list(w[0])
        for k, ch in enumerate(cs):
            s = w[1] + (w[2] - w[1]) * k / len(cs)
            e = w[1] + (w[2] - w[1]) * (k + 1) / len(cs)
            flat.append((ch, s, e))
    wstr = "".join(c for c, _, _ in flat)
    ostr = "".join(orig)
    if wstr == ostr:
        return [(c, s, e) for c, s, e in flat]
    sm = SequenceMatcher(None, wstr, ostr)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out.append((orig[j1 + k], flat[i1 + k][1], flat[i1 + k][2]))
        elif tag in ("replace", "insert"):
            ws_ = flat[i1][1] if i1 < len(flat) else (out[-1][2] if out else 0.0)
            we_ = flat[i2 - 1][2] if i2 > i1 else ws_
            for k in range(j2 - j1):
                cs = ws_ + (we_ - ws_) * k / max(1, j2 - j1)
                ce = ws_ + (we_ - ws_) * (k + 1) / max(1, j2 - j1)
                out.append((orig[j1 + k], cs, ce))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="recitation.py 输出目录（含 full.wav + manifest.json）")
    args = ap.parse_args()

    manifest = json.load(open(os.path.join(args.dir, "manifest.json")))
    segs = manifest["segments"]
    full_text = "".join(s["text"] for s in segs)
    full_wav = os.path.join(args.dir, "full.wav")
    sr = 22050

    # 1) whisper 词级时间戳（绝对时间）
    asr = WhisperModel("small", device="cpu", compute_type="int8",
                       download_root="/home/cwadmin/verseforge-gpu/recitation/work/asr_models")
    words = []
    sgs, _ = asr.transcribe(full_wav, language="zh", beam_size=1, word_timestamps=True)
    for sg in sgs:
        for w in sg.words:
            words.append((w.word, w.start, w.end))

    # 2) 对齐到全文
    chars_raw = align_chars(words, full_text)

    # 3) 段边界：复现 trim_tail 裁尾后的实际时长
    seg_entries = []
    char_idx = 0
    seg_start = 0.0
    for i, s in enumerate(segs):
        y, _ = librosa.load(os.path.join(args.dir, f"seg{i:02d}.wav"), sr=sr)
        trimmed = trim_tail(y, sr)
        seg_dur = len(trimmed) / sr
        seg_end = seg_start + seg_dur
        # 从 chars_raw 中取这段对应的字符（按段文字长度）
        n = len([c for c in s["text"] if c not in PUNCT])
        seg_chars = chars_raw[char_idx: char_idx + n]
        seg_entries.append({"index": i, "text": s["text"], "start_s": round(float(seg_start), 3),
                            "end_s": round(float(seg_end), 3), "dur_s": round(float(seg_dur), 3),
                            "gap_after": s["gap"]})
        seg_start = seg_end + s["gap"]
        char_idx += n

    # 4) 组装最终逐字列表（绝对时间来自 whisper，段归属按段文字切分）
    chars = []
    pos = 0
    for s in segs:
        n = len([c for c in s["text"] if c not in PUNCT])
        for j in range(n):
            c, cs, ce = chars_raw[pos + j]
            chars.append({"char": c, "seg": s, "text": s["text"],
                          "start_s": round(float(cs), 3), "end_s": round(float(ce), 3)})
        pos += n

    # 5) 音频事实 + 检查
    audio_dur = wav_duration(full_wav)
    max_end = max((c["end_s"] for c in chars), default=0.0)
    oob = [c for c in chars if c["end_s"] > audio_dur]
    check = {
        "audio_sha256": sha256(full_wav),
        "audio_duration_s": round(float(audio_dur), 3),
        "timeline_last_end_s": round(float(max_end), 3),
        "out_of_bounds_chars": len(oob),
        "out_of_bounds_ok": bool(len(oob) == 0 and float(max_end) <= float(audio_dur)),
    }

    out = {"total_s": round(float(audio_dur), 3), "segments": seg_entries, "chars": chars, "check": check}
    json.dump(out, open(os.path.join(args.dir, "timeline_chars.json"), "w"), ensure_ascii=False, indent=2)
    print(f"逐字时间轴：{len(chars)} 字 / {len(seg_entries)} 段 / 音频 {audio_dur:.3f}s / "
          f"末字结束 {max_end:.3f}s / 越界 {len(oob)} 字 / sha256 {check['audio_sha256'][:16]}…")


if __name__ == "__main__":
    main()
