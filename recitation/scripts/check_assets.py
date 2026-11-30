"""Check packaged runtime audio; optionally check full teaching audio and models."""
import argparse
import json
from pathlib import Path
from common import ROOT, asset_path, digest, read_json


def verify(root, files):
    root = Path(root).resolve()
    errors = []
    for row in files:
        path = (root / row['path']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            errors.append({'path': row['path'], 'error': 'missing_or_outside_root'})
        elif digest(path) != row['sha256']:
            errors.append({'path': row['path'], 'error': 'hash_mismatch'})
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--teaching', action='store_true', help='Requires git lfs pull')
    parser.add_argument('--models', action='store_true')
    args = parser.parse_args()
    lock = read_json(ROOT / 'configs/assets.lock.json')
    files = lock['runtime'] + (lock['teaching'] if args.teaching else [])
    errors = verify(ROOT, files)
    if args.models:
        errors.extend(verify(asset_path('models/IndexTTS-2.5'), read_json(ROOT / 'runtime/model.lock.json')['files']))
    print(json.dumps({'files_checked': len(files), 'errors': errors}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
