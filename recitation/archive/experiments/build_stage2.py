"""Stage master v2: designed loudness arc + room tone + three inhales (起句、颈联、尾联前)."""
import subprocess, wave
from pathlib import Path

import numpy as np
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v9'
OUT = ROOT / 'out' / 'qiuye_stage2'
OUT.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'
SR = 24000

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
TEMPO = 0.68
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
GAP_SCALE = 2.38
HEAD_S = 2.5
TARGET_DB = [-22.8, -24.6, -20.6, -23.2, -25.6, -24.2, -21.9, -26.0]
ROOM_TONE_DB = -58.0
PEAK_DB = -2.0
BREATH_BEFORE = [0, 4, 6]          # 起句、经年、欲寄
BREATH_LEVEL_DB = -33.0
BREATH_LEAD_S = 0.55               # 吸气峰值距下一句开头约 0.55 s


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def make_breath(seed=3):
    """Band-limited noise with an inhale envelope: slow rise, quick release."""
    n = int(0.55 * SR)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    # 400 Hz 高通 + 4 kHz 低通，模拟口腔/鼻腔的气流噪声
    mask = 1 / (1 + (freqs / 400.0) ** -4) * 1 / (1 + (freqs / 4000.0) ** 4)
    air = np.fft.irfft(spec * mask, n)
    t = np.linspace(0, 1, n)
    env = np.clip(t / 0.55, 0, 1) ** 1.6 * np.clip((1 - t) / 0.18, 0, 1) ** 0.8
    b = (air * env).astype(np.float32)
    return b / (np.max(np.abs(b)) + 1e-9)


def main():
    segs, gains = [], []
    for i in range(8):
        dst = OUT / f'{i}.wav'
        subprocess.run([FF, '-y', '-i', str(SRC / f'{i}.wav'), '-filter:a', f'atempo={TEMPO}',
                        '-ar', str(SR), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True)
        w, sr = torchaudio.load(str(dst))
        y = w.mean(0).numpy().astype(np.float32)
        g = TARGET_DB[i] - rms_db(y[y != 0])
        segs.append(y * (10 ** (g / 20)))

    parts = [np.zeros(int(HEAD_S * SR), dtype=np.float32)]
    for i, y in enumerate(segs):
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] * GAP_SCALE / 1000 * SR), dtype=np.float32))
    full = np.concatenate(parts)

    # 房间底噪
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(len(full)).astype(np.float32)
    noise = np.convolve(noise, np.ones(48, dtype=np.float32) / 48.0, mode='same').astype(np.float32)
    noise *= 10 ** (ROOM_TONE_DB / 20) / (np.sqrt(np.mean(noise ** 2)) + 1e-12)
    full = full + noise

    # 计算每句起点，安插吸气
    onsets, t = [], HEAD_S
    for i, y in enumerate(segs):
        onsets.append(t)
        t += len(y) / SR + GAPS[i] * GAP_SCALE / 1000

    breath = make_breath()
    breath = breath * (10 ** (BREATH_LEVEL_DB / 20))
    for idx in BREATH_BEFORE:
        start = int((onsets[idx] - BREATH_LEAD_S) * SR)
        if start < 0:
            continue
        seg = full[start:start + len(breath)]
        full[start:start + len(breath)] = seg + breath[:len(seg)]
        print(f'inhale before line {idx + 1} at {onsets[idx]:.2f}s')

    peak = np.max(np.abs(full))
    full *= 10 ** (PEAK_DB / 20) / peak
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'stage2_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print('total', round(len(full) / SR, 2), 's')


if __name__ == '__main__':
    main()



