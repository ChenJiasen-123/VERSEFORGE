"""Compress the model's own intra-line breaths so a seven-character line reads as one phrase.

CosyVoice2 inserts breaths wherever its prosody model likes (e.g. after 寒 in 寒衣).
Line-internal silences longer than KEEP_MS are cut back to KEEP_MS with short fades;
line boundaries are untouched (the designed gaps come later in the stitch).
"""
import json
import sys, wave
from pathlib import Path

import numpy as np
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v7'
DST = ROOT / 'out' / 'qiuye_v8'
DST.mkdir(parents=True, exist_ok=True)

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
KEEP_MS = 90          # 行内换气保留上限
MIN_CUT_MS = 60       # 小于此值不动
EDGE_MS = 120         # 行首行尾不动
FADE_MS = 8


def read(p):
    w, sr = torchaudio.load(str(p))
    return w.mean(0).numpy().astype(np.float32), sr


def silences(x, sr, thr_db=-38.0, min_ms=110):
    n = int(0.015 * sr)
    f = x[:len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
    runs, start = [], None
    for i, s in enumerate(db < thr_db):
        if s and start is None:
            start = i
        elif not s and start is not None:
            if (i - start) * n / sr >= min_ms / 1000:
                runs.append((start * n, i * n))
            start = None
    return runs


def compress(x, sr):
    runs = silences(x, sr)
    keep = int(KEEP_MS / 1000 * sr)
    edge = int(EDGE_MS / 1000 * sr)
    fade_n = int(FADE_MS / 1000 * sr)
    removed = []
    for a, b in reversed(runs):
        if a < edge or b > len(x) - edge:
            continue
        if b - a <= keep + MIN_CUT_MS / 1000 * sr:
            continue
        cut = b - a - keep
        mid = (a + b) // 2
        s = mid - cut // 2
        e = s + cut
        y = np.concatenate([x[:s], x[e:]])
        # 接缝处短淡化，避免爆音
        if s > fade_n and s + fade_n < len(y):
            ramp = np.linspace(1, 1, fade_n, dtype=np.float32)
            y[s - fade_n:s] *= np.linspace(1, 0.6, fade_n, dtype=np.float32)
            y[s:s + fade_n] *= np.linspace(0.6, 1, fade_n, dtype=np.float32)
        x = y
        removed.append(round(cut / sr, 2))
    return x, removed


def main():
    rows = []
    parts = [np.zeros(int(0.4 * 24000), dtype=np.float32)]
    sr_out = None
    for i, name in enumerate(LINES):
        x, sr = read(SRC / f'{i}.wav')
        sr_out = sr
        y, removed = compress(x, sr)
        torchaudio.save(str(DST / f'{i}.wav'), torchaudio.load.__globals__['torch'].from_numpy(y).unsqueeze(0), sr) if False else None
        import torch
        torchaudio.save(str(DST / f'{i}.wav'), torch.from_numpy(y).unsqueeze(0), sr)
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] / 1000 * sr), dtype=np.float32))
        rows.append({'line': name, 'before_s': round(len(x) / sr, 2), 'after_s': round(len(y) / sr, 2),
                     'cut_s': removed})
        print(rows[-1], flush=True)

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(DST / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr_out)
        w.writeframes(pcm.tobytes())
    (DST / 'table.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    print('TOTAL', round(len(full) / sr_out, 2))


if __name__ == '__main__':
    main()
