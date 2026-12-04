"""Named GPU recitation presets for the console's explicit audio controls."""
import json
from pathlib import Path
import shlex
import wave

from poetry_agent.audio_pcm import convert_wav
from . import cangwu_audio as cw
from .program import file_hash
from .recitation_options import normalize_options, request_payload, VOICES, SPEEDS

GENERATE = r'''
import importlib.util,json,pathlib,sys
script,request_path,out=sys.argv[1:]
spec=importlib.util.spec_from_file_location('gpu_recitation',script)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
request=json.loads(pathlib.Path(request_path).read_text(encoding='utf-8'))
pathlib.Path(out).mkdir(parents=True,exist_ok=True)
result=module.generate(request,out)
result['out_dir']=out
result['segments']=[s['text'] for s in request['overrides']['segments']]
print(json.dumps(result,ensure_ascii=False))
'''

# Measure the samples actually retained by recitation.py's trim_tail. This is
# line-level measurement, not invented character/phoneme timestamps.
MEASURE = r'''
import array,hashlib,json,math,pathlib,sys,wave
root=pathlib.Path(sys.argv[1]);request=json.loads((root/'request.json').read_text())
take=root/'take';manifest=json.loads((take/'manifest.json').read_text())
def pcm(p):
    with wave.open(str(p)) as w:
        assert w.getnchannels()==1 and w.getsampwidth()==2 and w.getframerate()==22050
        rate=w.getframerate();frames=w.getnframes();data=array.array('h',w.readframes(frames))
    if sys.byteorder!='little':data.byteswap()
    return data,rate
full,rate=pcm(take/'full.wav');offset=0;lines=[]
for i,seg in enumerate(manifest['segments']):
    samples,sr=pcm(take/f'seg{i:02d}.wav');frame=int(sr*.02)
    levels=[math.sqrt(sum(x*x for x in samples[j:j+frame])/frame)/32768
            for j in range(0,len(samples)-frame+1,frame)]
    tail=[j for j,v in enumerate(levels) if v>10**(-50/20)]
    kept=min(len(samples),(tail[-1]+1)*frame+int(sr*.06)) if tail else len(samples)
    speech=[j for j,v in enumerate(levels) if v>10**(-45/20) and j*frame<kept]
    if not speech:raise ValueError('No measured speech in a line')
    lines.append({'text':seg['text'],'start_s':(offset+speech[0]*frame)/sr,
                  'end_s':(offset+min(kept,(speech[-1]+1)*frame))/sr,
                  'segment_start_s':offset/sr,'segment_end_s':(offset+kept)/sr})
    offset+=kept
    if i<len(manifest['segments'])-1:offset+=int(sr*seg['gap'])
assert abs(offset-len(full))<=2,'Generated audio does not match retained segment lengths'
stdout=(root/'generation.log').read_text(errors='replace').splitlines()
actual=None
for line in reversed(stdout):
    try:
        data=json.loads(line)
        if isinstance(data,dict) and 'params' in data:actual=data;break
    except ValueError:pass
if actual is None:raise ValueError('Missing generation receipt')
paths=['full.wav','full_lufs.wav','manifest.json','timeline_chars.json']
files={name:{'bytes':(take/name).stat().st_size,'sha256':hashlib.sha256((take/name).read_bytes()).hexdigest()}
       for name in paths if (take/name).is_file()}
print(json.dumps({'duration_s':len(full)/rate,'lines':lines,'actual':actual['params'],'files':files}))
'''


def render_configured_batch(poem, folder, settings):
    import paramiko
    options = normalize_options(settings)
    lines = [line.strip() for line in poem['lines'] if isinstance(line, str) and line.strip()]
    if (not 1 <= len(lines) <= 64 or any('\n' in line or '\r' in line or len(line) > 180 for line in lines)
            or sum(map(len, lines)) > 2400):
        raise ValueError('音频支持 1–64 句，单句不超过 180 字，总字数不超过 2400 字。')
    cfg = json.loads(cw.config_path().read_text(encoding='utf-8'))
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys(str(Path.home()/'.ssh/known_hosts'))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    password = cw._password()
    remote = None
    try:
        ssh.connect(cfg['host'], port=int(cfg['port']), username=cfg['user'],
                    password=password, look_for_keys=password is None, allow_agent=password is None,
                    timeout=8, banner_timeout=8, auth_timeout=8)
        remote = cw._exec(ssh, 'mktemp -d /tmp/verseforge-audio.XXXXXXXX', 12).decode('ascii').strip()
        if not cw.TMP.fullmatch(remote):
            remote = None
            raise RuntimeError('Unexpected remote audio directory')
        project = cfg['project'].rstrip('/')
        tools = project+'/recitation/work/indextts25-lora'
        python = project+'/recitation/vendor/IndexTTS/.venv/bin/python'
        with ssh.open_sftp() as sftp:
            sftp.get_channel().settimeout(30)
            for i in range(options['candidate_count']):
                cid = f'cand{i+1:03d}'
                job = remote+'/'+cid
                cw._exec(ssh, shlex.join(['mkdir', '--', job]), 10)
                payload = request_payload(lines, options)
                with sftp.open(job+'/request.json', 'wb') as stream:
                    stream.write(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
                command = shlex.join(['timeout', '-k', '15s', '600s', 'env', '-u', 'PYTHONPATH', '-u', 'PYTHONHOME',
                    'PYTHONNOUSERSITE=1', python, '-c', GENERATE, tools+'/recitation.py', job+'/request.json',
                    job+'/take'])+' >'+shlex.quote(job+'/generation.log')+' 2>&1'
                cw._exec(ssh, command, 630)
                # Preserve the server's raw word-time estimate, but do not use
                # it as precise mouth timing without a separate alignment gate.
                cw._exec(ssh, shlex.join(['timeout', '-k', '5s', '180s', python,
                    tools+'/gen_timeline_request.py', '--dir', job+'/take']), 195)
                metadata = json.loads(cw._exec(ssh, shlex.join(['python3', '-c', MEASURE, job]), 30))
                if not 0 < metadata['duration_s'] <= 180 or [x['text'] for x in metadata['lines']] != lines:
                    raise ValueError('服务器音频和逐句时间轴与所选诗稿不匹配。')
                expected_factor = options['duration_factor'] or SPEEDS[options['speed']]
                actual = metadata['actual']
                if (actual.get('voice') != options['voice'] or abs(actual['duration_factor']-expected_factor) > 1e-6
                        or abs(actual['emo_alpha']-options['emo_alpha']) > 1e-6
                        or abs(actual['lufs']-options['loudness_lufs']) > 1e-6):
                    raise ValueError('服务器实际生成参数与控制台选择不一致。')
                dest = Path(folder)/cid
                dest.mkdir()
                for name, info in metadata['files'].items():
                    if name not in ('full.wav', 'full_lufs.wav', 'manifest.json', 'timeline_chars.json') or not 0 < info['bytes'] < 32_000_000:
                        raise ValueError('Invalid generated audio artifact')
                    target = dest/('source_'+name)
                    sftp.get(job+'/take/'+name, str(target))
                    if target.stat().st_size != info['bytes'] or file_hash(target) != info['sha256']:
                        raise ValueError('返回文件校验失败。')
                wav = dest/'robot_16k.wav'
                convert_wav(dest/'source_full_lufs.wav', wav, gain=1.0, target_rate=16000)
                with wave.open(str(wav)) as stream:
                    duration = stream.getnframes()/stream.getframerate()
                sha = file_hash(wav)
                measured = metadata['lines']
                timeline = {'audio': wav.name, 'duration': duration, 'lines': lines,
                    'onsets': [x['start_s'] for x in measured],
                    'ends': [min(x['end_s'], duration) for x in measured],
                    'line_end': min(measured[-1]['end_s'], duration), 'cues': [],
                    'measurement': {'method': 'retained segment PCM, -45dB/20ms line speech windows',
                                    'lines': [{'line': x['text'], **x} for x in measured]}}
                report = {'audio_sha256': sha, 'voice': 'xiamu-poetry' if options['voice']=='xiamu' else 'dongqing',
                    'engine': 'IndexTTS-2.5', 'model_revision': VOICES[options['voice']]['revision'],
                    'execution_backend': 'gpu-recitation-ssh-cuda', 'duration_s': duration,
                    'requested_settings': options, 'actual_params': actual,
                    'source_audio_sha256': metadata['files']['full.wav']['sha256'],
                    'character_timing_status': 'server_asr_estimate_not_acoustically_verified'}
                for name, data in [('audio_report.json', report), ('face_timeline.json', timeline)]:
                    (dest/name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
                cw._verify(dest)
                yield {'id': cid, 'duration_s': duration, 'timeline_level': 'line', 'audio_sha256': sha,
                       'settings': options, 'model_label': VOICES[options['voice']]['model'],
                       'character_timing_status': report['character_timing_status']}
    finally:
        if remote:
            try:
                cw._exec(ssh, 'rm -rf -- '+shlex.quote(remote), 20)
            except Exception:
                pass
        ssh.close()
