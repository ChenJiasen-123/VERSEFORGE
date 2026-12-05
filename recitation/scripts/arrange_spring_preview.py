"""Compile the approved spring recording into an offline rehearsal package."""
import array
import copy
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from performance.program import (SCHEMA, audio_envelope, file_hash, load_program,
                                 read_json, wav_data, write_json)
from performance.body_program import compile_body_program


def main():
    source = ROOT / 'var/cloud-deploy/listening-spring'
    template = ROOT / 'var/programs/jianggan-face-native-v1'
    out = ROOT / 'var/programs/spring-approved-20261203'
    if out.exists():
        raise RuntimeError('Existing programs are immutable; choose a new directory')
    expected = '4717767ba81cb42d50272ec832439e3b4832ac8083cc2e5fc70728dfcc67f455'
    assert file_hash(source / 'poem_full.wav') == expected
    rows = read_json(source / 'timing.json')
    chunks = []
    for i, row in enumerate(rows):
        with wave.open(str(source / f'segments/seg_{i:02}.wav')) as w:
            rate = w.getframerate()
            chunks += [w.readframes(w.getnframes()), b'\0\0' * int(rate * row['gap_s'])]
    with wave.open(str(source / 'poem_full.wav')) as w:
        assert b''.join(chunks) == w.readframes(w.getnframes())
    (out / 'audio').mkdir(parents=True)
    (out / 'tracks').mkdir()
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(source / 'poem_full.wav'),
                    '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le',
                    str(out / 'audio/robot.wav')], check=True)
    pcm, meta = wav_data(out / 'audio/robot.wav')
    duration = meta['duration_s']
    cfg = read_json(template / 'face_presets.json')
    neutral = cfg['neutral']
    # Audio energy determines speech onset/offset inside each original take.
    with wave.open(str(out / 'audio/robot.wav')) as w:
        samples = array.array('h', w.readframes(w.getnframes()))
    onsets, ends = [], []
    for row in rows:
        active = []
        for frame in range(int(row['start_s'] * 24000), min(len(samples), int(row['end_s'] * 24000)), 480):
            block = samples[frame:frame + 480]
            if sum(v*v for v in block) / max(1, len(block)) > 60**2:
                active.append(frame / 24000)
        onsets.append(active[0] if active else row['start_s'])
        ends.append(min(row['end_s'], active[-1] + .02) if active else row['end_s'])
    # Restrained expression arcs: warmth, playful discovery, unfolding landscape,
    # quiet listening, offering, then inward longing. Not one gesture per word.
    names = ['轻声挽留','靠近与陪伴','打捞记忆','望向云朵','春日暖意','细看蚂蚁',
             '远山来风','草地铺展','风来到这里','等待邮差','听见铃声','园子与布谷鸟',
             '阳光倒影','土壤雨季','把春天送给你','收回动作，留下想念']
    cues = []
    for i, row in enumerate(rows):
        v = list(neutral)
        warm = .09 if i < 14 else (.13 if i == 14 else .035)
        brow = .045 if i not in (3, 6, 11, 14, 15) else .085
        for k in (0, 1): v[k] += brow
        for k in (2, 3): v[k] += .025 if i != 15 else .065
        for k in (20, 22): v[k] += warm
        for k in (21, 23): v[k] += warm * .4
        cues.append({'t': max(0, row['start_s'] - .15), 'duration': 1.2,
                     'kind': 'custom', 'note': names[i], 'positions': v})
    cues[0]['t'] = 0
    timeline = {'audio': 'audio/robot.wav', 'duration': duration,
                'onsets': onsets, 'ends': ends, 'lines': [r['text'] for r in rows],
                'line_end': ends[-1], 'cues': cues}
    spec = importlib.util.spec_from_file_location('spring_director', ROOT / 'recitation/scripts/face_director2.py')
    director = importlib.util.module_from_spec(spec); spec.loader.exec_module(director)
    rendered = copy.deepcopy(timeline)
    for cue in rendered['cues']: cue['_vec'] = cue['positions']
    frames = []
    for t, v in director.iter_frames(rendered, audio_envelope(pcm, 24000), seconds=duration):
        v[26:29] = neutral[26:29]
        frames.append({'t': round(t, 6), 'positions': [round(x, 6) for x in v]})
    anchors = {'program.start': 0., 'program.end': duration, 'audio.end': duration, 'poem.end': ends[-1]}
    anchors.update({f'line.{i+1}.start': t for i, t in enumerate(onsets)})
    authored = {'schema_version': 'vf-body-authoring-1', 'neck_owner': 'body', 'clips': [],
                'note': 'Offline preview only. Broad phrase gestures, original audio timing retained.'}
    # Small source-channel values suit the simulator's adjustable observation gain.
    gestures = [(0,{6:.035,8:.025,9:.02}), (2,{0:.025,2:.035,3:-.02}),
                (3,{6:.045,8:.035,9:.025}), (4,{0:.03,6:.03,2:.02,8:.02}),
                (6,{0:.04,2:.035,3:-.015}), (7,{0:.035,6:.035,2:.04,8:.04}),
                (9,{6:.025,8:.035,9:.035}), (11,{0:.04,6:.04,2:.035,8:.035}),
                (14,{6:.045,8:.045,9:.035})]
    for j, (i, offsets) in enumerate(gestures):
        peak = [.5] * 10
        for k, delta in offsets.items(): peak[k] += delta
        authored['clips'].append({'id': f'spring-{i+1:02}', 'kind': 'gesture',
            'at': {'anchor': f'line.{i+1}.start', 'offset_s': 0},
            'prepare_s': .8, 'stroke_s': 1.1, 'hold_s': .9, 'retract_s': 1.4,
            'prepare': [.5 + (v-.5)*.2 for v in peak], 'peak': peak, 'retract': [.5]*10})
    profile = read_json(template / 'tracks/body.json')['profile']
    body = compile_body_program(authored, anchors, duration, profile)
    title = '留住春天 · 已认可 baseline 编排'
    lines = timeline['lines']
    write_json(out / 'poem.json', {'title': title, 'lines': lines})
    write_json(out / 'timeline.json', {'anchors': anchors, 'face': timeline, 'body': authored})
    write_json(out / 'face_presets.json', cfg)
    write_json(out / 'tracks/face.json', {'frames': frames})
    write_json(out / 'tracks/body.json', body)
    manifest = {'schema': SCHEMA, 'title': title, 'duration_s': duration, 'fps': 30.,
        'body_sha256': hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest(),
        'audio': {'path': 'audio/robot.wav', **meta},
        'hardware': {'reviewed_for_hardware': False, 'body_enabled': True,
                     'note': '仅模拟器编排，未标定实机。'},
        'tracks': {'face': 'tracks/face.json', 'body': 'tracks/body.json'},
        'provenance': {'source_audio_sha256': expected, 'approved_baseline': 'modern-poem-baseline-20261202',
            'audio_processing': '22050 to 24000 Hz PCM resampling only; no stretch, synthesis, cuts or gain changes',
            'timing': 'Exact original segment PCM concatenation verified; segment gaps preserved; energy-derived speech bounds',
            'face': 'Audio-envelope jaw, deterministic blink/gaze and authored brow/corner arcs; approximate mouth, not phoneme alignment',
            'physical_sync_verified': False}}
    manifest['assets'] = {p.relative_to(out).as_posix(): file_hash(p) for p in sorted(out.rglob('*')) if p.is_file()}
    write_json(out / 'program_manifest.json', manifest)
    result = load_program(out)
    print(json.dumps({'path': str(out), 'duration_s': duration, 'face_frames': len(frames),
                      'body_events': len(body['events']), 'source_verified': True}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
