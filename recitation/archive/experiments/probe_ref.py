import json
import subprocess
from pathlib import Path

import whisper

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
SRC = ROOT / 'ref' / 'source16k.wav'
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'

WINDOWS = [(16, 28), (40, 52), (54, 66), (118, 130), (150, 162)]
model = whisper.load_model('tiny', download_root=str(ROOT / 'cache' / 'whisper'))

rows = []
for a, b in WINDOWS:
    out = ROOT / 'ref' / f'w_{a}.wav'
    subprocess.run([FF, '-y', '-ss', str(a), '-t', str(b - a), '-i', str(SRC),
                    '-ar', '16000', '-ac', '1', str(out)], capture_output=True)
    res = model.transcribe(str(out), language='zh', fp16=False)
    rows.append({'window': [a, b], 'text': res['text'].strip()})
    print(a, b, res['text'].strip(), flush=True)

(ROOT / 'ref' / 'windows.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
