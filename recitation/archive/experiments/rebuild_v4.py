"""Re-trim the eight line takes with a relative threshold, fade, and stitch with designed gaps."""
import wave
from pathlib import Path

import numpy as np
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'out' / 'qiuye_v4'
SR = 24000
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
HEAD_MS, TAIL_MS, FADE_MS = 35, 110, 15


def read(p):
    wav, sr = torchaudio.load(str(p))
    assert sr == SR and wav.shape[0] == 1, (sr, wav.shape)
    return wav.squeeze(0).numpy().astype(np.float32)


def trim(x):
    peak = float(np.max(np.abs(x)))
    thr = max(0.012, peak * 0.03)
    idx = np.where(np.abs(x) > thr)[0]
    if not len(idx):
        return x
    a = max(0, idx[0] - int(HEAD_MS / 1000 * SR))
    b = min(len(x), idx[-1] + int(TAIL_MS / 1000 * SR))
    return x[a:b]


def fade(x):
    n = int(FADE_MS / 1000 * SR)
    ramp = np.linspace(0, 1, n, dtype=np.float32)
    y = x.copy()
    y[:n] *= ramp
    y[-n:] *= ramp[::-1]
    return y


parts = [np.zeros(int(0.4 * SR), dtype=np.float32)]
durs = []
for i in range(8):
    x = fade(trim(read(SRC / f'{i}.wav')))
    durs.append(round(len(x) / SR, 2))
    parts.append(x)
    parts.append(np.zeros(int(GAPS[i] / 1000 * SR), dtype=np.float32))

full = np.concatenate(parts)
pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
with wave.open(str(SRC / 'full_fixed.wav'), 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print('line durations', durs)
print('total', round(len(full) / SR, 2), 's')
