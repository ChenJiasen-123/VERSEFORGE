"""One fixed voice, native per-line synthesis, gain-only assembly."""
import array
import json
import math
import random
import wave
from pathlib import Path
from common import ROOT, asset_path, read_json, validate_plan, voice_config


def read_pcm(path):
    with wave.open(str(path)) as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise ValueError('Expected mono PCM16 WAV')
        return array.array('h', stream.readframes(stream.getnframes())), stream.getframerate()


def write_pcm(path, values, rate):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(values.tobytes())


def assemble(plan, takes, destination):
    """No time/pitch processing, denoising, intra-line cuts or artificial breath."""
    parts, rows, expected_rate = [], [], None
    for i, (line, take) in enumerate(zip(plan['lines'], takes)):
        pcm, rate = read_pcm(take)
        if expected_rate is not None and rate != expected_rate:
            raise ValueError('All native takes must have the same sample rate')
        expected_rate = rate
        if not parts:
            parts.extend([0.0] * round(float(plan.get('head_seconds', .7)) * rate))
        active = [x / 32768 for x in pcm if abs(x) > 98]
        if not active:
            raise ValueError(f'Line {i + 1} is silent')
        rms = math.sqrt(sum(x*x for x in active) / len(active))
        gain = 10 ** (float(line.get('level_db', -22)) / 20) / rms
        parts.extend(x / 32768 * gain for x in pcm)
        parts.extend([0.0] * round(float(line.get('gap_seconds', 1.5)) * rate))
        rows.append({'line': line.get('text', line.get('spoken')), 'take': str(take),
                     'seconds': len(pcm) / rate, 'rms_gain': gain})
    peak = max(abs(x) for x in parts)
    gain = min(10 ** (float(plan.get('final_gain_db', 7)) / 20),
               10 ** (float(plan.get('peak_db', -2)) / 20) / max(peak, 1e-12))
    pcm = array.array('h', (round(x * gain * 32768) for x in parts))
    write_pcm(destination, pcm, expected_rate)
    return {'duration_seconds': len(pcm) / expected_rate, 'sample_rate': expected_rate,
            'clipped_samples': sum(abs(x) >= 32767 for x in pcm), 'lines': rows,
            'processing': 'constant gains and inter-line silence only'}


class NativeReciter:
    def __init__(self, device='cpu', threads=8, model_dir=None, voice_id=None):
        import torch
        from indextts.infer_v2_5 import IndexTTS2
        self.torch = torch
        torch.set_num_threads(threads)
        self.voice = voice_config(voice_id)
        folder = Path(model_dir).resolve() if model_dir else asset_path(self.voice['model_dir'])
        lock = read_json(ROOT / 'runtime/model.lock.json')
        missing = [row['path'] for row in lock['files'] if not (folder / row['path']).is_file()]
        if missing:
            raise RuntimeError('Missing model files; run fetch_models.py: ' + ', '.join(missing))
        self.engine = IndexTTS2(cfg_path=str(folder / 'config.yaml'), model_dir=str(folder),
                               device=device, use_bf16=False, use_cuda_kernel=False,
                               use_deepspeed=False, use_accel=False,
                               use_torch_compile=False, use_qwen_emo=False)

    def render(self, plan, directory, fresh=False):
        validate_plan(plan, self.voice['id'])
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        takes, records = [], []
        for index, line in enumerate(plan['lines']):
            if line.get('reuse_approved') and line.get('approved_audio') and not fresh:
                take = asset_path(line['approved_audio'])
                reused = True
            else:
                seed = int(line.get('seed', self.voice['default_seed']))
                random.seed(seed)
                self.torch.manual_seed(seed)
                take = directory / f'line{index + 1:02d}.wav'
                register = line.get('register', self.voice['default_register'])
                expression = line.get('expression', self.voice['default_expression'])
                print(f"Generating {index + 1}/{len(plan['lines'])}: {line.get('text', line.get('spoken'))}", flush=True)
                self.engine.infer(
                    spk_audio_prompt=str(asset_path(self.voice['speaker_references'][register])),
                    emo_audio_prompt=str(asset_path(self.voice['expression_references'][expression])),
                    emo_alpha=float(line.get('emo_alpha', .8)),
                    text=line.get('spoken', line.get('text')), lang='ZH', output_path=str(take),
                    text_normalization=False, duration_factor=float(line.get('duration_factor', 1.65)),
                    max_mel_tokens=450)
                reused = False
            takes.append(take)
            records.append(dict(line, take=str(take), reused=reused))
            (directory / 'takes.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        result = assemble(plan, takes, directory / 'performance.wav')
        result.update({'voice': self.voice['id'], 'plan': plan, 'takes': records,
                       'output': str(directory / 'performance.wav')})
        (directory / 'manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        return result
