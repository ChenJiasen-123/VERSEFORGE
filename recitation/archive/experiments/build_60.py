"""Two ways to reach ~60 s from the v9 takes: uniform stretch vs moderate stretch + longer breaths."""
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v9'
OUT = ROOT / 'out' / 'qiuye_60'
OUT.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'
SR = 24000
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]


def stretch(src, dst, tempo):
    subprocess.run([FF, '-y', '-i', str(src), '-filter:a', f'atempo={tempo}',
                    '-ar', str(SR), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True)


def build(tag, tempo, gap_factor):
    parts = [np.zeros(int(0.45 * SR), dtype=np.float32)]
    for i in range(8):
        s = OUT / f'{tag}_{i}.wav'
        stretch(SRC / f'{i}.wav', s, tempo)
        w, sr = torchaudio.load(str(s))
        parts.append(w.mean(0).numpy().astype(np.float32))
        parts.append(np.zeros(int(GAPS[i] * gap_factor / 1000 * SR), dtype=np.float32))
    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / f'{tag}.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(tag, 'tempo', tempo, 'gap_factor', gap_factor, 'total', round(len(full) / SR, 2))


build('B_speech068', 0.68, 2.38)
