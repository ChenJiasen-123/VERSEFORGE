"""Fetch the pinned IndexTTS source and install an isolated CPU/CUDA environment."""
import argparse
import hashlib
import shutil
import subprocess
from common import ROOT, asset_path, read_json, voice_config


def normalized_hash(data):
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    parser.add_argument('--python', default='3.10')
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--skip-sync', action='store_true')
    args = parser.parse_args()
    lock = read_json(ROOT / 'runtime/model.lock.json')['engine']
    target = asset_path(voice_config()['engine_dir'])
    if not (target / '.git').exists():
        if target.exists():
            raise SystemExit('Engine directory exists without .git; choose a clean directory')
        if args.offline:
            raise SystemExit('Pinned engine is not present in offline mode')
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', 'clone', '--filter=blob:none', '--no-checkout', lock['repository'], str(target)], check=True)
        subprocess.run(['git', '-C', str(target), 'checkout', '--detach', lock['commit']], check=True)
    head = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
    if head != lock['commit']:
        raise SystemExit('Engine revision differs from lock; refusing to replace an existing checkout')
    dirty = subprocess.check_output(['git', '-C', str(target), 'diff', '--name-only', 'HEAD'], text=True).splitlines()
    if set(dirty) - {'pyproject.toml', 'uv.lock'}:
        raise SystemExit('Engine has source modifications; refusing to overwrite')
    upstream = subprocess.check_output(['git', '-C', str(target), 'show', 'HEAD:pyproject.toml'])
    cpu = upstream.replace(b'https://download.pytorch.org/whl/cu128', b'https://download.pytorch.org/whl/cpu')
    present = (target / 'pyproject.toml').read_bytes()
    if normalized_hash(present) not in {normalized_hash(upstream), normalized_hash(cpu)}:
        raise SystemExit('Unrecognized pyproject modifications; refusing to overwrite')
    (target / 'pyproject.toml').write_bytes(cpu if args.device == 'cpu' else upstream)
    if args.device == 'cpu':
        shutil.copy2(ROOT / 'runtime/cpu.uv.lock', target / 'uv.lock')
    else:
        (target / 'uv.lock').write_bytes(subprocess.check_output(['git', '-C', str(target), 'show', 'HEAD:uv.lock']))
    if not args.skip_sync:
        if not shutil.which('uv'):
            raise SystemExit('Install uv first: python -m pip install uv')
        command = ['uv', 'sync', '--locked', '--project', str(target), '--python', args.python,
                   '--no-dev', '--no-default-groups', '--cache-dir', str(ROOT / 'work/uv-cache')]
        if args.offline:
            command.append('--offline')
        subprocess.run(command, check=True)
    print(f'Pinned {head}; {args.device} runtime at {target / ".venv"}')


if __name__ == '__main__':
    main()
