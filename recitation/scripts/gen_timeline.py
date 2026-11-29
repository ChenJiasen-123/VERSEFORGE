import sys
"""Generate an expression timeline aligned to the actual performance master."""
import json
from pathlib import Path

import numpy as np
import torchaudio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

AUDIO = paths.AUDIO_24K
OUT_DIR = paths.ROOT / 'stage'

LINES = ['孤灯照壁夜初凉', '细雨侵阶湿旧常', '雁去衡阳无寄字', '书来蓟北有余霜',
         '经年别梦迷烟水', '几度秋声到草堂', '欲寄寒衣裁又止', '灯前细字不成杭']

NEUTRAL = [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.2, 0.2, 0.5, 0.5, 0.2, 0.5, 0.0, 0.2,
           0.2, 0.5, 0.0, 0.2, 0.5, 0.2, 0.5, 0.2, 0.0, 0.0, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]


def frame(**over):
    f = list(NEUTRAL)
    for idx, val in over.items():
        f[int(idx)] = val
    return f


def measure():
    x, sr = torchaudio.load(str(AUDIO))
    x = x.mean(0).numpy()
    n = int(0.02 * sr)
    db = 20 * np.log10(np.sqrt(np.mean(x[:len(x) // n * n].reshape(-1, n) ** 2, axis=1)) + 1e-12)
    quiet = db < -45
    runs, st = [], None
    for i, q in enumerate(quiet):
        if q and st is None:
            st = i
        elif not q and st is not None:
            if (i - st) * n / sr >= 1.5:
                runs.append((st * n / sr, i * n / sr))
            st = None
    onsets = [round(b, 2) for a, b in runs if b > 1.0]
    last = x[int(onsets[-1] * sr):]
    loud = np.where(np.abs(last) > 0.01)[0]
    line_end = round(onsets[-1] + loud[-1] / sr, 2) if len(loud) else onsets[-1]
    return onsets, line_end, round(len(x) / sr, 2)


def main():
    onsets, line_end, total = measure()

    look_far = frame(**{'6': 0.72, '0': 0.56, '1': 0.56, '2': 0.46, '3': 0.46,
                        '8': 0.16, '9': 0.16, '20': 0.42, '22': 0.42})
    eyes_low = frame(**{'6': 0.36, '0': 0.42, '1': 0.42, '2': 0.62, '3': 0.62,
                        '8': 0.58, '9': 0.58, '20': 0.38, '22': 0.38})
    glance_side = frame(**{'4': 0.62, '5': 0.62, '6': 0.48, '0': 0.54, '1': 0.54,
                           '2': 0.52, '3': 0.52, '20': 0.44, '22': 0.44})
    head_down = frame(**{'6': 0.32, '8': 0.72, '9': 0.72, '0': 0.4, '1': 0.4,
                         '2': 0.64, '3': 0.64, '28': 0.46, '20': 0.36, '22': 0.36})

    cues = [
        (0.0, 'preset', {'name': '自然', 'intensity': 1.0}, 0.6, '开场静止，等观众安静'),
        (1.2, 'preset', {'name': '难过', 'intensity': 0.30}, 2.0, '入戏：眉内侧轻收'),
        (onsets[0], 'preset', {'name': '难过', 'intensity': 0.45}, 1.2, '孤灯照壁：克制的沉'),
        (onsets[1], 'preset', {'name': '难过', 'intensity': 0.62}, 1.4, '细雨侵阶：再压一层'),
        (round(onsets[2] - 0.35, 2), 'frame', {'positions': look_far}, 1.1, '雁去衡阳：抬头远望'),
        (onsets[3], 'preset', {'name': '难过', 'intensity': 0.58}, 1.2, '书来蓟北：视线落回'),
        (round(onsets[4] - 0.40, 2), 'frame', {'positions': eyes_low}, 1.6, '经年别梦：眼睑半垂'),
        (onsets[5], 'preset', {'name': '难过', 'intensity': 0.50}, 1.3, '几度秋声：微睁、叹息'),
        (round(onsets[6] - 0.30, 2), 'frame', {'positions': glance_side}, 1.2, '欲寄寒衣：目光移开'),
        (round(onsets[7] - 0.30, 2), 'frame', {'positions': head_down}, 2.0, '灯前细字：低头收束'),
        (round(line_end + 0.8, 2), 'preset', {'name': '自然', 'intensity': 1.0}, 2.5, '留白中回到自然'),
    ]

    data = {
        'audio': '秋夜有寄-舞台版3.mp3',
        'duration': total,
        'onsets': onsets,
        'lines': LINES,
        'line_end': line_end,
        'channels': ['eyebrow_r_outer', 'eyebrow_l_outer', 'eyebrow_r_inner', 'eyebrow_l_inner',
                     'eye_r_yaw', 'eye_l_yaw', 'eye_pitch', '-', 'eyelid_r_upper', 'eyelid_l_upper',
                     'eyelid_r_downer', 'eyelid_l_downer', 'lip_up_r', 'lip_up_c', 'lip_up_out_c',
                     'lip_up_l', 'lip_down_r', 'lip_down_c', 'lip_down_out_c', 'lip_down_l',
                     'smile_r', 'lip_corner_r', 'smile_l', 'lip_corner_l', 'jaw_r', 'jaw_l',
                     'gimbal_r', 'gimbal_l', 'neck_yaw', '-', '-', '-'],
        'cues': [{'t': t, 'kind': k, 'duration': d, **params, 'note': note}
                 for t, k, params, d, note in cues],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'face_timeline.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')

    print('onsets', onsets)
    print('line_end', line_end, 'total', total)
    for c in data['cues']:
        label = c.get('name') or 'frame'
        print(f"{c['t']:6.2f}s  {label:<3} {c['duration']:.1f}s  {c['note']}")


if __name__ == '__main__':
    main()
