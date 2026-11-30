"""Three ways to stop the model from breathing between 寒 and 衣."""
import sys, subprocess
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
OUT = ROOT / 'out' / 'han_yi_test'
OUT.mkdir(parents=True, exist_ok=True)
INSTRUCT = '低沉、克制，像深夜独坐时低声自语'


def gen(model, text, seed):
    torch.manual_seed(seed)
    np.random.seed(seed)
    chunks = [j['tts_speech'] for j in model.inference_instruct2(
        text, INSTRUCT + '<|endofprompt|>', PROMPT, stream=False, speed=1.0)]
    return torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)


def gaps(x, sr, thr_db=-38.0, min_ms=110):
    n = int(0.015 * sr)
    f = x[:len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt(np.mean(f ** 2, axis=1)) + 1e-12)
    runs, st = [], None
    for i, s in enumerate(db < thr_db):
        if s and st is None:
            st = i
        elif not s and st is not None:
            if (i - st) * n / sr >= min_ms / 1000:
                runs.append((round(st * n / sr, 2), round(i * n / sr, 2), round((i - st) * n / sr, 2)))
            st = None
    return runs


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    tests = [
        ('comma', '欲寄寒衣，裁又止', 1234),
        ('seed7', '欲寄寒衣裁又止', 7),
        ('seed99', '欲寄寒衣裁又止', 99),
    ]
    for tag, text, seed in tests:
        wav = gen(model, text, seed)
        torchaudio.save(str(OUT / f'{tag}.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        print(tag, 'dur', round(len(wav) / sr, 2), 'gaps', gaps(wav, sr), flush=True)

    # 分开合成再拼
    a = gen(model, '欲寄寒衣', 1234)
    b = gen(model, '裁又止', 1234)
    for name, w in (('a', a), ('b', b)):
        torchaudio.save(str(OUT / f'split_{name}.wav'), torch.from_numpy(w).unsqueeze(0), sr)
    print('split parts', round(len(a) / sr, 2), round(len(b) / sr, 2), flush=True)


if __name__ == '__main__':
    main()
