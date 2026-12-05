"""Dependency-free configuration, integrity and runtime helpers."""
import hashlib
import json
import os
import site
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DLL_HANDLES = []
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='replace')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def digest(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def asset_path(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Asset path escapes recitation directory')
    return path


VOICE_FILES = {
    'xiamu-poetry': ROOT / 'configs/voice.json',
    'dongqing': ROOT / 'configs/voice-dongqing.json',
}
DEFAULT_VOICE = 'xiamu-poetry'


def voice_config(voice_id=None):
    voice_id = voice_id or DEFAULT_VOICE
    if voice_id not in VOICE_FILES:
        raise ValueError(f'Unknown voice: {voice_id} (supported: {sorted(VOICE_FILES)})')
    voice = read_json(VOICE_FILES[voice_id])
    if voice.get('id') != voice_id or voice.get('engine') != 'IndexTTS-2.5':
        raise ValueError('Voice config id/engine mismatch; only IndexTTS-2.5 voices are supported')
    return voice


def validate_plan(plan, voice_id=None):
    voice = voice_config(voice_id)
    plan_voice = plan.get('voice', voice['id'])
    if plan_voice not in VOICE_FILES:
        raise ValueError(f'Unknown plan voice: {plan_voice}')
    if plan_voice != voice['id']:
        raise ValueError(f'Plan voice {plan_voice} differs from selected voice {voice["id"]}')
    lines = plan.get('lines', [])
    if not 1 <= len(lines) <= 30:
        raise ValueError('A plan must contain 1–30 lines')
    for line in lines:
        text = line.get('spoken', line.get('text', ''))
        if not isinstance(text, str) or not text.strip() or len(text) > 240:
            raise ValueError('Each spoken line must contain 1–240 characters')
        if line.get('register', 'low') not in voice['speaker_references']:
            raise ValueError('Register must be low or high in the same approved voice')
        if line.get('expression', 'opening') not in voice['expression_references']:
            raise ValueError('Unknown approved expression reference')
        for key, low, high, default in [('duration_factor', .7, 2.5, 1.65),
                                       ('emo_alpha', 0, 1, .8),
                                       ('gap_seconds', 0, 10, 1.5),
                                       ('level_db', -40, -8, -22)]:
            value = float(line.get(key, default))
            if not low <= value <= high:
                raise ValueError(f'{key} must be between {low} and {high}')
        if line.get('approved_audio'):
            asset_path(line['approved_audio'])
    if not 0 <= float(plan.get('head_seconds', .7)) <= 10:
        raise ValueError('head_seconds must be between 0 and 10')
    if not -20 <= float(plan.get('peak_db', -2)) <= -.1:
        raise ValueError('peak_db must be between -20 and -0.1')
    if not -20 <= float(plan.get('final_gain_db', 7)) <= 20:
        raise ValueError('final_gain_db must be between -20 and 20')
    return plan


def activate_runtime(script, argv):
    """Use the pinned engine venv, including the base-interpreter Windows workaround."""
    engine = asset_path(voice_config()['engine_dir'])
    env = engine / '.venv'
    config = env / 'pyvenv.cfg'
    if not config.is_file():
        raise RuntimeError('Run python recitation/scripts/setup_runtime.py --device cpu first')
    values = dict(line.split(' = ', 1) for line in config.read_text().splitlines() if ' = ' in line)
    version = tuple(map(int, values.get('version_info', '3.10').split('.')[:2]))
    if '--runtime-ready' not in argv and Path(sys.prefix).resolve() != env.resolve():
        home = Path(values['home'])
        candidates = [home / ('python.exe' if os.name == 'nt' else 'python3'), home / 'python',
                      env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')]
        executable = next((p for p in candidates if p.is_file()), None)
        if executable is None:
            raise RuntimeError('The engine Python no longer exists; rerun setup_runtime.py')
        raise SystemExit(subprocess.call([str(executable), '-X', 'utf8', str(Path(script).resolve()),
                                          *argv, '--runtime-ready']))
    if sys.version_info[:2] != version:
        raise RuntimeError(f'Runtime Python mismatch: expected {version}')
    sys.prefix = sys.exec_prefix = str(env)
    site.addsitedir(str(env / ('Lib/site-packages' if os.name == 'nt'
                               else f'lib/python{version[0]}.{version[1]}/site-packages')))
    if os.name == 'nt' and (env / 'Library/bin').is_dir():
        DLL_HANDLES.append(os.add_dll_directory(str(env / 'Library/bin')))
    sys.path.insert(0, str(engine))
    cache = ROOT / 'work/runtime-cache'
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('MPLCONFIGDIR', str(cache / 'matplotlib'))
    return engine
