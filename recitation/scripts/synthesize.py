"""Portable native recitation CLI. --dry-run and --replay require stdlib only."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from common import ROOT, activate_runtime, asset_path, read_json, validate_plan, voice_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', default=str(ROOT / 'configs/jianggan.json'))
    parser.add_argument('--output-dir')
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--replay', action='store_true', help='Assemble packaged approved takes without a model')
    parser.add_argument('--fresh', action='store_true', help='Regenerate even the approved first line')
    parser.add_argument('--runtime-ready', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.replay and args.fresh:
        parser.error('--replay and --fresh are mutually exclusive')
    plan = validate_plan(read_json(Path(args.plan).resolve()))
    directory = (Path(args.output_dir).resolve() if args.output_dir else
                 ROOT / 'work' / datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    if args.dry_run:
        print(json.dumps({'voice': voice_config()['id'], 'output_dir': str(directory), 'plan': plan,
                          'model_loaded': False, 'postprocessing': 'gain and inter-line silence only'},
                         ensure_ascii=False, indent=2))
        return
    if (directory / 'performance.wav').exists():
        parser.error('Output already exists; choose a new output directory')
    if args.replay:
        from native_engine import assemble
        takes = [asset_path(line['approved_audio']) for line in plan['lines']]
        result = assemble(plan, takes, directory / 'performance.wav')
        result['output'] = str(directory / 'performance.wav')
        (directory / 'manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        activate_runtime(__file__, sys.argv[1:])
        from native_engine import NativeReciter
        result = NativeReciter(device=args.device, threads=args.threads).render(plan, directory, fresh=args.fresh)
    print(json.dumps({'output': result['output'], 'seconds': result['duration_seconds'],
                      'clipped_samples': result['clipped_samples']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
