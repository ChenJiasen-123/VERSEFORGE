"""Bounded live validation of the snapshot reader, not a new creative run."""
import argparse,json
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.snapshot_readings import select_snapshot_readings
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent

def run(args):
    value=json.loads((ROOT/args.input).read_text(encoding='utf-8'))
    poem=value.get('candidate',value).get('poem',value)
    material=ROOT/args.materials
    store=RunStore(ROOT/args.output,{'poem':poem,'scope':'Snapshot-reading protocol validation only; no verse generation or final submission',
        'source_sha256':digest((ROOT/'poetry_agent/snapshot_readings.py').read_text(encoding='utf-8')),
        'materials':{p.name:digest(p.read_bytes().hex()) for p in sorted(material.glob('U*.*'))}})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(),store,max_calls=2,seconds=150,generation_tokens=12000)
    try:
        result=select_snapshot_readings(poem,material,api)
    except (ValueError,KeyError,TypeError,RuntimeError):
        result={'status':'incomplete','decisions':[],'scope':'Protocol failed; no approval inferred'}
    store.save('reading-review.json',result)
    store.save('result.json',{'reading_review':result,'budget':api.summary(),'submission':None})
    print(json.dumps({'status':result['status'],'positions_verified':len(result['decisions']),
        'unresolved':result.get('unresolved'),'budget':api.summary()},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--materials',required=True)
    p.add_argument('--output',required=True);run(p.parse_args())
