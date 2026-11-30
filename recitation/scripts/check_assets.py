"""Dependency-free integrity check; optional separate model/runtime checks."""
import argparse,hashlib,importlib.util,json,platform,shutil
from pathlib import Path
import paths


def verify(root,files):
    errors=[]
    for row in files:
        p=(root/row['path']).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file():
            errors.append({'path':row['path'],'error':'missing_or_outside_root'});continue
        h=hashlib.sha256()
        with p.open('rb') as f:
            for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
        if h.hexdigest()!=row['sha256']:errors.append({'path':row['path'],'error':'hash_mismatch'})
    return errors


def main():
    p=argparse.ArgumentParser();p.add_argument('--models',action='store_true');p.add_argument('--runtime',action='store_true')
    a=p.parse_args();lock=json.loads((paths.ROOT/'configs/xiamu-assets.lock.json').read_text(encoding='utf-8'))
    errors=verify(paths.ROOT,lock['files'])
    result={'voice':'xiamu','asset_files':len(lock['files']),'asset_errors':errors,'machine':platform.machine()}
    if a.models:
        model=json.loads((paths.ROOT/'configs/xiamu-model.lock.json').read_text(encoding='utf-8'))
        result['model_errors']=verify(paths.MODEL_DIR,model['model']['files'])
        errors+=result['model_errors']
    if a.runtime:
        result['runtime']={x:bool(importlib.util.find_spec(x)) for x in ('torch','torchaudio','numpy','soundfile','modelscope')}
        result['runtime'].update(ffmpeg=bool(shutil.which(paths.FFMPEG)),engine=(paths.COSYVOICE_DIR/'cosyvoice/cli/cosyvoice.py').is_file())
        if not all(result['runtime'].values()):errors.append({'error':'synthesis_runtime_incomplete'})
    result['ok']=not errors;print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['ok'] else 1)

if __name__=='__main__':main()
