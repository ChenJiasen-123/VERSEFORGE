import sys
"""Play the recitation audio and drive the HAL face simulator on the same clock.

    python play_with_face.py                 # 播放 + 驱动
    python play_with_face.py --dry-run       # 只打印时间轴
    python play_with_face.py --no-audio      # 只驱动表情（音频由别处播放）
    python play_with_face.py --offset 30     # 从 30 秒处开始
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

TIMELINE = paths.TIMELINE
AUDIO = paths.AUDIO_24K


def post(server, payload, timeout=3.0):
    req = urllib.request.Request(
        server.rstrip('/') + '/api/control',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def play_audio(path):
    try:
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception as e:
        print(f'[warn] 无法播放音频：{e}')
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='http://127.0.0.1:8091')
    ap.add_argument('--timeline', default=str(TIMELINE))
    ap.add_argument('--audio', default=str(AUDIO))
    ap.add_argument('--offset', type=float, default=0.0)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--no-audio', action='store_true')
    a = ap.parse_args()

    data = json.loads(Path(a.timeline).read_text(encoding='utf-8'))
    cues = [c for c in data['cues'] if c['t'] >= a.offset]

    if a.dry_run:
        for c in cues:
            label = c.get('name') or 'frame'
            print(f"{c['t']:6.2f}s -> {label} (transition {c['duration']}s)  {c['note']}")
        return

    if not a.no_audio:
        if not play_audio(a.audio):
            print('音频未播放；可加 --no-audio 单独驱动表情')
            return

    t0 = time.monotonic()
    for c in cues:
        wait = c['t'] - a.offset - (time.monotonic() - t0)
        if wait > 0:
            time.sleep(wait)
        payload = {'action': c['kind'], 'duration': c['duration']}
        if c['kind'] == 'preset':
            payload.update({'name': c['name'], 'intensity': c['intensity']})
        else:
            payload['positions'] = c['positions']
        try:
            res = post(a.server, payload)
            ok = res.get('success', True)
            print(f"[{c['t']:6.2f}s] {c.get('name') or 'frame'} -> {'ok' if ok else res}")
        except Exception as e:
            print(f"[{c['t']:6.2f}s] 发送失败：{e}")
    print('done')


if __name__ == '__main__':
    main()
