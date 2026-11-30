"""Compatibility paths for optional playback tools; synthesis uses voice.json."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get('VERSE_WORK', ROOT / 'work')).expanduser()
AUDIO_16K = Path(os.environ.get('VERSE_AUDIO', ROOT / 'audio/jianggan-approved.wav')).expanduser()
# Legacy variable name: actual sample rate is read from the approved 22.05 kHz WAV.
AUDIO_24K = Path(os.environ.get('VERSE_AUDIO_24K', AUDIO_16K)).expanduser()
TIMELINE = Path(os.environ.get('VERSE_TIMELINE', WORK / 'face_timeline.json')).expanduser()
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
