"""Fetch only hash-locked model files. No model weights are stored in Git."""
import argparse
import urllib.request
from common import ROOT, asset_path, digest, read_json, voice_config


def fetch(row, root, verify_only=False):
    path = (root / row['path']).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Model path escapes model directory')
    if path.is_file() and path.stat().st_size == row['bytes'] and digest(path) == row['sha256']:
        print('VERIFIED', row['path'], flush=True)
        return
    if verify_only:
        raise RuntimeError('Model integrity check failed: ' + row['path'])
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.part')
    for url in [row['url'], *row.get('fallback_urls', [])]:
        try:
            offset = partial.stat().st_size if partial.exists() else 0
            headers = {'User-Agent': 'VERSEFORGE model fetcher'}
            if offset:
                headers['Range'] = f'bytes={offset}-'
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=90) as response:
                append = offset > 0 and response.status == 206
                if append and not response.headers.get('Content-Range', '').startswith(f'bytes {offset}-'):
                    raise ValueError('Wrong resume offset')
                with partial.open('ab' if append else 'wb') as stream:
                    while True:
                        block = response.read(4 * 1024 * 1024)
                        if not block:
                            break
                        stream.write(block)
            if partial.stat().st_size != row['bytes'] or digest(partial) != row['sha256']:
                partial.unlink(missing_ok=True)
                raise ValueError('Downloaded bytes do not match pinned model')
            partial.replace(path)
            print('DOWNLOADED', row['path'], flush=True)
            return
        except (OSError, ValueError) as exc:
            error = type(exc).__name__
    raise RuntimeError(f"Download failed for {row['path']}: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    root = asset_path(voice_config()['model_dir'])
    for row in read_json(ROOT / 'runtime/model.lock.json')['files']:
        fetch(row, root, args.verify_only)


if __name__ == '__main__':
    main()
