import sys
"""Stage master with configurable inhale level (or none), same arc and room tone."""
import argparse
import subprocess, wave
from pathlib import Path

import numpy as np
import torchaudio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

ROOT = paths.WORK
SRC = paths.WORK / 'lines_v9'
if not SRC.is_dir():
    SRC = paths.ROOT / 'assets' / 'line_takes' / 'qiuye_v9'
FF = paths.FFMPEG
SR = 24000

CONFIG = paths.poem_config()
LINES = CONFIG['lines']
TEMPO = CONFIG['tempo']
GAPS = CONFIG['gap_ms']
GAP_SCALE = CONFIG['gap_scale']
HEAD_S = CONFIG['head_silence_s']
TARGET_DB = CONFIG['target_db']
ROOM_TONE_DB = CONFIG['room_tone_db']
PEAK_DB = CONFIG['peak_db']


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def make_breath(seed=3):
    n = int(0.55 * SR)
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR) + 1e-9
    mask = 1 / (1 + (f / 250.0) ** -4) * 1 / (1 + (f / 2500.0) ** 4)
    air = np.fft.irfft(spec * mask, n)
    t = np.linspace(0, 1, n)
    env = np.clip(t / 0.55, 0, 1) ** 1.6 * np.clip((1 - t) / 0.18, 0, 1) ** 0.8
    b = (air * env).astype(np.float32)
    return b / (np.max(np.abs(b)) + 1e-9)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--breath-db', type=float, default=-52.0, help='inhale peak level')
    ap.add_argument('--no-breath', action='store_true')
    ap.add_argument('--out', default='qiuye_stage3')
    a = ap.parse_args()

    out = ROOT / 'out' / a.out
    out.mkdir(parents=True, exist_ok=True)

    segs = []
    for i in range(len(LINES)):
        dst = out / f'{i}.wav'
        subprocess.run([FF, '-y', '-i', str(SRC / f'{i}.wav'), '-filter:a', f'atempo={TEMPO}',
                        '-ar', str(SR), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True,check=True)
        w, sr = torchaudio.load(str(dst))
        y = w.mean(0).numpy().astype(np.float32)
        segs.append(y * (10 ** ((TARGET_DB[i] - rms_db(y[y != 0])) / 20)))

    parts = [np.zeros(int(HEAD_S * SR), dtype=np.float32)]
    for i, y in enumerate(segs):
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] * GAP_SCALE / 1000 * SR), dtype=np.float32))
    full = np.concatenate(parts)

    rng = np.random.default_rng(7)
    noise = rng.standard_normal(len(full)).astype(np.float32)
    noise = np.convolve(noise, np.ones(48, dtype=np.float32) / 48.0, mode='same').astype(np.float32)
    noise *= 10 ** (ROOM_TONE_DB / 20) / (np.sqrt(np.mean(noise ** 2)) + 1e-12)
    full = full + noise

    onsets, t = [], HEAD_S
    for i, y in enumerate(segs):
        onsets.append(t)
        t += len(y) / SR + GAPS[i] * GAP_SCALE / 1000

    if not a.no_breath:
        breath = make_breath() * (10 ** (a.breath_db / 20))
        for idx in (0, 4, 6):
            start = int((onsets[idx] - 0.55) * SR)
            if start < 0:
                continue
            seg = full[start:start + len(breath)]
            full[start:start + len(breath)] = seg + breath[:len(seg)]

    full *= 10 ** (PEAK_DB / 20) / np.max(np.abs(full))
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(out / 'master_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())

    # 复核：吸气段电平 vs 语音
    for idx in (0, 4, 6):
        seg = full[int((onsets[idx] - 0.7) * SR):int(onsets[idx] * SR)]
        print(f'inhale before line {idx + 1}: {rms_db(seg):.1f} dB')
    print('speech ~', round(float(rms_db(full[int(onsets[0] * SR):int((onsets[0] + 3) * SR)])), 1))
    print('total', round(len(full) / SR, 2))


if __name__ == '__main__':
    main()
