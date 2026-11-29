"""Three new verse paths and one retained-parent revision; source-guided study."""
import json
from pathlib import Path
from dataclasses import asdict
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import validate_plans
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task

ROOT=Path(__file__).resolve().parent
PROMPT='夜市收摊后，一位摊主独自在空街上练唱。写七绝一首，至少一处用典。立意、情绪与表达方式由你探索。'

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('liping','ningwo')}
    task=Task(PROMPT,genre='qijue',qijue_pattern='ping_no_rhyme',max_lines=4)
    topic={'id':'night-song','prompt':PROMPT,'task':asdict(task),'allusion_required':True,
        'requirements':['七绝一首','夜市收摊后摊主独自在空街练唱','至少一处用典']}
    store=RunStore(ROOT/'runs/night-song-study-01',
        {'topic':topic,'sources':sources,'writer_system':MethodsEvolution.writer_system,
         'planner_system':MethodsEvolution.concept_system,
         'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
         'scope':'Three initial new-topic poems and one selected-parent revision; not a full GA or controlled before/after benchmark.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=20,seconds=360,generation_tokens=6000)
    plans=api.json('night-song-plans',MethodsEvolution.concept_system,
        {'original_prompt':PROMPT,'requirements':topic['requirements'],'sources':sources,'allusion_required':True},
        lambda v:validate_plans(v,sources),max_tokens=6000)
    store.save('plans.json',plans)
    class WriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);target=inner.get('metrical_target')
                if target:target['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in r) for r in target['tones']]
                user=json.dumps(data,ensure_ascii=False);kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=WriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':20,'seconds':360,'generation_tokens':6000},progress=phase)
    archive=[]
    for i,plan in enumerate(plans):
        child=engine._write(f'night-{i}',0,plan)
        archive.append(engine._read(f'read-night-{i}',[child])[0]);store.save('archive.json',archive)
    parent=max(archive,key=engine._rank_key)
    operator=engine._operator(parent,1)
    child=engine._write('night-revision',1,parent['plan'],parents=[parent],operator=operator,
        problem=(parent.get('review') or {}).get('problem','按独立审读处理实际缺陷'))
    archive.append(engine._read('read-night-revision',[child])[0]);store.save('archive.json',archive)
    store.save('result.json',{'archive':archive,'selected_parent':parent['id'],'operator':operator,
        'best':max(archive,key=engine._rank_key),'budget':api.summary(),'submission':None,
        'scope':'Development only; final review and contextual pronunciation required before delivery.'})
    print('study_complete',flush=True)
