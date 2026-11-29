"""Read Agent WAV output with the robot system player; no ROS or robot SDK."""
import argparse
import json
import subprocess
import time
from pathlib import Path
from uuid import uuid4
from poetry_agent.audio_pcm import read_robot_wav


def main():
    ap = argparse.ArgumentParser(description='VERSEFORGE 纯音频朗读，不使用机器人SDK')
    ap.add_argument('wav', type=Path)
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--report', type=Path)
    ap.add_argument('--backend', choices=('pulse',), default='pulse')
    ap.add_argument('--sink', default='alsa_output.platform-sound.HiFi__hw_APE__sink')
    args = ap.parse_args()
    data, metadata = read_robot_wav(args.wav)
    report = {'audio': metadata, 'file': str(args.wav), 'backend': 'pulse',
              'command_type': 'paplay', 'session_id': 'verseforge-' + uuid4().hex,
              'dry_run': not args.execute, 'robot_sdk_used': False,
              'motion_commands_sent': 0, 'expression_commands_sent': 0,
              'speaker_audibility_verified': False, 'status': 'validated',
              'expected_pcm_bytes': len(data)}
    try:
        if args.execute:
            started = time.monotonic()
            subprocess.run(['paplay', '--device=' + args.sink, str(args.wav.resolve())],
                           check=True, timeout=metadata['duration_seconds'] + 20)
            report.update(status='playback_finished', elapsed_seconds=round(time.monotonic()-started, 3),
                          sink=args.sink)
    except Exception as error:
        report.update(status='failed', failure_type=type(error).__name__, error=str(error))
        raise
    finally:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
