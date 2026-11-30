"""Probe per-line speed needed to reach natural recitation pace (7 chars ≈ 2.6-3.0 s)."""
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
OUT = ROOT / 'out' / 'speed_probe'
OUT.mkdir(parents=True, exist_ok=True)

TEXT = '孤灯照壁夜初凉'
INSTRUCT = '低沉、克制，像深夜独坐时低声自语'
CASES = [(1.0, 'a'), (1.2, 'b'), (1.4, 'c')]


def speech_span(x, sr):
    peak = float(np.max(np.abs(x)))
    idx = np.where(np.abs(x) > max(0.012, peak * 0.03))[0]
    return (idx[-1] - idx[0]) / sr if len(idx) else 0.0


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    for speed, tag in CASES:
        torch.manual_seed(1234)
        np.random.seed(1234)
        chunks = [j['tts_speech'] for j in model.inference_instruct2(
            TEXT, INSTRUCT + '<|endofprompt|>', PROMPT, stream=False, speed=speed)]
        wav = torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)
        torchaudio.save(str(OUT / f'{tag}.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        print(tag, 'speed', speed, 'total', round(len(wav) / sr, 2), 'speech', round(speech_span(wav, sr), 2), flush=True)


if __name__ == '__main__':
    main()
