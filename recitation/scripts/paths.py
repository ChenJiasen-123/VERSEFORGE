"""Path resolution: everything is relative to the package root, overridable by env vars."""
import os
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def env_path(name, default):
    return Path(os.environ.get(name, default)).expanduser()


MODEL_DIR = env_path('VERSE_MODEL', ROOT / 'models' / 'CosyVoice2-0.5B')
PROMPT = env_path('VERSE_PROMPT', ROOT / 'prompts' / 'line0_prompt_16k.wav')
AUDIO_16K = env_path('VERSE_AUDIO', ROOT / 'audio' / '秋夜有寄-舞台版-16k.wav')
AUDIO_24K = env_path('VERSE_AUDIO_24K', ROOT / 'audio' / '秋夜有寄-舞台版-24k.wav')
TIMELINE = env_path('VERSE_TIMELINE', ROOT / 'stage' / 'face_timeline.json')
COSYVOICE_DIR = env_path('COSYVOICE_DIR', ROOT / 'vendor' / 'CosyVoice')
WORK = env_path('VERSE_WORK', ROOT / 'work')
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
POEM_CONFIG = env_path('VERSE_POEM_CONFIG', ROOT / 'configs' / 'poem_qiuye.json')


def poem_config():
    return json.loads(POEM_CONFIG.read_text(encoding='utf-8-sig'))
