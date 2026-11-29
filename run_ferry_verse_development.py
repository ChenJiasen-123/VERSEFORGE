"""Actual verse development on a new topic; no unreviewed submission export."""
import json
from pathlib import Path
from dataclasses import asdict
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import validate_plans
from experiments.classical_evolution.store import RunStore,RecordedClient
from experiments.classical_evolution.engine import rank_key
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task
from run_expressive_routes_probe import PROMPT

ROOT=Path(__file__).resolve().parent

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    sources=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    task=Task(PROMPT,genre='qijue',qijue_pattern='ze_rhyme',max_lines=4)
    topic={'id':'ferry-verse','prompt':PROMPT,'task':asdict(task),'allusion_required':True,
           'requirements':['七绝一首','故乡渡口通桥，老艄公最后一次将空船系在岸边','至少一处用典']}
    store=RunStore(ROOT/'runs/ferry-verse-development-01',
        {'topic':topic,'sources':sources,'writer_system':MethodsEvolution.writer_system,
         'concept_system':MethodsEvolution.concept_system,
         'scope':'three initial verse paths and one selected-parent rewrite; not full genetic selection or final submission'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=24,seconds=700,generation_tokens=9000)
    plans=api.json('ferry-plans',MethodsEvolution.concept_system,
        {'original_prompt':PROMPT,'requirements':topic['requirements'],'sources':sources,'allusion_required':True,
         'development_note':'已有试探倾向把桥与空船变成动作清单。重新探索表达，可用任何给定典源；典源无需复现全部情节，新增解释不能冒称原典本义。'},
        lambda v:validate_plans(v,sources),max_tokens=7000)
    store.save('plans.json',plans)
    proxy=KernelClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':24,'seconds':700,'generation_tokens':9000},progress=phase)
    archive=[]
    for i,plan in enumerate(plans):
        candidate=kernel._write(f'ferry-{i}',0,plan)
        candidate=kernel._read(f'read-ferry-{i}',[candidate])[0]
        archive.append(candidate);store.save('archive.json',archive)
    parent=max(archive,key=lambda p:rank_key(p,topic))
    child=kernel._write('ferry-rewrite',1,parent['plan'],parents=[parent],
        operator=kernel._operator(parent,1),problem=(parent.get('review') or {}).get('problem','复核表达关系'))
    child=kernel._read('read-ferry-rewrite',[child])[0]
    archive.append(child);store.save('archive.json',archive)
    store.save('result.json',{'archive':archive,'best':max(archive,key=lambda p:rank_key(p,topic)),
        'budget':api.summary(),'submission':None,'scope':'Actual developmental verse; pronunciation and final review still required.'})
    print('development_complete',flush=True)
