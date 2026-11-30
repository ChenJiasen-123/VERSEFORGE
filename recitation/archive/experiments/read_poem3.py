"""Clone the timbre of line 0 (the take the user approved) and read the whole poem in one pass."""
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
OUT = ROOT / 'out' / 'qiuye_v3'
OUT.mkdir(parents=True, exist_ok=True)

TEXT = ('孤灯照壁夜初<strong>凉</strong>。'
        '细雨侵阶湿旧<strong>常</strong>。'
        '<strong>雁去</strong>衡阳无寄字。'
        '书来蓟北有<strong>余霜</strong>。'
        '<strong>经年</strong>别梦迷烟水。'
        '<strong>几度</strong>秋声到草堂。'
        '欲寄寒衣<strong>裁又止</strong>。'
        '灯前细字不成<strong>杭</strong>。')
INSTRUCT = '用低沉、缓慢、克制的语气朗读这首七律，像深夜独坐时低声自语，句与句之间留出呼吸的余地'
SPEED = 0.95
SEED = 1234
TARGET_GAPS = [1.15, 1.15, 1.05, 1.25, 1.30, 1.10, 1.45]


def to_16k(src, dst):
    wav, sr = torchaudio.load(src)
    wav = wav.mean(0, keepdim=True)
    if sr != 16000:
        wav = torchaudio.functional.resample(wav, sr, 16000)
    torchaudio.save(dst, wav, 16000)


def detect_silences(x, sr, thr_db=-34.0, min_ms=180):
    n = int(0.02 * sr)
    f = x[:len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
    silent = db < thr_db
    runs, start = [], None
    for i, s in enumerate(silent):
        if s and start is None:
            start = i
        elif not s and start is not None:
            if (i - start) * n / sr >= min_ms / 1000:
                runs.append((start * n, i * n))
            start = None
    return runs


def main():
    torch.set_num_threads(16)
    prompt = str(OUT / 'prompt_line0_16k.wav')
    to_16k(str(ROOT / 'out' / 'qiuye_xiamu' / '0.wav'), prompt)
    print('prompt', prompt, flush=True)

    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    torch.manual_seed(SEED)
    np.random.seed(SEED)

    chunks = [j['tts_speech'] for j in model.inference_instruct2(
        TEXT, INSTRUCT + '<|endofprompt|>', prompt, stream=False, speed=SPEED)]
    wav = torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)
    torchaudio.save(str(OUT / 'raw.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
    print(f'raw {len(wav) / sr:.2f}s', flush=True)

    runs = detect_silences(wav, sr)
    print('silences', [(round(a / sr, 2), round(b / sr, 2)) for a, b in runs], flush=True)
    idx = sorted(sorted(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0], reverse=True)[:7])
    out = wav
    for k in range(len(idx) - 1, -1, -1):
        a, b = runs[idx[k]]
        cur = (b - a) / sr
        target = TARGET_GAPS[k] if k < len(TARGET_GAPS) else cur
        if target > cur:
            pad = np.zeros(int((target - cur) * sr), dtype=np.float32)
            out = np.concatenate([out[:b], pad, out[b:]])
            print(f'gap {cur:.2f}->{target:.2f}', flush=True)

    pcm = np.clip(out * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(f'final {len(out) / sr:.2f}s')


if __name__ == '__main__':
    main()
