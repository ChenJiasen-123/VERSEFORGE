"""One bounded post-protocol review, retaining all prior negative reports."""
import hashlib
import json
from pathlib import Path
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.technique_review import SYSTEM, source_passages, validate_technique
from poetry_agent.parallelism_review import SYSTEM as PARALLEL_SYSTEM, validate_parallelism
from experiments.classical_evolution.store import RunStore, RecordedClient

ROOT=Path(__file__).resolve().parent

def run():
    prior=ROOT/'runs/bridge-last-mooring-recompose-01/result.json'
    raw=prior.read_bytes();result=json.loads(raw)
    binding=json.loads((ROOT/'runs/bridge-last-mooring-02/binding.json').read_text(encoding='utf-8'))
    poem=result['candidate']['poem'];sources=binding['sources'];topic=binding['topic']
    spent=result['cumulative_calls'];remaining=28-spent
    if remaining<2:raise ValueError('insufficient original study budget')
    store=RunStore(ROOT/'runs/bridge-last-mooring-text-review-01',{
        'prior_result_sha256':hashlib.sha256(raw).hexdigest(),'prior_calls':spent,
        'original_total_cap':28,'phase_max_calls':min(remaining,4),
        'scope':'Unchanged API poem; new explicit citation schema; prior negative readings retained, no pass-until-success loop',
        'technique_system_sha256':hashlib.sha256(SYSTEM.encode()).hexdigest(),
        'parallelism_system_sha256':hashlib.sha256(PARALLEL_SYSTEM.encode()).hexdigest()})
    load_env(ROOT.parent/'poetry-agent/.env')
    client=RecordedClient(DeepSeekClient(),store,max_calls=min(remaining,4),seconds=150)
    payload={'original_prompt':topic['prompt'],
        'passages':{f'p{i}':s for i,s in enumerate(poem['lines'],1)},
        'sources':sources,'source_passages':source_passages(sources),
        'allusion_required':topic.get('allusion_required',False)}
    reports={}
    for name,system,data,validator in [
        ('technique',SYSTEM,payload,lambda v:validate_technique(v,poem,sources,payload['allusion_required'])),
        ('parallelism',PARALLEL_SYSTEM,{'passages':payload['passages']},lambda v:validate_parallelism(v,poem))]:
        try:reports[name]=client.json(name,system,data,validator)
        except (ValueError,KeyError,TypeError,RuntimeError):reports[name]=None
        store.save(name+'-review.json',reports[name])
    summary={'poem':poem,'reports':reports,'budget':client.summary(),
        'cumulative_calls':spent+client.summary()['calls'],'submission':None,
        'scope':'Text review evidence only. Full pronunciation, meter, final delivery unresolved.'}
    store.save('result.json',summary)
    print(json.dumps({'statuses':{k:v.get('status') if v else 'incomplete' for k,v in reports.items()},
        'cumulative_calls':summary['cumulative_calls']},ensure_ascii=False))

if __name__=='__main__':run()
