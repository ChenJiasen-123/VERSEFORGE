import sys
"""Face director v2: adds gaze control and envelope-driven jaw movement.

Layers, in order of what the audience notices:
  1. keyframes from the recitation design (what the face "means")
  2. per-channel staggering + eased settle (no whole-face translation)
  3. breathing drift, micro-saccades, blinks (never static)
  4. gaze: eyes track a target direction, head follows at ~30%
  5. jaw: driven by the speech envelope of the actual audio, with attack/release smoothing

Usage:
  python face_director2.py --dry-run
  python face_director2.py --seconds 20
  python face_director2.py --gaze-yaw 0.04 --gaze-pitch -0.02
"""
import argparse
import csv
import hashlib
import json
import math
import random
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

TIMELINE = paths.TIMELINE
AUDIO = paths.AUDIO_24K

GROUP_DELAY_MS = {'brow': 0, 'eye': 55, 'lid': 80, 'mouth': 110, 'neck': 150}
CHANNEL_GROUP = ['brow', 'brow', 'brow', 'brow', 'eye', 'eye', 'eye', '-', 'lid', 'lid', 'lid', 'lid',
                 'mouth', 'mouth', 'mouth', 'mouth', 'mouth', 'mouth', 'mouth', 'mouth',
                 'mouth', 'mouth', 'mouth', 'mouth', 'mouth', 'mouth', 'neck', 'neck', 'neck', '-', '-', '-']
FPS = 30.0
BREATH_HZ = 0.22
JAW_MAX = 0.42            # 归一化张口上限；太大像说话夸张的卡通
JAW_ATTACK = 0.045        # 秒
JAW_RELEASE = 0.11


def smoothstep(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def ease_out_back(p, overshoot=0.06):
    p = max(0.0, min(1.0, p))
    c = 1.0 + overshoot
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


def envelope(path, fps):
    """Speech envelope for the jaw, 0..1, robust to the master's long silences.

    Cached next to the audio: importing torchaudio costs a couple of seconds, which
    otherwise shows up as a dead face at the start of the performance.
    """
    digest=hashlib.sha256(Path(path).read_bytes()).hexdigest()
    bundled=paths.ROOT/'stage'/'envelopes'/f'{digest}-{fps:g}.json'
    if bundled.is_file():
        record=json.loads(bundled.read_text(encoding='utf-8'))
        values=record.get('values')
        if (record.get('audio_sha256')==digest and record.get('fps')==fps and
            isinstance(values,list) and values and all(type(v) in (int,float) and 0<=v<=1 for v in values)):
            return values
    cache = Path(str(path) + f'.env{fps:.0f}.json')
    if cache.exists() and cache.stat().st_mtime >= Path(path).stat().st_mtime:
        return json.loads(cache.read_text(encoding='utf-8'))
    import numpy as np
    import torchaudio
    x, sr = torchaudio.load(str(path))
    x = x.mean(0).numpy()
    hop = int(sr / fps)
    n = max(1, len(x) // hop)
    rms = np.array([float(np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2))) for i in range(n)])
    db = 20 * np.log10(rms + 1e-9)
    lo, hi = np.percentile(db, 20), np.percentile(db, 95)
    env = np.clip((db - lo) / max(1e-6, hi - lo), 0, 1) ** 1.4
    out = [round(float(v), 4) for v in env]
    cache.write_text(json.dumps(out), encoding='utf-8')
    return out


class Client:
    def __init__(self, server):
        self.server = server.rstrip('/')

    def _post(self, path, payload):
        req = urllib.request.Request(self.server + path,
                                     data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=2.0) as r:
            return json.loads(r.read().decode('utf-8'))

    def config(self):
        with urllib.request.urlopen(self.server + '/api/config', timeout=3.0) as r:
            return json.loads(r.read().decode('utf-8'))

    def frame(self, positions):
        return self._post('/api/control', {'action': 'frame',
                                           'positions': [round(v, 4) for v in positions], 'duration': 0})


def load_vecs(timeline, client):
    cfg = client.config()
    presets = {p['name']: p['positions'] for p in cfg['presets']}
    neutral = cfg['neutral']
    for c in timeline['cues']:
        if c.get('positions'):
            c['_vec'] = c['positions']
        else:
            inten = c.get('intensity', 1.0)
            c['_vec'] = [a + (b - a) * inten for a, b in zip(neutral, presets[c['name']])]
    return timeline


def base_at(keys, t):
    if t <= keys[0][0]:
        return keys[0][1]['_vec']
    for i in range(len(keys) - 1):
        a_t, a = keys[i]
        b_t, b = keys[i + 1]
        if a_t <= t < b_t:
            dur = max(0.3, b.get('duration', 0.8))
            span = min(dur, max(0.05, b_t - a_t))
            p = (t - a_t) / span
            if p >= 1:
                return b['_vec']
            k = ease_out_back(p)
            return [x + (y - x) * k for x, y in zip(a['_vec'], b['_vec'])]
    return keys[-1][1]['_vec']


def iter_frames(timeline, env, *, target_gaze_yaw=0.0, target_gaze_pitch=0.0, seconds=0.0):
    """Render the upstream director unchanged on a deterministic 30fps clock."""
    keys = [(c['t'], c) for c in timeline['cues']]
    total = seconds or timeline['duration']
    rng = random.Random(20261129)
    next_blink, blink_t = 2.0, None
    next_saccade, saccade = 1.0, [0.0, 0.0]
    jaw_now, gaze_yaw, gaze_pitch = 0.0, 0.0, 0.0

    for step in range(int(total * FPS) + 1):
        t = step / FPS
        # 注视：目标 + 极慢漂移；一阶滞后让眼睛先到、脖子后到
        tgt_yaw = max(-1, min(1, target_gaze_yaw + 0.02 * math.sin(2 * math.pi * 0.07 * t)))
        tgt_pitch = max(-1, min(1, target_gaze_pitch + 0.015 * math.sin(2 * math.pi * 0.05 * t + 1.1)))
        gaze_yaw += (tgt_yaw - gaze_yaw) * 0.25
        gaze_pitch += (tgt_pitch - gaze_pitch) * 0.20

        # 下颌：包络 → 平滑（快开慢合）
        if env:
            raw = env[min(len(env) - 1, int(t * FPS))]
            coef = 1 - math.exp(-(1 / FPS) / (JAW_ATTACK if raw > jaw_now else JAW_RELEASE))
            jaw_now += (raw - jaw_now) * coef
            jaw = jaw_now * JAW_MAX
        else:
            jaw = 0.0

        frame = []
        for i in range(32):
            g = CHANNEL_GROUP[i]
            delay = GROUP_DELAY_MS.get(g, 0) / 1000.0
            v = base_at(keys, max(0.0, t - delay))[i]

            if g == 'brow':
                v += 0.008 * math.sin(2 * math.pi * BREATH_HZ * t + i)
            elif g == 'neck':
                v += 0.004 * math.sin(2 * math.pi * BREATH_HZ * t)
                v += 0.30 * gaze_yaw          # 头跟三分之一，眼跟全部
            elif g == 'eye':
                if i in (4, 5):
                    v += 0.70 * gaze_yaw + saccade[0]
                elif i == 6:
                    v += 0.70 * gaze_pitch + saccade[1]
            elif g == 'mouth':
                if i in (24, 25):             # 下颌
                    v = max(v, jaw)
                elif i in (13, 17):           # 上下唇，跟随下颌一点点
                    v = max(v, jaw * 0.35)

            if blink_t is not None:
                b = blink_t
                k = b / 0.09 if b < 0.09 else (1 - (b - 0.09) / 0.12 if b < 0.21 else 0.0)
                if i in (8, 9):
                    v = v + (0.92 - v) * k
                if i in (10, 11):
                    v = v + (0.85 - v) * k

            frame.append(max(0.0, min(1.0, v)))

        yield t, frame

        if blink_t is not None:
            blink_t += 1 / FPS
            if blink_t > 0.21:
                blink_t = None
                next_blink = t + rng.uniform(2.5, 6.0)
        elif t >= next_blink:
            blink_t = 0.0
        if t >= next_saccade:
            saccade = [rng.uniform(-0.03, 0.03), rng.uniform(-0.018, 0.018)]
            next_saccade = t + rng.uniform(1.6, 3.8)



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='http://127.0.0.1:8091')
    ap.add_argument('--timeline', default=str(TIMELINE))
    ap.add_argument('--audio', default=str(AUDIO))
    ap.add_argument('--seconds', type=float, default=0)
    ap.add_argument('--gaze-yaw', type=float, default=0.0, help='-1..1 归一化；正数=向一侧')
    ap.add_argument('--gaze-pitch', type=float, default=0.0, help='-1..1 归一化；正数=向上')
    ap.add_argument('--no-jaw', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--record', default='')
    a = ap.parse_args()

    timeline = json.loads(Path(a.timeline).read_text(encoding='utf-8'))
    client = Client(a.server)
    timeline = load_vecs(timeline, client)
    total = a.seconds or timeline['duration']

    env = [] if a.no_jaw else envelope(a.audio, FPS)

    rows = []
    t0 = time.monotonic()
    for t, frame in iter_frames(timeline, env, target_gaze_yaw=a.gaze_yaw,
                                target_gaze_pitch=a.gaze_pitch, seconds=total):
        time.sleep(max(0.0, t - (time.monotonic() - t0)))
        if not a.dry_run:
            try:
                client.frame(frame)
            except Exception as e:
                print(f'[warn] {t:.2f}s: {e}')
        if a.record:
            rows.append([round(t, 3)] + [round(v, 4) for v in frame])

    if a.record and rows:
        with open(a.record, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['t'] + [f'c{i}' for i in range(32)])
            w.writerows(rows)
        print(f'recorded {len(rows)} frames -> {a.record}')
    print('done')


if __name__ == '__main__':
    main()
