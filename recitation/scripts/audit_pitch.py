"""Soft pitch-range comparison. This tool never changes audio."""
import argparse
import json
import sys
from pathlib import Path
from common import ROOT, activate_runtime, read_json


def measure(path):
    import librosa
    import numpy as np
    audio, rate = librosa.load(str(path), sr=16000)
    f0, voiced, probability = librosa.pyin(audio, fmin=75, fmax=650, sr=rate,
                                         frame_length=1024, hop_length=160)
    rms = librosa.feature.rms(y=audio, frame_length=1024, hop_length=160)[0]
    valid = voiced & (probability >= .55) & np.isfinite(f0) & (rms > max(.002, float(max(rms))*.025))
    if int(np.count_nonzero(valid)) < 15:
        raise ValueError('Not enough confident voiced frames; do not judge the range from this file')
    values = np.percentile(f0[valid], [5, 10, 50, 90, 95])
    return {'voiced_frames': int(np.count_nonzero(valid)),
            'hz': dict(zip(['p05', 'p10', 'median', 'p90', 'p95'], map(float, values))),
            'central_80_percent_semitones': float(12*np.log2(values[3]/values[1]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', required=True)
    parser.add_argument('--reference', default='combined', choices=['combined', 'line01', 'line02', 'line03', 'line04'])
    parser.add_argument('--output')
    parser.add_argument('--runtime-ready', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    path = Path(args.audio).resolve()
    output = Path(args.output).resolve() if args.output else None
    activate_runtime(__file__, sys.argv[1:])
    import math
    observation = measure(path)
    baseline = read_json(ROOT / 'configs/pitch-baseline.json')['measurements'][args.reference]
    delta = 12 * math.log2(observation['hz']['median'] / baseline['hz']['median'])
    result = {'audio': str(path), 'observed': observation, 'baseline': baseline,
              'median_difference_semitones': delta,
              'range_warning': abs(delta) > 2 or observation['hz']['p95'] > baseline['hz']['p95']*2**(2/12)
                               or observation['hz']['p05'] < baseline['hz']['p05']/2**(2/12),
              'meaning': 'soft comparison only; different texts change pitch statistics; no audio was modified'}
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
