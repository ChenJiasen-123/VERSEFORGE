#!/usr/bin/env python3
"""朗读接口：读 JSON 请求 -> 生成音频 -> 返回音频路径。

用法（供其他 agent 调用）：
  1) 传 JSON 文件：
     python recitation.py --request req.json
  2) 直接传 JSON 字符串：
     python recitation.py --request-json '{"voice":"dongqing","text":"竹杖点阶/声未停，//..."}'
  3) 从 stdin 读 JSON：
     echo '{...}' | python recitation.py

输出：stdout 打印结果 JSON，含 audio / out / 时长 / 实际参数。
音频保存到 --out-dir（默认 work/requests/<时间戳>/）。
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

import numpy as np
import jieba

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS")
from indextts.infer_v2_5 import IndexTTS2

REFS = "/home/cwadmin/verseforge-gpu/recitation/references"
PRESETS = {
    "xiamu": {
        "model_dir": os.path.join(ROOT, "epoch_model_e1"),
        "spk": os.path.join(REFS, "speaker-low.wav"),
        "emo": os.path.join(REFS, "expression-opening.wav"),
        "df": 1.65,
        "pitch_semitones": 0.0,   # 夏木不变
        "gain": 0.75,
    },
    "dongqing": {
        "model_dir": "/home/cwadmin/verseforge-gpu/recitation/models/IndexTTS-2.5",
        "spk": os.path.join(ROOT, "voices/dongqing/reference.wav"),
        "emo": os.path.join(REFS, "expression-turn.wav"),
        "df": 1.4,
        "pitch_semitones": 2.0,   # 董卿默认 +2 半音（更轻快，重采样法）
        "peak_target": 0.99,       # 峰值到最大
    },
}
EMO_REF = {
    "opening": os.path.join(REFS, "expression-opening.wav"),
    "development": os.path.join(REFS, "expression-development.wav"),
    "turn": os.path.join(REFS, "expression-turn.wav"),
    "closing": os.path.join(REFS, "expression-closing.wav"),
}
EMOTION_MAP = {"力量": "turn", "温柔": "opening", "舒缓": "closing", "明朗": "development", "轻快": "development", "自定": "self"}
# 轻快 = 快语速 + 最小句间空白（不是平均语速，而是减少停顿）
LIGHT_EMOTIONS = {"轻快", "明朗"}
SPEED_MAP = {"慢": 1.9, "中": 1.65, "快": 1.4}
PUNCT = "，。！？；：、,.!?;:"


def segment_text(text, light=False):
    """断句：优先用 / 标记；若无 / 则用 jieba 分词按词边界切（不拆词）。
    light=True 时句间停顿更小（轻快：最小空白）。"""
    MARK_GAP = {"/": 0.0, "//": (0.06 if light else 0.18), "///": (0.15 if light else 0.35)}
    if "/" not in text:
        return segment_auto(text, light)
    segs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            if segs:
                segs[-1] = (segs[-1][0], 0.35 if not light else 0.15)
            continue
        parts = re.split(r"(///|//|/)", line)
        cur = ""
        for p in parts:
            if p in MARK_GAP:
                if cur.strip():
                    segs.append((cur.strip(), MARK_GAP[p]))
                elif segs:
                    segs[-1] = (segs[-1][0], MARK_GAP[p])
                cur = ""
            else:
                cur += p
        if cur.strip():
            segs.append((cur.strip(), 0.0))
    return segs


def segment_auto(text, light=False, max_chars=15):
    """无 / 标记时：用 jieba 分词，按词边界 + 标点切，不拆词。"""
    gap = 0.06 if light else 0.18
    segs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        words = []
        for w in jieba.cut(line):
            if w.isspace():
                continue
            words.append(w)
            # 遇到标点或达到最大长度就切成一段（标点保留在段内）
            if w in PUNCT or len("".join(words)) >= max_chars:
                segs.append(("".join(words), gap))
                words = []
        if words:
            segs.append(("".join(words), gap))
    return segs


def trim_tail(y, sr, keep_ms=60):
    frame = int(sr * 0.02)
    nf = len(y) // frame
    rms = np.sqrt(np.mean(y[: nf * frame].reshape(nf, frame) ** 2, axis=1))
    thr = 10 ** (-50 / 20)
    idx = np.where(rms > thr)[0]
    if len(idx) == 0:
        return y
    end = int((idx[-1] + 1) * frame) + int(sr * keep_ms / 1000)
    return y[: min(len(y), end)]


def boundary_fade(y, sr, fade_ms=20, thresh_db=-55):
    frame = int(sr * 0.02)
    nf = len(y) // frame
    rms = np.sqrt(np.mean(y[: nf * frame].reshape(nf, frame) ** 2, axis=1))
    thr = 10 ** (thresh_db / 20)
    idx = np.where(rms > thr)[0]
    if len(idx) == 0:
        return y
    end = int((idx[-1] + 1) * frame)
    n = int(sr * fade_ms / 1000)
    start = max(0, end - n)
    if end - start > 1:
        t = np.linspace(0, np.pi, end - start)
        y[start:end] *= 0.5 * (1 + np.cos(t))
    return y


def generate(req, outdir):
    import librosa
    import soundfile as sf
    import torch

    voice = req.get("voice", "xiamu")
    if voice not in PRESETS:
        raise ValueError(f"voice 必须是 {list(PRESETS)}，收到 {voice}")
    preset = PRESETS[voice]

    ov = req.get("overrides", {}) or {}
    spk = ov.get("spk_audio_prompt") or preset["spk"]
    emo_key = EMOTION_MAP.get(req.get("emotion"), "self")
    emo = ov.get("emo_audio_prompt") or (EMO_REF.get(emo_key) if emo_key in EMO_REF else spk)
    emo_alpha = float(ov.get("emo_alpha", 0.8))
    df = ov.get("duration_factor") or SPEED_MAP.get(req.get("speed"), preset["df"])
    fade_ms = int(ov.get("boundary_fade_ms", 20))
    pitch_st = float(ov.get("pitch_semitones", preset.get("pitch_semitones", 0.0)))
    peak_target = ov.get("peak_target", preset.get("peak_target"))
    gain = float(ov.get("gain", preset.get("gain", 0.75)))

    # 分段：segments 覆盖优先，否则按 / 标记或自动分词
    light = req.get("emotion") in LIGHT_EMOTIONS
    if ov.get("segments"):
        segs = [(s["text"], float(s.get("gap", 0.0))) for s in ov["segments"]]
    else:
        segs = segment_text(req["text"], light=light)

    tts = IndexTTS2(cfg_path=os.path.join(preset["model_dir"], "config.yaml"),
                    model_dir=preset["model_dir"], device="cuda:0", use_bf16=False,
                    use_cuda_kernel=False, use_deepspeed=False, use_accel=False,
                    use_torch_compile=False, use_qwen_emo=False)
    seg_paths = []
    for i, (seg, _) in enumerate(segs):
        raw = os.path.join(outdir, f"seg{i:02d}.wav")
        tts.infer(spk_audio_prompt=spk, emo_audio_prompt=emo, emo_alpha=emo_alpha, text=seg,
                  lang="ZH", output_path=raw, text_normalization=False,
                  duration_factor=df, max_mel_tokens=450)
        seg_paths.append((raw, segs[i][1]))
    del tts
    torch.cuda.empty_cache()

    parts = []
    sr = 22050
    for j, (p, gap) in enumerate(seg_paths):
        y, _ = librosa.load(p, sr=sr)
        y = trim_tail(y, sr)
        y = boundary_fade(y, sr, fade_ms)
        parts.append(y)
        if j < len(seg_paths) - 1:
            parts.append(np.zeros(int(sr * gap), dtype=np.float32))
    full = np.concatenate(parts)
    sf.write(os.path.join(outdir, "full.wav"), full, sr)
    out = full
    if pitch_st:
        f = 2 ** (pitch_st / 12)
        out = librosa.resample(out, orig_sr=sr, target_sr=sr / f)  # 重采样法升调，无机械感
    if peak_target is not None:
        m = float(np.max(np.abs(out)))
        if m > 1e-6:
            out = out * (float(peak_target) / m)
    else:
        out = out * gain
    sf.write(os.path.join(outdir, "full_out.wav"), out, sr)
    # 保存 manifest（含每段文字与停顿，供时间轴/复现用）
    json.dump({"voice": voice, "text": req.get("text"),
               "segments": [{"text": s, "gap": g} for s, g in segs],
               "params": {"emo": emo, "emo_alpha": emo_alpha, "duration_factor": df}},
              open(os.path.join(outdir, "manifest.json"), "w"), ensure_ascii=False, indent=2)
    return {"audio": os.path.join(outdir, "full.wav"),
            "out": os.path.join(outdir, "full_out.wav"),
            "duration_s": round(len(out) / sr, 1),
            "params": {"voice": voice, "spk": spk, "emo": emo, "emo_alpha": emo_alpha,
                       "duration_factor": df, "pitch_semitones": pitch_st,
                       "peak_target": peak_target, "gain": gain}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", help="JSON 请求文件")
    ap.add_argument("--request-json", help="JSON 请求字符串")
    ap.add_argument("--out-dir", help="输出目录（默认 work/requests/<时间戳>）")
    args = ap.parse_args()

    if args.request:
        req = json.load(open(args.request, encoding="utf-8"))
    elif args.request_json:
        req = json.loads(args.request_json)
    else:
        req = json.load(sys.stdin)

    outdir = args.out_dir or os.path.join(ROOT, "work", "requests", datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(outdir, exist_ok=True)

    result = generate(req, outdir)
    result["out_dir"] = outdir
    result["segments"] = [s[0] for s in (req["overrides"]["segments"] if req.get("overrides", {}).get("segments")
                                         else segment_text(req["text"]))]
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
