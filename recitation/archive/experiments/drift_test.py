"""Test: does per-line synthesis with a fixed seed keep the timbre stable?"""
import sys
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
OUT = ROOT / 'out' / 'drift_test'
OUT.mkdir(parents=True, exist_ok=True)

CASES = [
    ('a', '孤灯照壁夜初凉', '用低沉、缓慢、克制的语气，像深夜独坐时低声自语'),
    ('b', '雁去衡阳无寄字', '稍稍抬头远望，声音略微提起，但仍克制'),
    ('c', '灯前细字不成杭', '收束全诗，最慢、最轻，末字落下'),
]


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    for tag, text, instruct in CASES:
        torch.manual_seed(1234)
        np.random.seed(1234)
        chunks = [j['tts_speech'] for j in model.inference_instruct2(
            text, instruct + '<|endofprompt|>', PROMPT, stream=False, speed=1.0)]
        wav = torch.cat(chunks, dim=1)
        torchaudio.save(str(OUT / f'{tag}.wav'), wav, sr)
        print(tag, round(wav.shape[1] / sr, 2), flush=True)


if __name__ == '__main__':
    main()
