"""Fetch exact engine revision and hash-checked public model files on demand."""
import argparse,json,subprocess
import paths
from check_assets import verify


def main():
    p=argparse.ArgumentParser();p.add_argument('--engine',action='store_true');p.add_argument('--model',action='store_true');a=p.parse_args()
    if not (a.engine or a.model):p.error('Choose --engine and/or --model; synthesis dependencies install separately')
    lock=json.loads((paths.ROOT/'configs/xiamu-model.lock.json').read_text(encoding='utf-8'))
    if a.engine:
        target=paths.COSYVOICE_DIR
        if not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True)
            subprocess.run(['git','clone','--filter=blob:none','--no-checkout',lock['engine']['repository'],str(target)],check=True)
        dirty=subprocess.check_output(['git','-C',str(target),'status','--porcelain'],text=True)
        # A fresh --no-checkout clone reports deletions; inspect only tracked modifications after checkout exists.
        if dirty and (target/'cosyvoice').exists():raise SystemExit('Existing engine has changes; refusing to overwrite')
        subprocess.run(['git','-C',str(target),'fetch','origin',lock['engine']['commit']],check=True)
        subprocess.run(['git','-C',str(target),'checkout','--detach',lock['engine']['commit']],check=True)
        subprocess.run(['git','-C',str(target),'submodule','update','--init','--recursive'],check=True)
    if a.model:
        from modelscope import snapshot_download
        model=lock['model'];paths.MODEL_DIR.mkdir(parents=True,exist_ok=True)
        snapshot_download(model['modelscope_id'],revision=model['revision'],local_dir=str(paths.MODEL_DIR),
            allow_patterns=[row['path'] for row in model['files']])
        errors=verify(paths.MODEL_DIR,model['files'])
        if errors:raise SystemExit(json.dumps({'model_verification_failed':errors},ensure_ascii=False))
        print('Model matches the xiamu reference environment file hashes')

if __name__=='__main__':main()
