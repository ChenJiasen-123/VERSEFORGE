"""Read 秋夜有寄 in the cloned voice, line by line, then stitch with designed pauses."""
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
PROMPT = str(ROOT / 'ref' / 'prompt_xiamu.wav')
OUT = ROOT / 'out' / 'qiuye_xiamu'
OUT.mkdir(parents=True, exist_ok=True)

# 每句：文本（含 <strong> 重音标记）、指令、语速、句后停顿(ms)
LINES = [
    ('孤灯照壁夜初<strong>凉</strong>',
     '用低沉、缓慢、克制的语气，像深夜独坐时低声自语', 0.90, 1300),
    ('细雨侵阶湿旧<strong>常</strong>',
     '语气更沉一些，像雨声压在屋檐下', 0.88, 1300),
    ('<strong>雁去</strong>衡阳无寄字',
     '稍稍抬头远望，声音略微提起，但仍克制', 0.92, 1200),
    ('书来蓟北有<strong>余霜</strong>',
     '声音落回来，读出寒意', 0.88, 1400),
    ('<strong>经年</strong>别梦迷烟水',
     '最沉、最慢，像回忆漫上来', 0.82, 1600),
    ('<strong>几度</strong>秋声到草堂',
     '带一点叹息，句子末尾轻轻拖住', 0.86, 1400),
    ('欲寄寒衣<strong>裁又止</strong>',
     '转折：想做什么又停下，语气里有一点迟疑', 0.90, 1300),
    ('灯前细字不成<strong>杭</strong>',
     '收束全诗，最慢、最轻，末字落下', 0.80, 1800),
]

GAP_HEAD = 250   # ms，开头留白


def trim(x, thr=0.006, head=0.03, tail=0.08, sr=24000):
    a = np.where(np.abs(x) > thr)[0]
    if not len(a):
        return x
    s = max(0, a[0] - int(head * sr))
    e = min(len(x), a[-1] + int(tail * sr))
    return x[s:e]


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    parts = [np.zeros(int(GAP_HEAD / 1000 * sr), dtype=np.float32)]
    report = []
    for i, (text, instruct, speed, gap) in enumerate(LINES):
        it = instruct + '<|endofprompt|>'
        chunks = [j['tts_speech'] for j in
                  model.inference_instruct2(text, it, PROMPT, stream=False, speed=speed)]
        wav = torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)
        wav = trim(wav)
        torchaudio.save(str(OUT / f'{i}.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        parts.append(wav)
        parts.append(np.zeros(int(gap / 1000 * sr), dtype=np.float32))
        report.append((i, text, round(len(wav) / sr, 2)))
        print(f'{i} {text} {len(wav) / sr:.2f}s', flush=True)

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print('TOTAL', round(len(full) / sr, 2), 's')


if __name__ == '__main__':
    main()
