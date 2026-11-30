"""v5: short style-only instructions, per-line speed to hit designed durations, clean joins.

指令里不出现"缓慢/拖住/停"等词（会把整句拖长）；时长与停顿全部由 speed 和拼接控制。
语势 L1下山 L2波谷 L3上山 L4下山 L5波谷 L6半起 L7上山 L8下抑（相邻不重复）。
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
OUT = ROOT / 'out' / 'qiuye_v5'
OUT.mkdir(parents=True, exist_ok=True)

# text, 指令(只写语气/句尾走向), speed, 句后停顿 ms, 语势, 句调
LINES = [
    ('孤灯照壁夜初凉', '低沉克制，像深夜独坐时低声自语，句尾轻轻落下', 1.05, 1200, '下山', '↓'),
    ('细雨侵阶湿旧常', '声音沉下去，句尾收住不外放', 1.09, 1400, '波谷', '↓'),
    ('<strong>雁去</strong>衡阳无寄字', '声音略抬，像抬头望向远去的雁，句尾略扬', 1.16, 1050, '上山', '↑'),
    ('书来蓟北有余霜', '声音落回来，读得干净，句尾低而短', 1.12, 1500, '下山', '↓'),
    ('经年别梦迷烟水', '最沉，像回忆慢慢漫上来', 0.99, 1600, '波谷', '↓'),
    ('几度秋声到草堂', '带一点叹息，句尾收在半空', 1.09, 1350, '半起', '半起'),
    ('欲寄寒衣<strong>裁又止</strong>', '语气略提，像想做一件事又停下', 1.25, 1250, '上山', '↑'),
    ('灯前细字不成杭', '最轻最慢，末字低低落下', 0.96, 2000, '下抑', '↓'),
]
SEED = 1234
FADE_MS, HEAD_MS, TAIL_MS = 15, 35, 110


def trim(x, sr):
    peak = float(np.max(np.abs(x)))
    idx = np.where(np.abs(x) > max(0.012, peak * 0.03))[0]
    if not len(idx):
        return x
    a = max(0, idx[0] - int(HEAD_MS / 1000 * sr))
    b = min(len(x), idx[-1] + int(TAIL_MS / 1000 * sr))
    return x[a:b]


def fade(x, sr):
    n = int(FADE_MS / 1000 * sr)
    ramp = np.linspace(0, 1, n, dtype=np.float32)
    y = x.copy()
    y[:n] *= ramp
    y[-n:] *= ramp[::-1]
    return y


def slope(x, sr):
    """rough per-line pitch direction: median F0 of last third minus first third, in semitones."""
    n, h = int(0.04 * sr), int(0.01 * sr)
    f = []
    for i in range(0, max(1, len(x) - n), h):
        seg = x[i:i + n] - x[i:i + n].mean()
        if np.sqrt(np.mean(seg ** 2)) < 0.01:
            continue
        ac = np.correlate(seg, seg, 'full')[n - 1:]
        lo, hi = int(sr / 400), int(sr / 70)
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] / (ac[0] + 1e-12) > 0.3:
            f.append(sr / lag)
    if len(f) < 20:
        return 0.0
    a = np.median(f[:len(f) // 3])
    b = np.median(f[-len(f) // 3:])
    return float(12 * np.log2(b / a))


def main():
    torch.set_num_threads(16)
    model = AutoModel(model_dir=MODEL)
    sr = model.sample_rate
    parts = [np.zeros(int(0.4 * sr), dtype=np.float32)]
    rows = []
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
        rows.append((i, text, trend, tone, round(len(wav) / sr, 2), round(slope(wav, sr), 1)))
        print(rows[-1], flush=True)

    full = np.concatenate(parts)
    pcm = np.clip(full * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(OUT / 'full_24k.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print('TOTAL', round(len(full) / sr, 2))


if __name__ == '__main__':
    main()
