"""Retrieve one GPU audio take with its timing sidecars and method snapshot.

python scripts/fetch_gpu_audio.py --request 20261205-014722
Omit --request to retrieve the newest request containing full.wav.
Does not synthesize audio, train models or execute the downloaded scripts.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import wave

REMOTE_ROOT = '/home/cwadmin/verseforge-gpu/recitation/work/indextts25-lora'
REMOTE_INDEX = r'''
import hashlib,json,pathlib,sys
base=pathlib.Path(sys.argv[1]);requests=base/'work/requests'
request=sys.argv[2]
if not request:
    folders=[p for p in requests.iterdir() if p.is_dir() and (p/'full.wav').is_file()]
    request=max(folders,key=lambda p:(p/'full.wav').stat().st_mtime).name
root=(requests/request).resolve()
assert root.parent==requests.resolve()
files=[]
for name in ['full.wav','full_out.wav','full_lufs.wav','manifest.json','timeline_chars.json','text_timeline.json','bundle.json','checksums.txt']:
    p=root/name
    if p.is_file():
        assert p.resolve().parent==root
        files.append((p,name))
for name in ['gen_timeline_ctc.py','download_w2v2_zh.py','gen_timeline_request.py','recitation.py','bundle_audio.py','README.md','HANDOFF.md','USAGE_RULES.md','recitation_request.sample.json']:
    p=base/name
    packaged=base/'recitation-package-20261205'/name
    if name.endswith('.md') and packaged.is_file():p=packaged
    elif not p.is_file() and packaged.is_file():p=packaged
    if p.is_file():files.append((p,'method/'+name))
print(json.dumps({'request':request,'files':[{'remote':str(p),'local':n,
    'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p,n in files]}))
'''


def check_timeline(folder):
    """Return findings; never infer precise alignment from structural checks."""
    with wave.open(str(folder/'full.wav')) as audio:
        duration=audio.getnframes()/audio.getframerate()
    raw_duration=duration
    audio_files={}
    for audio_name in ['full.wav','full_out.wav','full_lufs.wav']:
        audio_path=folder/audio_name
        if audio_path.is_file():
            with wave.open(str(audio_path)) as audio:
                audio_files[audio_name]={'duration_s':audio.getnframes()/audio.getframerate(),
                                        'sha256':hashlib.sha256(audio_path.read_bytes()).hexdigest()}
    results={'schema':'vf-audio-timeline-check-2','audio_files':audio_files,
             'audio_seconds':duration,'timelines':[],
             'missing':[n for n in ['manifest.json','timeline_chars.json'] if not (folder/n).is_file()]}
    results['output_audio_files']=[n for n in ['full_out.wav','full_lufs.wav'] if (folder/n).is_file()]
    results['preferred_output']=next(iter(results['output_audio_files']),None)
    if not results['output_audio_files']:
        results['missing'].append('full_out.wav or full_lufs.wav')
    for name in ['timeline_chars.json','text_timeline.json']:
        p=folder/name
        if not p.is_file():continue
        data=json.loads(p.read_text(encoding='utf-8-sig'))
        chars=data.get('chars',[]);issues=[];previous=0.0
        bound_hash=data.get('audio_sha256') or data.get('check',{}).get('audio_sha256')
        matches=[n for n,info in audio_files.items() if bound_hash and info['sha256']==bound_hash]
        bound_file=matches[0] if matches else None
        duration=audio_files[bound_file]['duration_s'] if bound_file else raw_duration
        if not bound_hash:
            issues.append('timeline has no audio hash binding')
        elif not matches:
            issues.append('timeline audio hash differs from every retrieved WAV')
        total=data.get('total_s',data.get('duration'))
        if total is not None and abs(total-duration)>.06:issues.append('timeline duration differs from bound audio')
        for i,row in enumerate(chars):
            start,end=row.get('start_s'),row.get('end_s')
            if not isinstance(start,(float,int)) or not isinstance(end,(float,int)):
                issues.append(f'character {i+1}: missing numeric timing');continue
            if not 0<=start<end<=duration+.002:issues.append(f'character {i+1}: invalid/out-of-audio bounds')
            if start<previous-.002:issues.append(f'character {i+1}: overlap/unordered')
            previous=end
        manifest=folder/'manifest.json'
        if manifest.is_file():
            meta=json.loads(manifest.read_text(encoding='utf-8-sig'))
            text=meta.get('text') or ''.join(s.get('text','') for s in meta.get('segments',[]))
            if text and ''.join(c for c in text if c.isalnum())!=''.join(r.get('char','') for r in chars):
                issues.append('character sequence differs from manifest')
            cursor=0
            segments=data.get('segments',[])
            for seg_index,seg in enumerate(meta.get('segments',[])):
                for _ in (c for c in seg.get('text','') if c.isalnum()):
                    if cursor>=len(chars):break
                    row=chars[cursor]
                    if 'seg' in row and (type(row['seg']) is not int or row['seg']!=seg_index):
                        issues.append(f'character {cursor+1}: invalid segment index')
                    if 'seg_index' in row and (type(row['seg_index']) is not int or row['seg_index']!=seg_index):
                        issues.append(f'character {cursor+1}: invalid CTC segment index')
                    if seg_index<len(segments):
                        bounds=segments[seg_index]
                        if (isinstance(row.get('start_s'),(int,float)) and isinstance(row.get('end_s'),(int,float))
                            and (row['start_s']<bounds['start_s']-1/30 or row['end_s']>bounds['end_s']+1/30)):
                            issues.append(f'character {cursor+1}: outside its generation segment')
                    cursor+=1
        results['timelines'].append({'file':name,'characters':len(chars),'issues':issues,
                                    'bound_audio':bound_file,'bound_audio_seconds':duration,
                                    'hash_binding_verified':bool(matches),
                                    'estimated_characters':sum(bool(row.get('estimated')) for row in chars),
                                    'acoustic_accuracy_verified':False})
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request',default='')
    parser.add_argument('--host',default='113.108.63.33')
    parser.add_argument('--user',default='cwadmin')
    parser.add_argument('--port',type=int,default=13122)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.request and not re.fullmatch(r'\d{8}-\d{6}',args.request):parser.error('invalid request ID')
    if not re.fullmatch(r'[A-Za-z0-9.-]+',args.host) or not re.fullmatch(r'[A-Za-z0-9_-]+',args.user):
        parser.error('invalid SSH host/user')
    if not 1<=args.port<=65535:parser.error('invalid port')
    target=args.user+'@'+args.host
    cmd=shlex.join(['python3','-c',REMOTE_INDEX,REMOTE_ROOT,args.request])
    info=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p',str(args.port),target,cmd])
    index=json.loads(info)
    output=args.output or Path(__file__).resolve().parents[1]/'var/audio-downloads'/('audio-'+index['request']+'-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    output.mkdir(parents=True,exist_ok=False)
    for row in index['files']:
        local=output/row['local'];local.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['scp','-o','BatchMode=yes','-P',str(args.port),target+':'+row['remote'],str(local)],check=True)
        if local.stat().st_size!=row['bytes'] or hashlib.sha256(local.read_bytes()).hexdigest()!=row['sha256']:
            raise RuntimeError('Download hash mismatch: '+row['local'])
    (output/'download-manifest.json').write_text(json.dumps(index,indent=2),encoding='utf-8')
    results=check_timeline(output)
    (output/'timing-check.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'folder':str(output.resolve()),'check':results},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
