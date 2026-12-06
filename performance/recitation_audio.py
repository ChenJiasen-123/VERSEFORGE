"""Named GPU recitation presets for the console's explicit audio controls."""
import json
from pathlib import Path
import shlex
import wave

from poetry_agent.audio_pcm import convert_wav
from . import cangwu_audio as cw
from .program import file_hash
from .recitation_options import (normalize_options, request_payload, strip_annotations,
                                 VOICES, SPEEDS)

GENERATE = r'''
import importlib.util,json,pathlib,sys
script,request_path,out=sys.argv[1:]
spec=importlib.util.spec_from_file_location('gpu_recitation',script)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
request=json.loads(pathlib.Path(request_path).read_text(encoding='utf-8'))
pathlib.Path(out).mkdir(parents=True,exist_ok=True)
result=module.generate(request,out)
# Consume native full.wav: remote full_out may apply pitch/peak processing.
# Keep CTC and playback on one unchanged clock, with constant gain only.
source=pathlib.Path(out)/'full.wav'
if source.exists() and request['voice'] != 'dongqing':
    import array,wave
    with wave.open(str(source),'rb') as stream:
        params=stream.getparams()
        if params.sampwidth!=2:raise ValueError('Native audio must be PCM16')
        samples=array.array('h',stream.readframes(params.nframes))
    gain=float(request['overrides']['gain'])
    scaled=array.array('h',(max(-32768,min(32767,round(x*gain))) for x in samples))
    with wave.open(str(pathlib.Path(out)/'full_out.wav'),'wb') as stream:
        stream.setparams(params);stream.writeframes(scaled.tobytes())
    result['params']['gain']=gain
    result['params']['output_processing']='native_constant_gain'
result['out_dir']=out
result['segments']=[s['text'] for s in request['overrides']['segments']]
print(json.dumps(result,ensure_ascii=False))
'''

# Describe immutable outputs; the CTC script owns the timing algorithm.
MEASURE = r'''
import hashlib,json,pathlib,sys,wave
root=pathlib.Path(sys.argv[1]);take=root/'take'
with wave.open(str(take/'full_out.wav')) as w:duration=w.getnframes()/w.getframerate()
actual=None
for line in reversed((root/'generation.log').read_text(errors='replace').splitlines()):
    try:
        data=json.loads(line)
        if isinstance(data,dict) and 'params' in data:actual=data;break
    except ValueError:pass
if actual is None:raise ValueError('Missing generation receipt')
paths=['full.wav','full_out.wav','manifest.json','timeline_chars.json']
files={name:{'bytes':(take/name).stat().st_size,'sha256':hashlib.sha256((take/name).read_bytes()).hexdigest()} for name in paths}
print(json.dumps({'duration_s':duration,'actual':actual['params'],'files':files}))
'''


def publish_take(dest, lines, options, metadata, *, allow_reline=False, title=None):
    """Validate gain, source binding and CTC, then publish a playable take."""
    import array
    from .ctc_timeline import adapt_ctc
    from .recitation_options import PIPELINE_REVISION
    actual = metadata['actual']
    factor = options['duration_factor'] or SPEEDS[options['speed']]
    if (actual.get('voice') != options['voice'] or abs(actual['duration_factor']-factor) > 1e-6
            or abs(actual['emo_alpha']-options['emo_alpha']) > 1e-6
            or (options['voice'] != 'dongqing' and abs(actual.get('gain',-1)-options['gain']) > 1e-6)):
        raise ValueError('服务器实际生成参数与控制台选择不一致。')
    manifest = json.loads((dest/'source_manifest.json').read_text(encoding='utf-8'))
    source_lines = [strip_annotations(s['text']) for s in manifest['segments']]
    if title is not None:
        if not source_lines or source_lines[0] != title:
            raise ValueError('服务器没有朗读所选标题。')
        source_lines=source_lines[1:]
    plain = lambda text: ''.join(c for c in text if c.isalnum())
    if source_lines != lines and not (allow_reline and plain(''.join(source_lines)) == plain(''.join(lines))):
        raise ValueError('服务器分段与所选诗稿不一致。')
    def pcm(path):
        with wave.open(str(path)) as stream:
            fmt = (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes())
            values = array.array('h', stream.readframes(stream.getnframes()))
        return fmt, values
    raw_fmt, raw_pcm = pcm(dest/'source_full.wav')
    out_fmt, out_pcm = pcm(dest/'source_full_out.wav')
    final_processing = options['voice'] == 'dongqing'
    if raw_fmt[:3] != (1, 2, 22050) or out_fmt[:3] != raw_fmt[:3]:
        raise ValueError('音频采样格式不符合 PCM16 mono 22050 Hz。')
    if final_processing:
        pitch=VOICES['dongqing']['pitch_semitones']
        peak=VOICES['dongqing']['peak_target']
        if (abs(actual.get('pitch_semitones',-999)-pitch)>1e-6
                or abs(actual.get('peak_target',-999)-peak)>1e-6):
            raise ValueError('服务器未使用所选的升调与峰值参数。')
        if abs(out_fmt[3]-raw_fmt[3]/(2**(pitch/12)))>2:
            raise ValueError('成品时长与重采样升调比例不符。')
        if abs(max((abs(x) for x in out_pcm),default=0)/32768-peak)>.001:
            raise ValueError('成品峰值与所选参数不符。')
    else:
        if raw_fmt != out_fmt:
            raise ValueError('原声音频的时长被改变。')
        if max(abs(y-options['gain']*x) for x,y in zip(raw_pcm,out_pcm))>3:
            raise ValueError('原声音频不是所选恒定增益。')
    wav = dest/'robot_16k.wav'
    convert_wav(dest/'source_full_out.wav', wav, gain=1.0, target_rate=16000)
    with wave.open(str(wav)) as stream:duration=stream.getnframes()/stream.getframerate()
    if not 0 < duration <= 180:raise ValueError('音频时长超出排演支持范围。')
    sha=file_hash(wav);source_sha=metadata['files']['full.wav']['sha256']
    raw_ctc=json.loads((dest/'source_timeline_chars.json').read_text(encoding='utf-8'))
    alignment_sha = raw_ctc.get('check', {}).get('audio_sha256')
    allowed_alignment = (metadata['files']['full_out.wav']['sha256'],) if final_processing else (source_sha, metadata['files']['full_out.wav']['sha256'])
    if alignment_sha not in allowed_alignment:
        raise ValueError('CTC 未绑定当前交付音频；拒绝使用变速前的时间轴。')
    spoken_lines=([title] if title is not None else [])+lines
    text,face=adapt_ctc(raw_ctc,spoken_lines,duration,alignment_sha,sha)
    if title is not None:
        title_chars=[r for r in text['chars'] if r['line_index']==0]
        text['spoken_title']={'text':title,'chars':title_chars}
        text['chars']=[{**r,'line_index':r['line_index']-1} for r in text['chars'] if r['line_index']>0]
        face['spoken_title']={'text':title,'start_s':title_chars[0]['start_s'],'end_s':title_chars[-1]['end_s']}
        for key in ('lines','onsets','ends'):
            face[key]=face[key][1:]
        face['measurement']['lines']=face['measurement']['lines'][1:]
        text['body_start_s']=face['onsets'][0]

    report={'audio_sha256':sha,'voice':'xiamu-poetry' if options['voice']=='xiamu' else 'dongqing',
        'engine':'IndexTTS-2.5','model_revision':VOICES[options['voice']]['revision'],
        'pipeline_revision':PIPELINE_REVISION,'execution_backend':'gpu-recitation-ssh-cuda',
        'duration_s':duration,'requested_settings':options,'actual_params':actual,'spoken_title':title,
        'source_audio_sha256':source_sha,'gain_audio_sha256':metadata['files']['full_out.wav']['sha256'],
        'alignment_source_sha256':metadata['files']['timeline_chars.json']['sha256'],
        'character_timing_status':'ctc_onset_not_human_verified','estimated_chars':text['estimated_chars']}
    for name,data in [('text_timeline.json',text),('audio_report.json',report),('face_timeline.json',face)]:
        (dest/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    cw._verify(dest)
    return {'duration_s':duration,'timeline_level':'ctc','audio_sha256':sha,'settings':options,
            'model_label':VOICES[options['voice']]['model'],'pipeline_revision':PIPELINE_REVISION,
            'estimated_chars':text['estimated_chars'],'character_timing_status':report['character_timing_status']}


def render_configured_batch(poem, folder, settings):
    import paramiko
    options = normalize_options(settings)
    if not isinstance(poem.get('title'),str) or not poem['title'].strip():
        raise ValueError('朗读需要诗歌标题。')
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
                payload = request_payload(lines, options, title=poem.get('title'))
                with sftp.open(job+'/request.json', 'wb') as stream:
                    stream.write(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
                command = shlex.join(['timeout', '-k', '15s', '600s', 'env', '-u', 'PYTHONPATH', '-u', 'PYTHONHOME',
                    'PYTHONNOUSERSITE=1', python, '-c', GENERATE, tools+'/recitation.py', job+'/request.json',
                    job+'/take'])+' >'+shlex.quote(job+'/generation.log')+' 2>&1'
                cw._exec(ssh, command, 630)
                # Default alignment is server v3 CTC; failure never falls back to Whisper.
                cw._exec(ssh, shlex.join(['timeout', '-k', '5s', '180s', python,
                    tools+'/gen_timeline_ctc.py', '--dir', job+'/take']), 195)
                metadata = json.loads(cw._exec(ssh, shlex.join(['python3', '-c', MEASURE, job]), 30))
                dest = Path(folder)/cid
                dest.mkdir()
                for name, info in metadata['files'].items():
                    if name not in ('full.wav', 'full_out.wav', 'manifest.json', 'timeline_chars.json') or not 0 < info['bytes'] < 32_000_000:
                        raise ValueError('Invalid generated audio artifact')
                    target = dest/('source_'+name)
                    sftp.get(job+'/take/'+name, str(target))
                    if target.stat().st_size != info['bytes'] or file_hash(target) != info['sha256']:
                        raise ValueError('返回文件校验失败。')
                yield {'id':cid, **publish_take(dest,lines,options,metadata,allow_reline=options['segments'] is not None,title=poem.get('title'))}
    finally:
        if remote:
            try:
                cw._exec(ssh, 'rm -rf -- '+shlex.quote(remote), 20)
            except Exception:
                pass
        ssh.close()
