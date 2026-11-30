"""Rebuild the continuous v3 take into a designed recitation.

Uses the single-pass audio (stable timbre, natural prosody), cuts it at its own breath
points, gently time-stretches each line to the designed pace, then re-stitches with
hierarchical pauses. Pitch is preserved (ffmpeg atempo), so the voice never changes.
"""
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import torch
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v3' / 'raw.wav'
WORK = ROOT / 'out' / 'qiuye_v6'
WORK.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
TARGET = [3.05, 2.95, 2.75, 2.90, 3.30, 2.95, 2.55, 3.40]   # 每句目标语音时长（秒）
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]      # 句后停顿（毫秒）
FADE_MS = 15


def read(p):
    w, sr = torchaudio.load(str(p))
    return w.mean(0).numpy().astype(np.float32), sr


def silences(x, sr, thr_db=-36.0, min_ms=200):
    n = int(0.02 * sr)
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
    if start is not None:
        runs.append((start * n, len(x)))
    return runs


def fade(x, sr):
    n = int(FADE_MS / 1000 * sr)
    r = np.linspace(0, 1, n, dtype=np.float32)
    y = x.copy()
    y[:n] *= r
    y[-n:] *= r[::-1]
    return y


def main():
    x, sr = read(SRC)
    runs = silences(x, sr)
    # 取最长 7 段静音作为换气点，用其中点切分
    idx = sorted(sorted(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0], reverse=True)[:7])
    cuts = [int((runs[i][0] + runs[i][1]) / 2) for i in idx]
    bounds = [0] + cuts + [len(x)]
    segs = [x[bounds[k]:bounds[k + 1]] for k in range(8)]

    parts = [np.zeros(int(0.4 * sr), dtype=np.float32)]
    table = []
    for k, seg in enumerate(segs):
        src = WORK / f'seg{k}.wav'
        torchaudio.save(str(src), torch.from_numpy(seg).unsqueeze(0), sr)
        cur = len(seg) / sr
        tempo = max(0.75, min(1.35, cur / TARGET[k]))
        dst = WORK / f'seg{k}_t.wav'
        if abs(tempo - 1.0) > 0.02:
            subprocess.run([FF, '-y', '-i', str(src), '-filter:a', f'atempo={tempo:.3f}',
                            '-ar', str(sr), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)],
                           capture_output=True)
        else:
            subprocess.run([FF, '-y', '-i', str(src), '-ar', str(sr), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)],
                           capture_output=True)
        y, _ = read(dst)
        y = fade(y, sr)
        parts.append(y)
        parts.append(np.zeros(int(GAPS[k] / 1000 * sr), dtype=np.float32))
        table.append({'line': LINES[k], 'raw_s': round(cur, 2), 'tempo': round(tempo, 2),
                      'final_s': round(len(y) / sr, 2), 'gap_ms': GAPS[k]})

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(WORK / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(json.dumps(table, ensure_ascii=False, indent=1))
    print('TOTAL', round(len(full) / sr, 2))


if __name__ == '__main__':
    main()
