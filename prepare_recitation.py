"""Prepare two traceable demo readings, or a supplied Agent poem JSON."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.recording_client import RecordingClient
from poetry_agent.runtime_budget import BudgetedClient
from poetry_agent.recitation import plan_recitation, to_ssml, deliberate_delivery, balanced_seven_delivery
from poetry_agent.audio_pcm import convert_wav


def main():
    root = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--env-file', type=Path, default=root / '.env')
    ap.add_argument('--poem', type=Path)
    ap.add_argument('--genre', default='modern')
    ap.add_argument('--convert', action='store_true')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--gain', type=float, default=1.8)
    ap.add_argument('--sample-rate', type=int, choices=(16000, 24000), default=16000)
    ap.add_argument('--delivery-profile', choices=('auto', 'agent', 'deliberate', 'balanced-seven'), default='auto')
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.convert:
        results = []
        for source in sorted(args.out.glob('*.source.wav')):
            target = source.with_name(source.name.replace('.source.wav', '.wav'))
            results.append({'file': target.name, **convert_wav(source, target, gain=args.gain, target_rate=args.sample_rate)})
        if not results:
            raise ValueError('没有找到待转换的合成音频')
        (args.out / 'audio-manifest.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(results, ensure_ascii=True), flush=True)
        return
    load_env(args.env_file)
    if args.poem:
        cases = [('poem', args.genre, json.loads(args.poem.read_text(encoding='utf-8')))]
    else:
        cases = json.loads((root / 'examples/recitation-demo.json').read_text(encoding='utf-8'))['cases']
    trace = args.out / 'planning-responses.json'
    if args.resume and trace.exists():
        trace = args.out / ('planning-responses-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    client = BudgetedClient(RecordingClient(DeepSeekClient(), trace), 150, 2 * len(cases))
    for identity, genre, poem in cases:
        saved = args.out / f'{identity}.plan.json'
        if args.resume and saved.exists():
            record = json.loads(saved.read_text(encoding='utf-8'))
            if record['poem'] != poem:
                raise ValueError('已保存计划对应不同诗稿，不能复用')
        else:
            record = plan_recitation(poem, genre, client)
        base = record.get('agent_plan', record['plan'])
        record['agent_plan'] = base
        profile = args.delivery_profile
        if profile == 'auto':
            profile = 'balanced-seven' if genre in ('qijue', 'qilv') else 'deliberate'
        if profile == 'balanced-seven':
            record['plan'] = balanced_seven_delivery(poem, base)
        elif profile == 'deliberate':
            record['plan'] = deliberate_delivery(poem, base, genre)
        else:
            record['plan'] = base
        record['delivery_profile'] = profile
        record['voice'] = 'Microsoft Huihui Desktop'
        record['pronunciation_aliases'] = {'更声': '耕声'} if identity == 'classical' else {}
        (args.out / f'{identity}.plan.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        for style in ('flat', 'expressive'):
            ssml = to_ssml(poem, record['plan'], flat=style == 'flat',
                           pronunciation_aliases=record['pronunciation_aliases'])
            (args.out / f'{identity}.{style}.ssml').write_text(ssml, encoding='utf-8')
        print('prepared ' + identity, flush=True)


if __name__ == '__main__':
    main()
