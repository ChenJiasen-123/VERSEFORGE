"""CosyVoice2 CLI: zero-shot timbre from a reference clip + natural-language style instruction.

    say.py --text "..." --instruct "..." --prompt ref.wav --out out.wav
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

ROOT = paths.ROOT
sys.path.insert(0, str(paths.ROOT / 'stubs'))
sys.path.insert(0, str(paths.COSYVOICE_DIR))
sys.path.insert(0, str(paths.COSYVOICE_DIR / 'third_party' / 'Matcha-TTS'))

import torch
import torchaudio
from cosyvoice.cli.cosyvoice import AutoModel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default=str(paths.MODEL_DIR))
    ap.add_argument('--text', required=True)
    ap.add_argument('--instruct', default='')
    ap.add_argument('--prompt', required=True, help='reference wav (timbre)')
    ap.add_argument('--prompt-text', default='', help='transcript of the reference clip')
    ap.add_argument('--out', required=True)
    ap.add_argument('--speed', type=float, default=1.0)
    args = ap.parse_args()

    torch.set_num_threads(16)
    model = AutoModel(model_dir=args.model)
    print(f'sample_rate={model.sample_rate}', flush=True)

    if args.instruct:
        it = args.instruct if args.instruct.endswith('<|endofprompt|>') else args.instruct + '<|endofprompt|>'
        iters = model.inference_instruct2(args.text, it, args.prompt, stream=False, speed=args.speed)
    else:
        iters = model.inference_zero_shot(args.text, args.prompt_text, args.prompt, stream=False, speed=args.speed)

    chunks = [j['tts_speech'] for j in iters]
    if not chunks:
        raise SystemExit('no audio')
    speech = torch.cat(chunks, dim=1)
    torchaudio.save(args.out, speech, model.sample_rate)
    dur = speech.shape[1] / model.sample_rate
    print(f'saved {args.out} {dur:.2f}s')


if __name__ == '__main__':
    main()

