"""Performance master: designed loudness arc + room tone under the pauses.

Fixes two measured flaws of the previous master:
  1. per-line level was inverted (the most intimate lines were the loudest);
  2. gaps were digital silence (-inf dB), which sounds like the PA dropping out.
"""
import subprocess, wave
from pathlib import Path

import numpy as np
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v9'
OUT = ROOT / 'out' / 'qiuye_stage'
OUT.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'
SR = 24000

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
TEMPO = 0.68
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
GAP_SCALE = 2.38
HEAD_S, TAIL_EXTRA_S = 2.5, 0.0
# 设计电平（dBFS）：起低 → 承更沉 → 转抬头 → 合最轻
TARGET_DB = [-22.5, -23.5, -21.0, -23.0, -25.0, -24.0, -20.5, -25.5]
ROOM_TONE_DB = -58.0
PEAK_DB = -2.0


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def main():
    segs = []
    for i in range(8):
        dst = OUT / f'{i}.wav'
        subprocess.run([FF, '-y', '-i', str(SRC / f'{i}.wav'), '-filter:a', f'atempo={TEMPO}',
                        '-ar', str(SR), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True)
        w, sr = torchaudio.load(str(dst))
        y = w.mean(0).numpy().astype(np.float32)
        gain = TARGET_DB[i] - rms_db(y[y != 0]) if np.any(y != 0) else 0
        segs.append(y * (10 ** (gain / 20)))

    head = np.zeros(int(HEAD_S * SR), dtype=np.float32)
    parts = [head]
    for i, y in enumerate(segs):
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] * GAP_SCALE / 1000 * SR), dtype=np.float32))
    full = np.concatenate(parts)

    # 房间底噪：低通白噪，铺满整条（含静音段）
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(len(full)).astype(np.float32)
    kernel = np.ones(48, dtype=np.float32) / 48.0          # 48 点滑动平均 ≈ 低通
    noise = np.convolve(noise, kernel, mode='same').astype(np.float32)
    noise *= 10 ** (ROOM_TONE_DB / 20) / (np.sqrt(np.mean(noise ** 2)) + 1e-12)
    full = full + noise

    peak = np.max(np.abs(full))
    full *= 10 ** (PEAK_DB / 20) / peak
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'stage_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())

    # 复核
    t = HEAD_S
    for i, y in enumerate(segs):
        L = len(y) / SR
        seg = full[int(t * SR):int((t + L) * SR)]
        print(f'{LINES[i]} {L:.2f}s {rms_db(seg):.1f}dB')
        t += L + GAPS[i] * GAP_SCALE / 1000
    print('total', round(len(full) / SR, 2), 'peak', round(20 * np.log10(peak) + PEAK_DB, 1))


if __name__ == '__main__':
    main()
