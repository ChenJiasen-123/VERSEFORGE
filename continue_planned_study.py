"""Recover saved evolved concepts without hiding prior failed calls."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from poetry_agent.client import DeepSeekClient,load_env
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent

def run():
    prior=ROOT/'runs/fuzhou-method-evolution-03'
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    concepts=json.loads((prior/'kernel/concept-result.json').read_text(encoding='utf-8'))
    ledger=json.loads((prior/'call-ledger.json').read_text(encoding='utf-8'))
    spent=sum(bool(r.get('attempted')) for r in ledger);remaining=binding['spec']['max_calls']-spent
    if remaining<9:raise ValueError('insufficient original call budget')
    store=RunStore(ROOT/'runs/fuzhou-method-evolution-recovery-04',{
        'prior_binding_sha256':digest(binding),'prior_concepts_sha256':digest(concepts),
        'prior_ledger_sha256':digest(ledger),'prior_attempted_calls':spent,'remaining_call_cap':remaining,
        'original_total_call_cap':binding['spec']['max_calls'],'phase_seconds':400,
        'writer_thinking':'disabled','writer_max_tokens':6000,
        'scope':'Saved production-evolved concepts, fresh verse and bounded revision. Separate post-length-failure phase, not an uninterrupted original deadline or final submission.'})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(),store,max_calls=remaining,seconds=400,generation_tokens=6000)
    proxy=KernelClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(binding['topic'],binding['sources'],proxy,store.path/'kernel',
        config={'max_calls':remaining,'seconds':400,'generation_tokens':6000},progress=phase)
    archive=[];history=[];failure=None
    try:
        for i,plan in enumerate(concepts['plans']):
            child=engine._write(f'initial-{i}',0,plan)
            archive.append(engine._read(f'read-initial-{i}',[child])[0]);store.save('archive.json',archive)
        for generation in range(1,3):
            if api.summary()['max_calls']-api.summary()['calls']<3:break
            parent=max(archive,key=engine._rank_key);operator=engine._operator(parent,generation)
            child=engine._write(f'revision-{generation}',generation,parent['plan'],parents=[parent],operator=operator,
                problem=(parent.get('review') or {}).get('problem','按实际复核处理'))
            archive.append(engine._read(f'read-revision-{generation}',[child])[0])
            history.append({'parent':parent['id'],'child':child['id'],'operator':operator,
                'body_changed':parent['poem']['lines']!=child['poem']['lines']})
            store.save('archive.json',archive)
            if not history[-1]['body_changed']:break
    except (ValueError,KeyError,TypeError,RuntimeError) as exc:
        failure=type(exc).__name__  # Receipts retain bounded provider failure category.
    result={'archive':archive,'history':history,'best':max(archive,key=engine._rank_key) if archive else None,
        'budget':api.summary(),'cumulative_calls':spent+api.summary()['calls'],'failure_type':failure,
        'submission':None,'scope':'Requires exact-body full pronunciation and independent final review'}
    store.save('result.json',result)
    print(json.dumps({'candidates':len(archive),'history':history,'cumulative_calls':result['cumulative_calls'],
        'failure_type':failure},ensure_ascii=False))

if __name__=='__main__':run()
