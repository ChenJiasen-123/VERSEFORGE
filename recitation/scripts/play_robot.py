"""Optional ALSA playback of the approved voice, without SDK or face motion."""
import argparse,json,shutil,subprocess,wave
from pathlib import Path
import paths


def main():
    p=argparse.ArgumentParser();p.add_argument('--audio',default=str(paths.AUDIO_16K));p.add_argument('--device');p.add_argument('--dry-run',action='store_true')
    a=p.parse_args();audio=Path(a.audio).resolve()
    with wave.open(str(audio)) as w:
        if w.getsampwidth()!=2 or w.getnchannels()!=1:raise SystemExit('Expected mono PCM16 WAV')
        seconds=w.getnframes()/w.getframerate()
    command=[shutil.which('aplay') or 'aplay']+(['-D',a.device] if a.device else [])+[str(audio)]
    if a.dry_run:print(json.dumps({'voice':'xiamu-poetry','seconds':seconds,'command':command},ensure_ascii=False));return
    subprocess.run(command,check=True)

if __name__=='__main__':main()
