"""字符级 CTC 强制对齐时间轴（v3，onset 式边界）。

用中文 wav2vec2 把已知文本强制对齐到 full.wav。CTC 发射呈"尖峰"（每字 1~2 帧，
峰位≈该字 onset）。因此：
- 字 start = 本字峰位；字 end = 下一字峰位（末字用中位间隔或音频尾）；
- OOV 字（词表外）若模型无独立峰，则夹在前/后峰之间插值，并标 estimated；
- 停顿用能量检测，长断句（>阈值）带 type 标识。

输出 timeline_chars.json（chars 含 seg_index/pause_after_s/estimated；pauses 含 type）。
"""
import argparse
import hashlib
import json
import os
import re
import statistics
import wave

import numpy as np
import torch
import torchaudio
from torchaudio.functional import forced_align
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

MODEL_DIR = "/home/cwadmin/verseforge-gpu/recitation/work/asr_models/wav2vec2-zh-cn"
BLANK = 0
UNK = 3
PUNCT = "，。！？；：、,.!?;:/《》〈〉【】…—~「」『』（）()“”‘’ "
ANNOTATION = re.compile(r'<([^|>\n]+)\|[^>\n]+>')


def display_text(text):
    """Drop IndexTTS <字|PINYIN> annotations but keep the displayed character."""
    return ANNOTATION.sub(r'\1', text)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def wav_duration(path):
    w = wave.open(path); d = w.getnframes() / w.getframerate(); w.close(); return d


def detect_pauses(wav, sr, frame_ms=20, thresh_db=-50, min_pause_s=0.05, long_pause_s=0.18):
    frame = int(sr * frame_ms / 1000)
    nf = len(wav) // frame
    if nf == 0:
        return []
    rms = np.sqrt(np.mean(wav[: nf * frame].reshape(nf, frame) ** 2, axis=1))
    silent = rms < 10 ** (thresh_db / 20)
    pauses = []
    i = 0
    while i < nf:
        if silent[i]:
            j = i
            while j < nf and silent[j]:
                j += 1
            dur = (j - i) * frame_ms / 1000
            if dur >= min_pause_s:
                pauses.append({"start_s": round(i * frame_ms / 1000, 3),
                               "end_s": round(j * frame_ms / 1000, 3),
                               "dur_s": round(dur, 3),
                               "type": "长断句" if dur >= long_pause_s else "短停"})
            i = j
        else:
            i += 1
    return pauses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--long-pause-s", type=float, default=0.18)
    args = ap.parse_args()
    d = args.dir

    manifest = json.load(open(os.path.join(d, "manifest.json")))
    segs = manifest["segments"]
    full_text = "".join(display_text(s["text"]) for s in segs)
    full_wav = os.path.join(d, "full_out.wav")  # 对齐最终交付音频

    # 1) 模型 + 音频（16k）
    proc = Wav2Vec2Processor.from_pretrained(MODEL_DIR)
    model = Wav2Vec2ForCTC.from_pretrained(MODEL_DIR).eval()
    wav, sr = torchaudio.load(full_wav)
    wav = wav.mean(dim=0, keepdim=True)
    if sr != 16000:
        wav = torchaudio.functional.resample(wav, sr, 16000)
    sr16 = 16000

    # 2) 逐字 token（只保留字母/数字；标点不参与对齐，OOV → None）
    char_list = [(c, (lambda t: None if t == UNK else t)
                  (proc.tokenizer.convert_tokens_to_ids(c)))
                 for c in full_text if c.isalnum()]
    in_vocab = [(c, t) for c, t in char_list if t is not None]
    targets = torch.tensor([[t for _, t in in_vocab]], dtype=torch.long)

    # 3) CTC 强制对齐
    with torch.no_grad():
        logits = model(wav).logits
    log_probs = torch.log_softmax(logits, dim=-1)
    T = logits.shape[1]
    align, _ = forced_align(log_probs, targets,
                            torch.tensor([T]), torch.tensor([len(in_vocab)]), blank=BLANK)
    align = align[0].tolist()
    stride = round(wav.shape[1] / T)

    # 4) 非 blank 连续段（峰）
    runs = []
    cur, s = None, None
    for f, lab in enumerate(align):
        if lab != BLANK:
            if cur is None:
                cur, s = lab, f
            elif lab == cur:
                continue
            else:
                runs.append((cur, s, f - 1)); cur, s = lab, f
        else:
            if cur is not None:
                runs.append((cur, s, f - 1)); cur, s = None, None
    if cur is not None:
        runs.append((cur, s, len(align) - 1))

    # 5) in-vocab 字精确匹配峰；额外峰归 OOV
    assign = [None] * len(char_list)
    ri = 0
    for ci, (ch, tok) in enumerate(char_list):
        if tok is None:
            continue
        while ri < len(runs) and runs[ri][0] != tok:
            ri += 1
        if ri < len(runs):
            assign[ci] = ri
            ri += 1
    extra = [k for k in range(len(runs)) if k not in assign]
    oov_idx = [ci for ci, (c, t) in enumerate(char_list) if t is None]
    for oi, ci in enumerate(oov_idx):
        if oi < len(extra):
            assign[ci] = extra[oi]

    # 6) onset（峰起点 / 额外峰起点）
    onsets = [None] * len(char_list)
    for ci in range(len(char_list)):
        if assign[ci] is not None:
            onsets[ci] = runs[assign[ci]][1] * stride / sr16
    # OOV 无峰 → 夹在前/后 onset 之间插值
    i = 0
    while i < len(onsets):
        if onsets[i] is None:
            j = i
            while j < len(onsets) and onsets[j] is None:
                j += 1
            prev = onsets[i - 1] if i > 0 and onsets[i - 1] is not None else 0.0
            nxt = onsets[j] if j < len(onsets) and onsets[j] is not None else prev + 0.4
            n = j - i
            for k in range(n):
                onsets[i + k] = prev + (nxt - prev) * (k + 1) / (n + 1)
            i = j
        else:
            i += 1

    # 7) 边界：end = 下一字 onset；末字用中位间隔
    diffs = [onsets[k + 1] - onsets[k] for k in range(len(onsets) - 1) if onsets[k + 1] > onsets[k]]
    med = statistics.median(diffs) if diffs else 0.4
    audio_dur = wav_duration(full_wav)
    audio_dur_rounded = round(audio_dur, 3)
    chars = []
    for ci, (ch, tok) in enumerate(char_list):
        s0 = onsets[ci]
        e0 = onsets[ci + 1] if ci + 1 < len(onsets) else s0 + med
        chars.append({"char": ch, "start_s": min(round(s0, 3), audio_dur_rounded),
                      "end_s": min(round(e0, 3), audio_dur_rounded),
                      "estimated": tok is None})

    # 8) 段归属
    pos = 0
    seg_entries = []
    for si, s in enumerate(segs):
        n = len([c for c in display_text(s["text"]) if c.isalnum()])
        sub = chars[pos: pos + n]
        s0 = sub[0]["start_s"] if sub else None
        s1 = sub[-1]["end_s"] if sub else None
        seg_entries.append({"index": si, "text": s["text"],
                            "start_s": round(s0, 3) if s0 is not None else None,
                            "end_s": round(s1, 3) if s1 is not None else None,
                            "gap_after": s["gap"]})
        for c in sub:
            c["seg_index"] = si
            c["text"] = s["text"]
        pos += n

    # 9) 停顿 + 每字后停顿
    y = wav[0].numpy()
    pauses = detect_pauses(y, sr16, long_pause_s=args.long_pause_s)
    for c in chars:
        p = next((pp for pp in pauses if pp["start_s"] >= c["end_s"] - 0.02), None)
        c["pause_after_s"] = round(p["dur_s"], 3) if p else 0.0

    # 10) 检查
    max_end = max((c["end_s"] for c in chars), default=0.0)
    oob = [c for c in chars if c["end_s"] > audio_dur_rounded]
    n_est = sum(1 for c in chars if c["estimated"])
    check = {"audio_sha256": sha256(full_wav), "audio_duration_s": audio_dur_rounded,
             "timeline_last_end_s": round(float(max_end), 3), "out_of_bounds_chars": len(oob),
             "out_of_bounds_ok": bool(len(oob) == 0 and float(max_end) <= audio_dur_rounded),
             "long_pauses": len([p for p in pauses if p["type"] == "长断句"]),
             "estimated_chars": n_est}

    out = {"total_s": round(audio_dur, 3), "segments": seg_entries, "chars": chars,
           "pauses": pauses, "check": check}
    json.dump(out, open(os.path.join(d, "timeline_chars.json"), "w"), ensure_ascii=False, indent=2)
    print(f"逐字时间轴(CTC)：{len(chars)} 字（估计 {n_est}）/ {len(seg_entries)} 段 / "
          f"停顿 {len(pauses)} 处（长断句 {check['long_pauses']}）/ 越界 {len(oob)} 字 / "
          f"sha256 {check['audio_sha256'][:16]}…")


if __name__ == "__main__":
    main()
