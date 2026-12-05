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
    registry=json.loads((ROOT/args.registered).read_text(encoding='utf-8'))['cards'] if args.registered else None
    if args.total_cap is not None and args.total_cap-args.prior_calls<2:
        raise ValueError('insufficient original call budget')
    store=RunStore(ROOT/args.output,{'poem':poem,'scope':'Snapshot-reading protocol validation only; no verse generation or final submission',
        'source_sha256':digest((ROOT/'poetry_agent/snapshot_readings.py').read_text(encoding='utf-8')),
        'registered_cards_sha256':digest(registry) if registry else None,
        'model_override':args.model,'prior_calls':args.prior_calls,'original_total_cap':args.total_cap,
        'materials':{p.name:digest(p.read_bytes().hex()) for p in sorted(material.glob('U*.*'))}})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(model=args.model),store,max_calls=2,seconds=150,generation_tokens=12000)
    try:
        result=select_snapshot_readings(poem,material,api,registered_cards=registry)
    except (ValueError,KeyError,TypeError,RuntimeError):
        result={'status':'incomplete','decisions':[],'scope':'Protocol failed; no approval inferred'}
    store.save('reading-review.json',result)
    store.save('result.json',{'reading_review':result,'budget':api.summary(),'submission':None,
        'cumulative_calls':args.prior_calls+api.summary()['calls']})
    print(json.dumps({'status':result['status'],'positions_verified':len(result['decisions']),
        'unresolved':result.get('unresolved'),'budget':api.summary()},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--materials',required=True)
    p.add_argument('--output',required=True);p.add_argument('--registered');p.add_argument('--model')
    p.add_argument('--prior-calls',type=int,default=0);p.add_argument('--total-cap',type=int);run(p.parse_args())
