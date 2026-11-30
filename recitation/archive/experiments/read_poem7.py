"""v7: one identical style instruction for every line (removes instruction-driven drift),
then gentle atempo only where a line is far from its designed length, then stitch."""
import json
import subprocess
import sys, wave
from pathlib import Path

import numpy as np
import torch
import torchaudio

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
sys.path.insert(0, str(ROOT / 'stubs'))
sys.path.insert(0, str(ROOT / 'CosyVoice'))
sys.path.insert(0, str(ROOT / 'CosyVoice' / 'third_party' / 'Matcha-TTS'))

from cosyvoice.cli.cosyvoice import AutoModel

MODEL = str(ROOT / 'models' / 'iic' / 'CosyVoice2-0___5B')
PROMPT = str(ROOT / 'out' / 'qiuye_v3' / 'prompt_line0_16k.wav')
OUT = ROOT / 'out' / 'qiuye_v7'
OUT.mkdir(parents=True, exist_ok=True)
FF = r'C:\Users\Copernicus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe'

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']
INSTRUCT = '低沉、克制，像深夜独坐时低声自语'
TARGET = [3.00, 3.10, 2.60, 3.00, 3.40, 3.00, 2.55, 3.30]
GAPS = [1200, 1400, 1050, 1500, 1600, 1350, 1250, 2000]
SEED = 1234
FADE_MS, HEAD_MS, TAIL_MS = 15, 35, 100


def read(p):
    w, sr = torchaudio.load(str(p))
    return w.mean(0).numpy().astype(np.float32), sr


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


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    parts = [np.zeros(int(0.4 * sr), dtype=np.float32)]
    rows = []
    for i, text in enumerate(LINES):
        torch.manual_seed(SEED)
        np.random.seed(SEED)
        chunks = [j['tts_speech'] for j in model.inference_instruct2(
            text, INSTRUCT + '<|endofprompt|>', PROMPT, stream=False, speed=1.0)]
        wav = torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)
        wav = trim(wav, sr)
        torchaudio.save(str(OUT / f'{i}_raw.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        cur = len(wav) / sr
        tempo = cur / TARGET[i]
        src = OUT / f'{i}_raw.wav'
        dst = OUT / f'{i}.wav'
        if abs(tempo - 1.0) > 0.12:
            tempo = max(0.8, min(1.25, tempo))
            subprocess.run([FF, '-y', '-i', str(src), '-filter:a', f'atempo={tempo:.3f}',
                            '-ar', str(sr), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True)
        else:
            tempo = 1.0
            subprocess.run([FF, '-y', '-i', str(src), '-ar', str(sr), '-ac', '1', '-c:a', 'pcm_s16le', str(dst)], capture_output=True)
        y, _ = read(dst)
        y = fade(y, sr)
        parts.append(y)
        parts.append(np.zeros(int(GAPS[i] / 1000 * sr), dtype=np.float32))
        rows.append({'line': text, 'raw_s': round(cur, 2), 'tempo': round(tempo, 2),
                     'final_s': round(len(y) / sr, 2)})
        print(rows[-1], flush=True)

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    (OUT / 'table.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    print('TOTAL', round(len(full) / sr, 2))


if __name__ == '__main__':
    main()
