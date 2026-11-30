"""Pick the cleanest 10s speech window from the source video (least background music)."""
import wave
import numpy as np
from pathlib import Path

SRC = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\ref\source16k.wav')
OUT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\ref')

with wave.open(str(SRC), 'rb') as w:
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

WIN, HOP = 12.0, 3.0
rows = []
for start in np.arange(0, len(x) / sr - WIN, HOP):
    seg = x[int(start * sr):int((start + WIN) * sr)]
    n = int(0.02 * sr)
    frames = seg[:len(seg) // n * n].reshape(-1, n)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    loud = np.percentile(db, 90)
    floor = np.percentile(db, 10)
    speech_ratio = float(np.mean(db > loud - 18))
    # spectral flatness: noise/music is more "flat" than voiced speech
    spec = np.abs(np.fft.rfft(frames * np.hanning(n), axis=1)) + 1e-12
    flat = float(np.mean(np.exp(np.mean(np.log(spec), axis=1)) / np.mean(spec, axis=1)))
    rows.append({'start': round(float(start), 1), 'dynamic_db': round(float(loud - floor), 1),
                 'speech_ratio': round(speech_ratio, 2), 'flatness': round(flat, 4)})

rows.sort(key=lambda r: (-r['dynamic_db'], r['flatness']))
for r in rows[:8]:
    print(r)

best = rows[0]['start']
with wave.open(str(OUT / 'prompt_clean.wav'), 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes(np.clip(x[int(best * sr):int((best + 10.0) * sr)] * 32767, -32768, 32767).astype(np.int16).tobytes())
print('picked', best, '->', OUT / 'prompt_clean.wav')
