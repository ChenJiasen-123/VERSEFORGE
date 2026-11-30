"""v4: per-line recitation designed from 诵读艺术 rules, with smooth (crossfaded) joins.

技巧落点（对应笔记）：
  语势    L1下山 / L2波谷 / L3上山 / L4下山 / L5波谷 / L6半起 / L7上山 / L8下抑
  句调    ↓ ↓ ↑ ↓ ↓ 半起 ↑ ↓        （相邻不重复，避免"同一种腔"）
  停连    落停与长停分层：句内短、句末长，末句最长
  重音    以长读/顿读/轻读为主，<strong> 只留两处硬重音
  语速    随语义起伏，不匀速、不单调递增
"""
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
OUT = ROOT / 'out' / 'qiuye_v4'
OUT.mkdir(parents=True, exist_ok=True)

# text, instruct, speed, 句后停顿(ms), 语势标签, 句调标签
LINES = [
    ('孤灯照壁夜初凉',
     '低沉、缓慢地起句，像深夜独坐时低声自语；句尾轻轻落下，不要抬起来', 0.94, 1200, '下山', '↓'),
    ('细雨侵阶湿旧常',
     '声音再压低一点，气息沉下去；句首稍清楚，中间放轻，句尾收住不外放', 0.97, 1400, '波谷', '↓'),
    ('<strong>雁去</strong>衡阳无寄字',
     '声音从低处一点点抬起来，像抬头望向远去的雁；句尾略扬，但仍克制', 1.02, 1050, '上山', '↑'),
    ('书来蓟北有余霜',
     '声音落回来，读出霜的寒意；句尾低沉、短促地收住', 0.96, 1500, '下山', '↓'),
    ('经年别梦迷烟水',
     '最慢、最沉，像回忆慢慢漫上来；句尾沉下去并轻轻拖住', 0.88, 1600, '波谷', '↓'),
    ('几度秋声到草堂',
     '带一点叹息，句子末尾气提声止、收在半空，不要落到最低', 0.93, 1350, '半起', '半起'),
    ('欲寄寒衣<strong>裁又止</strong>',
     '语气略微提起来，像想做一件事又停下；“裁又止”处顿一下再收', 1.04, 1250, '上山', '↑'),
    ('灯前细字不成杭',
     '收束全诗，声音最轻最慢；句尾一路落下，末字低而短', 0.86, 2000, '下抑', '↓'),
]

SEED = 1234
FADE_MS = 15
KEEP_HEAD_MS = 40
KEEP_TAIL_MS = 90


def trim(x, sr, thr=0.004):
    a = np.where(np.abs(x) > thr)[0]
    if not len(a):
        return x
    s = max(0, a[0] - int(KEEP_HEAD_MS / 1000 * sr))
    e = min(len(x), a[-1] + int(KEEP_TAIL_MS / 1000 * sr))
    return x[s:e]


def fade(x, sr, ms=FADE_MS):
    n = int(ms / 1000 * sr)
    if len(x) < 2 * n:
        n = max(1, len(x) // 4)
    ramp = np.linspace(0, 1, n, dtype=np.float32)
    y = x.copy()
    y[:n] *= ramp
    y[-n:] *= ramp[::-1]
    return y


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    parts, report = [], []
    parts.append(np.zeros(int(0.35 * sr), dtype=np.float32))

    for i, (text, instruct, speed, gap, trend, tone) in enumerate(LINES):
        torch.manual_seed(SEED)
        np.random.seed(SEED)
        chunks = [j['tts_speech'] for j in model.inference_instruct2(
            text, instruct + '<|endofprompt|>', PROMPT, stream=False, speed=speed)]
        wav = torch.cat(chunks, dim=1).squeeze(0).numpy().astype(np.float32)
        wav = fade(trim(wav, sr), sr)
        torchaudio.save(str(OUT / f'{i}.wav'), torch.from_numpy(wav).unsqueeze(0), sr)
        parts.append(wav)
        parts.append(np.zeros(int(gap / 1000 * sr), dtype=np.float32))
        report.append((i, text, trend, tone, round(len(wav) / sr, 2), gap))
        print(f'{i} {len(wav) / sr:.2f}s {trend}{tone}', flush=True)

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print('TOTAL', round(len(full) / sr, 2), 's')
    for r in report:
        print(r)


if __name__ == '__main__':
    main()
