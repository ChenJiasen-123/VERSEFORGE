"""Build a repeatable, isolated video comparison program; never drives hardware."""
import array
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from performance.program import BODY_CHANNELS, SCHEMA, file_hash, load_program, wav_data, write_json, audio_envelope
from performance.body_program import compile_body_program, validate_body_profile

OUT = ROOT / 'var/programs/simulator-comparison-20261130-v1'
WORK = ROOT / 'var/simulator-comparison/20261130-v1'
SDK = Path(r'C:\Users\Linza\Documents\sdk(2)(1)\sdk\hal_gateway_dispatch')
spec = importlib.util.spec_from_file_location('comparison_face', SDK / 'face_simulator/model.py')
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)
neutral = model.neutral()

# Left/right always refer to the robot. No autonomous gaze, blink or breathing.
tests = [
    ('外眉抬起', {0: .7, 1: .7}, {}),
    ('内眉抬起', {2: .7, 3: .7}, {}),
    ('右上眼睑', {8: .65}, {}),
    ('左上眼睑', {9: .65}, {}),
    ('眼球横向正向', {4: .65, 5: .65}, {}),
    ('眼球横向反向', {4: .35, 5: .35}, {}),
    ('眼球纵向正向', {6: .65}, {}),
    ('眼球纵向反向', {6: .35}, {}),
    ('嘴角微笑', {20: .75, 22: .75, 21: .4, 23: .4}, {}),
    ('下颌小幅张开', {24: .15, 25: .15}, {}),
    ('下颌较大张开', {24: .3, 25: .3}, {}),
    ('左臂抬放', {}, {'left_1': .55}),
    ('右臂抬放', {}, {'right_1': .55}),
    ('左臂旋转', {}, {'left_2': .55}),
    ('右臂旋转', {}, {'right_2': .55}),
    ('左肘屈伸', {}, {'left_3': .55}),
    ('右肘屈伸', {}, {'right_3': .55}),
    ('左手旋转', {}, {'left_4': .55}),
    ('右手旋转', {}, {'right_4': .55}),
    ('腰部正向', {}, {'waist': .55}),
    ('腰部反向', {}, {'waist': .45}),
]

def main():
    if OUT.exists():
        raise ValueError('Use a new version directory; comparison packages are immutable')
    WORK.mkdir(parents=True, exist_ok=True)
    labels = [{'at': 0., 'text': '对拍测试，保持正面录像。三，二，一。'}]
    segments, clips, movements = [], [], []
    def pose(at, changes, ident):
        clips.append({'id': ident, 'kind': 'pose', 'at': at, 'duration_s': 1., 'positions': changes})
    pose(0, {}, 'initial-neutral')
    for index, (name, face, body) in enumerate(tests, 1):
        start = 8. + (index - 1) * 7.
        labels.append({'at': start + .1, 'text': f'{index}，{name}。'})
        target = neutral[:]
        for channel, value in face.items():
            target[channel] = value
        if face:
            movements.extend([(start + 3., target), (start + 5.5, neutral[:])])
        if body:
            pose(start + 3., body, f'test-{index:02d}-move')
            pose(start + 5.5, {}, f'test-{index:02d}-return')
        segments.append({'id': index, 'name': name, 'start_s': start, 'move_s': start + 3.,
                         'hold_s': start + 4., 'return_s': start + 5.5, 'end_s': start + 7.,
                         'face_targets': face, 'body_targets': body})
    combined = 8. + len(tests) * 7.
    labels.extend([{'at': combined, 'text': '二十二，声音表情动作联动。'},
                   {'at': combined + 3., 'text': '啊，一，乌。你好，今天我们一起测试。'},
                   {'at': combined + 12., 'text': '测试结束。请保留原声视频。'}])
    pose(combined + 3, {'left_3': .55, 'right_3': .55}, 'combined-arms')
    pose(combined + 10, {}, 'combined-return')
    duration = combined + 16.
    write_json(WORK / 'speech.json', labels)
    # Offline Windows voice; no paid synthesis or network calls.
    powershell = r'''
Add-Type -AssemblyName System.Speech
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$speaker.SelectVoice('Microsoft Huihui Desktop')
$speaker.Rate = 2
$speaker.Volume = 70
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
$items = Get-Content -LiteralPath (Join-Path $args[0] 'speech.json') -Raw -Encoding UTF8 | ConvertFrom-Json
try {
 for ($i=0; $i -lt $items.Count; $i++) {
  $speaker.SetOutputToWaveFile((Join-Path $args[0] ("speech-{0:D2}.wav" -f $i)), $format)
  $speaker.Speak($items[$i].text)
 }
} finally { $speaker.Dispose() }
'''
    script = WORK / 'synthesize.ps1'
    script.write_text(powershell, encoding='utf-8-sig')
    if not all((WORK / f'speech-{i:02d}.wav').is_file() for i in range(len(labels))):
        subprocess.run(['powershell.exe', '-NoProfile', '-File', str(script), str(WORK)], check=True)
    samples = array.array('h', [0]) * int(duration * 16000)
    def mix(at, values):
        start = round(at * 16000)
        for i, value in enumerate(values):
            samples[start+i] = max(-32768, min(32767, samples[start+i] + value))
    for i, label in enumerate(labels):
        pcm, meta = wav_data(WORK / f'speech-{i:02d}.wav')
        if i and i <= len(tests) and meta['duration_s'] > 2.8:
            raise ValueError(f'Label overlaps movement: {label}')
        mix(label['at'], array.array('h', pcm))
    for t in [7., *[s['move_s'] for s in segments], combined + 3.]:
        mix(t, [int(4500 * math.sin(2*math.pi*1000*i/16000) * math.sin(math.pi*i/1280)**2) for i in range(1280)])
    OUT.joinpath('audio').mkdir(parents=True)
    OUT.joinpath('tracks').mkdir()
    audio_path = OUT / 'audio/robot.wav'
    with wave.open(str(audio_path), 'wb') as w:
        w.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        w.writeframes(samples.tobytes())
    pcm, meta = wav_data(audio_path)
    env = audio_envelope(pcm, 16000)
    frames, old, target, since, cursor = [], neutral[:], neutral[:], -1., 0
    for step in range(int(duration*30)):
        t = step/30
        if cursor < len(movements) and t >= movements[cursor][0]:
            old, target, since = target[:], movements[cursor][1], movements[cursor][0]
            cursor += 1
        fraction = max(0, min(1, t-since))
        k = fraction*fraction*(3-2*fraction)
        frame = [a+(b-a)*k for a,b in zip(old,target)]
        if combined+3 <= t < combined+10:
            frame[24] = frame[25] = .3 * env[min(len(env)-1, int(t*30))]
            frame[20] = frame[22] = .65
        frames.append({'t': round(t,6), 'positions': [round(v,6) for v in frame]})
    body_input = {'schema_version': 'vf-body-authoring-1', 'neck_owner': 'body', 'clips': clips}
    profile = validate_body_profile()
    profile['limits'] = [[.45,.55] for _ in BODY_CHANNELS]
    anchors = {'program.start': 0., 'audio.end': duration}
    body = compile_body_program(body_input, anchors, duration, profile)
    lines = [row['text'] for row in labels]
    title = '模拟器正面对拍 v1 · 22 项 · 单部位与三轨联动'
    write_json(OUT/'poem.json', {'title': title, 'lines': lines})
    write_json(OUT/'timeline.json', {'anchors': anchors, 'body': body_input,
        'face': {'duration': duration, 'lines': lines, 'onsets': [row['at'] for row in labels], 'cues': []},
        'comparison': {'segments': segments, 'combined_s': combined, 'transition_s': 1.}})
    write_json(OUT/'face_presets.json', {'neutral': neutral, 'presets': model.PRESETS})
    write_json(OUT/'tracks/face.json', {'frames': frames})
    write_json(OUT/'tracks/body.json', body)
    manifest = {'schema': SCHEMA, 'title': title, 'duration_s': duration, 'fps': 30.,
        'body_sha256': hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest(),
        'audio': {'path': 'audio/robot.wav', **meta}, 'tracks': {'face': 'tracks/face.json', 'body': 'tracks/body.json'},
        'hardware': {'reviewed_for_hardware': False, 'body_enabled': True, 'head_profile': model.load_profile()['profile']},
        'provenance': {'generator': str(Path(__file__).relative_to(ROOT)), 'generator_sha256': file_hash(__file__),
                       'autonomous_face_layers': False, 'physical_sync_verified': False}}
    manifest['assets'] = {p.relative_to(OUT).as_posix(): file_hash(p) for p in sorted(OUT.rglob('*')) if p.is_file()}
    write_json(OUT/'program_manifest.json', manifest)
    program = load_program(OUT)
    guide = ['正面固定机位，覆盖头顶、双手、腰部；保留原声，不剪辑、不镜像。',
             '左右以机器人自身为准；每段报号，提示音处开始变化，保持后回位。',
             '身体仅在归一化中位 ±0.05 内探测；小行程不能用于推算满量程。',
             '颈部固定，避免面部与身体两路同时写颈部；本轮不测转头。']
    guide += [f"{s['start_s']:6.1f}s  {s['id']:02d} {s['name']} / 动作 {s['move_s']:.1f}s / 回位 {s['return_s']:.1f}s" for s in segments]
    guide += [f'{combined:.1f}s  22 声音表情动作联动', f'{duration:.1f}s  结束']
    (WORK/'拍摄与时间表.txt').write_text('\n'.join(guide), encoding='utf-8-sig')
    print(json.dumps({'program': str(OUT), 'duration_s': duration, 'face_frames': len(frames),
                      'body_events': len(body['events']), 'verified': bool(program)}, ensure_ascii=False))

if __name__ == '__main__':
    main()
