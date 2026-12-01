"""Cache audio-envelope alignment and a small keyframe sheet; never edit recordings."""
import argparse
import json
from pathlib import Path
import wave

import av
import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy import signal

ROOT = Path(__file__).resolve().parents[2]


def envelope(samples):
    filtered = signal.sosfiltfilt(signal.butter(3, [200, 3000], btype='bandpass', fs=16000, output='sos'), samples)
    blocks = filtered[:len(filtered)//160*160].reshape(-1, 160)
    return signal.convolve(np.sqrt(np.mean(blocks*blocks, axis=1)), np.ones(3)/3, mode='same')


def analyze(video, program, out, onsets, samples):
    out.mkdir(parents=True, exist_ok=True)
    cache = out/'audio-envelope.npy'
    if not cache.exists():
        with av.open(str(video)) as container:
            audio = np.zeros(round(container.duration/av.time_base*16000)+16000, dtype=np.float32)
            resampler = av.AudioResampler(format='fltp', layout='mono', rate=16000)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    part = converted.to_ndarray().ravel()
                    start = round(float(converted.pts*converted.time_base)*16000)
                    if start < 0:
                        part = part[-start:]; start = 0
                    audio[start:start+len(part)] = part[:len(audio)-start]
            np.save(cache, envelope(audio))
    recorded = np.load(cache)
    with wave.open(str(program/'audio/robot.wav'), 'rb') as stream:
        assert stream.getframerate() == 16000
        reference = envelope(np.frombuffer(stream.readframes(stream.getnframes()), '<i2').astype(float)/32768)
    windows = []
    for onset in onsets:
        snippet = reference[round(onset*100):round((onset+2.9)*100)]
        scores = []
        for offset in np.arange(-10, 5, .01):
            start = round((onset+offset)*100)
            part = recorded[start:start+len(snippet)] if start >= 0 else []
            if len(part) == len(snippet) and np.std(part) > 1e-8:
                scores.append((float(np.corrcoef(part, snippet)[0, 1]), float(offset)))
        score, offset = max(scores)
        windows.append({'reference_s':onset, 'offset_s':round(offset, 3), 'correlation':round(score, 4)})
    strong = [w for w in windows if w['correlation'] >= .7]
    if len(strong) < 2:
        raise ValueError('At least two independent strong speech matches required')
    offset = float(np.median([w['offset_s'] for w in strong]))
    for window in windows:
        window['accepted'] = window['correlation'] >= .7 and abs(window['offset_s']-offset) < .15
    result = {'video':str(video), 'program':str(program), 'offset_s':round(offset, 3), 'windows':windows,
              'maximum_window_deviation_s':round(max(abs(w['offset_s']-offset) for w in windows if w['accepted']), 3),
              'basis':'independent band-limited speech-envelope windows; not actuator latency'}
    (out/'voice-alignment.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    cap = cv2.VideoCapture(str(video))
    sheet = Image.new('RGB', (3*300, ((len(samples)+2)//3)*555), '#eeeeee')
    draw = ImageDraw.Draw(sheet)
    for index, (label, reference_s) in enumerate(samples):
        video_s = reference_s+offset
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0, video_s)*1000)
        ok, frame = cap.read()
        if not ok:
            continue
        cv2.imwrite(str(out/(label+'.jpg')), frame)
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        image.thumbnail((300, 530))
        x, y = index % 3*300, index//3*555
        sheet.paste(image, (x, y+25))
        draw.text((x+4, y+5), f'{label}: P{reference_s:.1f} V{video_s:.2f}', fill='black')
    cap.release()
    sheet.save(out/'keyframes.jpg')
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('capture', choices=['full', 'waist'])
    args = parser.parse_args()
    base = Path('C:/Users/Linza/Documents/xwechat_files/wxid_x1xhd0a3fqde22_943d/msg/video/2026-11')
    if args.capture == 'full':
        analyze(base/'fdc42b98f96de7c8e8ea1d0eeecdbeca.mp4', ROOT/'var/programs/simulator-comparison-upper-full-20261130-v4',
                ROOT/'var/simulator-comparison/video-fdc42b98', [8+21*k for k in range(8)],
                [('neutral', 5)]+[(f'{k+1:02d}-{phase}', 8+21*k+delta) for k in range(8) for phase, delta in [('low', 8.5), ('high', 15.), ('return', 20.7)]])
    else:
        analyze(base/'730a70b7c4efd6a46f09b16ec6a18655.mp4', ROOT/'var/programs/simulator-comparison-shoulder-waist-20261130-v1',
                ROOT/'var/simulator-comparison/video-730a70b7', [8, 29, 50],
                [('neutral', 7)]+[(f'{k+1:02d}-{phase}', 8+21*k+delta) for k in range(2) for phase, delta in [('low', 8.5), ('high', 15.), ('return', 20.7)]]+
                [('waist-probe-low', 57), ('waist-probe-high', 63), ('waist-low', 71), ('waist-high', 80), ('waist-return', 86)])
