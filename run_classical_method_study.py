"""Reusable source-guided creative study, separate from final submission."""
import argparse,json
from pathlib import Path
from dataclasses import asdict
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import validate_plans
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task

ROOT=Path(__file__).resolve().parent

def run(spec):
    if not isinstance(spec['name'],str) or not spec['name'] or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in spec['name']):
        raise ValueError('study name must be a simple directory label')
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in spec['source_ids']}
    task=Task(spec['prompt'],genre='qijue',qijue_pattern=spec['profile'],max_lines=4)
    topic={'id':spec['name'],'prompt':spec['prompt'],'task':asdict(task),'allusion_required':True,'requirements':spec['requirements']}
    store=RunStore(ROOT/'runs'/spec['name'],{'spec':spec,'topic':topic,'sources':sources,
        'writer_system':MethodsEvolution.writer_system,'planner_system':MethodsEvolution.concept_system,
        'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
        'scope':'Three initial verse paths plus bounded selected-parent revisions. Not a full GA or a quality benchmark.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=spec['max_calls'],seconds=spec['seconds'],generation_tokens=6000)
    plans=api.json('study-plans',MethodsEvolution.concept_system,
        {'original_prompt':spec['prompt'],'requirements':topic['requirements'],'sources':sources,'allusion_required':True},
        lambda v:validate_plans(v,sources),max_tokens=6000)
    store.save('plans.json',plans)
    class Writer(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);t=inner.get('metrical_target')
                if t:t['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in row) for row in t['tones']]
                user=json.dumps(data,ensure_ascii=False);kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=Writer(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':spec['max_calls'],'seconds':spec['seconds'],'generation_tokens':6000},progress=phase)
    archive=[];history=[]
    for i,plan in enumerate(plans):
        child=engine._write(f'initial-{i}',0,plan)
        archive.append(engine._read(f'read-initial-{i}',[child])[0]);store.save('archive.json',archive)
    for generation in range(1,spec['revision_rounds']+1):
        parent=max(archive,key=engine._rank_key);operator=engine._operator(parent,generation)
        child=engine._write(f'revision-{generation}',generation,parent['plan'],parents=[parent],operator=operator,
            problem=(parent.get('review') or {}).get('problem','按实际审读处理'))
        archive.append(engine._read(f'read-revision-{generation}',[child])[0])
        history.append({'parent':parent['id'],'child':child['id'],'operator':operator});store.save('archive.json',archive)
    result={'archive':archive,'history':history,'best':max(archive,key=engine._rank_key),
        'budget':api.summary(),'submission':None,'scope':'Requires fresh final review and contextual pronunciation before delivery.'}
    store.save('result.json',result)
    print(json.dumps({'poems':len(archive),'calls':api.summary()['calls'],'history':history},ensure_ascii=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('spec');args=parser.parse_args()
    run(json.loads(Path(args.spec).read_text(encoding='utf-8')))
