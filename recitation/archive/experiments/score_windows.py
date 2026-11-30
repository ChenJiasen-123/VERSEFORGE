"""Score candidate prompt windows by transcription + background floor."""
import wave, subprocess
import numpy as np
import whisper

ROOT = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts'
SRC = rf'{ROOT}\ref\source16k.wav'
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'

model = whisper.load_model('tiny', download_root=rf'{ROOT}\cache\whisper')
with wave.open(SRC, 'rb') as w:
    sr = w.getframerate()

def stats(x):
    n = int(0.02 * sr)
    f = x[:len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
    return round(float(np.percentile(db, 90) - np.percentile(db, 10)), 1), round(float(np.mean(db > np.percentile(db, 90) - 18)), 2)

for start in [16, 24, 32, 118, 150, 200, 240, 300, 360, 420, 495]:
    out = rf'{ROOT}\ref\c_{start}.wav'
    subprocess.run([FF, '-y', '-ss', str(start), '-t', '8', '-i', SRC, '-ar', '16000', '-ac', '1', out],
                   capture_output=True)
    with wave.open(out, 'rb') as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    dyn, ratio = stats(x)
    text = model.transcribe(out, language='zh', fp16=False)['text'].strip()
    print(f'{start:4d}  dyn={dyn:5.1f}  speech={ratio:.2f}  {text}', flush=True)
