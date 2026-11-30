"""Can CosyVoice render a standalone breath via the [breath] token?"""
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

model_dir = str(ROOT / 'models' / 'iic' / 'CosyVoice2-0___5B')
prompt = str(ROOT / 'out' / 'qiuye_v3' / 'prompt_line0_16k.wav')
out = ROOT / 'out' / 'breath'
out.mkdir(parents=True, exist_ok=True)

model = AutoModel(model_dir=model_dir)
torch.set_num_threads(16)

CASES = [('b1', '[breath]'), ('b2', '哎[breath]'), ('b3', '经年[breath]')]
for tag, text in CASES:
    torch.manual_seed(1234)
    np.random.seed(1234)
    chunks = [j['tts_speech'] for j in model.inference_instruct2(
        text, '低沉、克制，像深夜独坐时低声自语<|endofprompt|>', prompt, stream=False, speed=1.0)]
    wav = torch.cat(chunks, dim=1)
    torchaudio.save(str(out / f'{tag}.wav'), wav, model.sample_rate)
    x = wav.squeeze(0).numpy()
    print(tag, text, round(wav.shape[1] / model.sample_rate, 2), 's  peak', round(float(np.max(np.abs(x))), 3))
