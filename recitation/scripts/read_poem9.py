"""v9: best-of-N per line — reject takes where the model breathes inside a word.

Criterion: no internal silence longer than MAX_GAP_MS (leading/trailing ignored),
duration within [MIN_S, MAX_S].  Keeps the winning seed per line so the run is reproducible.
"""
import json
import subprocess
import sys, wave
from pathlib import Path

import numpy as np
import torch
import torchaudio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

ROOT = paths.WORK
sys.path.insert(0, str(paths.ROOT / 'stubs'))
sys.path.insert(0, str(paths.COSYVOICE_DIR))
sys.path.insert(0, str(paths.COSYVOICE_DIR / 'third_party' / 'Matcha-TTS'))

from cosyvoice.cli.cosyvoice import AutoModel

MODEL = str(paths.MODEL_DIR)
PROMPT = str(paths.PROMPT)
OUT = ROOT / 'lines_v9'
OUT.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
INSTRUCT = '低沉、克制，像深夜独坐时低声自语'
TARGET = [3.00, 3.05, 2.65, 2.95, 3.35, 2.95, 2.60, 3.25]
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
SEEDS = [1234, 7, 99, 2024, 5555, 42]
MAX_GAP_MS, MIN_S, MAX_S = 160, 2.0, 4.2
FADE_MS, HEAD_MS, TAIL_MS = 15, 35, 100


def trim(x, sr):
    peak = float(np.max(np.abs(x)))
    idx = np.where(np.abs(x) > max(0.012, peak * 0.03))[0]
    if not len(idx):
        return x
    return x[max(0, idx[0] - int(HEAD_MS / 1000 * sr)):min(len(x), idx[-1] + int(TAIL_MS / 1000 * sr))]


def fade(x, sr):
    n = int(FADE_MS / 1000 * sr)
    r = np.linspace(0, 1, n, dtype=np.float32)
    y = x.copy(); y[:n] *= r; y[-n:] *= r[::-1]
    return y


def internal_gaps(x, sr, thr_db=-38.0, min_ms=110):
    n = int(0.015 * sr)
    f = x[:len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
    runs, st = [], None
    for i, s in enumerate(db < thr_db):
        if s and st is None:
            st = i
        elif not s and st is not None:
            if (i - st) * n / sr >= min_ms / 1000:
                runs.append((st * n, i * n))
            st = None
    edge = int(0.15 * sr)
    return [(a, b) for a, b in runs if a > edge and b < len(x) - edge]


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    parts = [np.zeros(int(0.4 * sr), dtype=np.float32)]
    rows = []
    for i, text in enumerate(LINES):
        best, best_score, chosen = None, 1e9, None
        for seed in SEEDS:
            torch.manual_seed(seed)
            np.random.seed(seed)
            chunks = [j['tts_speech'] for j in model.inference_instruct2(
                text, INSTRUCT + '<|endofprompt|>', PROMPT, stream=False, speed=1.0)]
            wav = trim(torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32), sr)
            dur = len(wav) / sr
            g = internal_gaps(wav, sr)
            longest = max([(b - a) / sr for a, b in g], default=0.0)
            ok = longest * 1000 <= MAX_GAP_MS and MIN_S <= dur <= MAX_S
            score = longest + (0 if MIN_S <= dur <= MAX_S else 1)
            print(f'  line{i} seed={seed} dur={dur:.2f} gaps={len(g)} longest={longest:.2f} {"OK" if ok else ""}', flush=True)
            if ok:
                best, best_score, chosen = wav, score, seed
                break
            if score < best_score:
                best, best_score, chosen = wav, score, seed
        wav = fade(best, sr)
        torchaudio.save(str(OUT / f'{i}_raw.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        cur = len(wav) / sr
        tempo = cur / TARGET[i]
        dst = OUT / f'{i}.wav'
        if abs(tempo - 1.0) > 0.10:
            tempo = max(0.82, min(1.2, tempo))
            subprocess.run([FF, '-y', '-i', str(OUT / f'{i}_raw.wav'), '-filter:a', f'atempo={tempo:.3f}',
                            '-ar', str(sr), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True, check=True)
        else:
            tempo = 1.0
            subprocess.run([FF, '-y', '-i', str(OUT / f'{i}_raw.wav'), '-ar', str(sr), '-ac', '1',
                            '-c:a', 'pcm_s16le', str(dst)], capture_output=True, check=True)
        y, _ = torchaudio.load(str(dst))
        y = y.mean(0).numpy().astype(np.float32)
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] / 1000 * sr), dtype=np.float32))
        rows.append({'line': text, 'seed': chosen, 'raw_s': round(cur, 2),
                     'tempo': round(tempo, 2), 'final_s': round(len(y) / sr, 2)})

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    (OUT / 'table.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(rows, ensure_ascii=False))
    print('TOTAL', round(len(full) / sr, 2))


if __name__ == '__main__':
    main()
