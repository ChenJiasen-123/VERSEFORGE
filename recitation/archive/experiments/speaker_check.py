"""Check timbre similarity with the campplus speaker encoder shipped in the model."""
import sys
import numpy as np
import onnxruntime as ort
import torchaudio
import torch

MODEL = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\models\iic\CosyVoice2-0___5B\campplus.onnx'
ROOT = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts'

sess = ort.InferenceSession(MODEL, providers=['CPUExecutionProvider'])


def embed(path):
    wav, sr = torchaudio.load(path)
    if sr != 16000:
        wav = torchaudio.functional.resample(wav, sr, 16000)
    wav = wav.mean(0, keepdim=True)
    feat = torchaudio.compliance.kaldi.fbank(wav, num_mel_bins=80, sample_frequency=16000, dither=0.0)
    feat = feat - feat.mean(0, keepdim=True)
    x = feat.unsqueeze(0).numpy().astype(np.float32)
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0]
    v = out.reshape(-1)
    return v / np.linalg.norm(v)


pairs = {
    'prompt_xiamu': rf'{ROOT}\ref\prompt_xiamu.wav',
    'test_xiamu': rf'{ROOT}\out\test_xiamu.wav',
    'xiaoxiao_prompt': rf'{ROOT}\prompt\xiaoxiao_prompt.wav',
}
emb = {k: embed(p) for k, p in pairs.items()}
for a in pairs:
    for b in pairs:
        if a < b:
            print(f'{a} vs {b}: {float(np.dot(emb[a], emb[b])):.3f}')
