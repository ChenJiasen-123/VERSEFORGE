"""Stage-readiness audit: per-line loudness, pitch, gap lengths, noise floor, tail."""
import json
import numpy as np
import torchaudio

P = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\out\qiuye_60\final_24k.wav'
LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']

x, sr = torchaudio.load(P)
x = x.mean(0).numpy()
dur = len(x) / sr

# 用 1.5 s 以上的静音切分（句间停顿都在 2 s 以上）
n = int(0.02 * sr)
f = x[:len(x) // n * n].reshape(-1, n)
db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
sil = db < -45
runs, st = [], None
for i, s in enumerate(sil):
    if s and st is None:
        st = i
    elif not s and st is not None:
        runs.append((st * n, i * n))
        st = None
if st is not None:
    runs.append((st * n, len(x)))
long_gaps = [(a / sr, b / sr) for a, b in runs if (b - a) / sr >= 1.5]

bounds = [0] + [int((a + b) / 2) for a, b in [(int(g[0] * sr), int(g[1] * sr)) for g in long_gaps]] + [len(x)]
segs = [x[bounds[k]:bounds[k + 1]] for k in range(len(bounds) - 1)]

rows = []
for k, seg in enumerate(segs[-8:] if len(segs) > 8 else segs):
    loud = seg[np.abs(seg) > 0.004]
    rms = 20 * np.log10(np.sqrt(np.mean(loud ** 2)) + 1e-12) if len(loud) else -99
    peak = 20 * np.log10(np.max(np.abs(seg)) + 1e-12)
    nn, h = int(0.04 * sr), int(0.01 * sr)
    f0 = []
    for i in range(0, max(1, len(seg) - nn), h):
        s2 = seg[i:i + nn] - seg[i:i + nn].mean()
        if np.sqrt(np.mean(s2 ** 2)) < 0.01:
            continue
        ac = np.correlate(s2, s2, 'full')[nn - 1:]
        lo, hi = int(sr / 400), int(sr / 70)
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] / (ac[0] + 1e-12) > 0.3:
            f0.append(sr / lag)
    rows.append({'line': LINES[k] if k < 8 else f'seg{k}',
                 'dur_s': round(len(seg) / sr, 2),
                 'rms_db': round(float(rms), 1),
                 'peak_db': round(float(peak), 1),
                 'f0_hz': int(np.median(f0)) if f0 else 0})

print('total', round(dur, 2))
print('gaps(s):', [round(b - a, 2) for a, b in long_gaps])
print('head_silence(s):', round(long_gaps[0][1] - long_gaps[0][0], 2) if long_gaps else 0)
print(json.dumps(rows, ensure_ascii=False, indent=1))

# 底噪：最静 10% 帧的电平
print('noise_floor_db:', round(float(np.percentile(db, 10)), 1))
print('tail_rms_db(last 0.5s):', round(float(20 * np.log10(np.sqrt(np.mean(x[-int(0.5 * sr):] ** 2)) + 1e-12)), 1))
