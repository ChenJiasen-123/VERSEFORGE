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
from poetry_agent.method_layout import validate_layout
from poetry_agent.classical_creation import poem_system

ROOT=Path(__file__).resolve().parent

def run(spec):
    if not isinstance(spec['name'],str) or not spec['name'] or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in spec['name']):
        raise ValueError('study name must be a simple directory label')
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in spec['source_ids']}
    genre=spec.get('genre','qijue')
    if genre not in ('qijue','qilv'):raise ValueError('study supports qijue or qilv')
    task=Task(spec['prompt'],genre=genre,max_lines=4 if genre=='qijue' else 8,
              **({'qijue_pattern':spec['profile']} if genre=='qijue' else {'lushi_pattern':spec['profile']}))
    required=spec.get('allusion_required',True)
    topic={'id':spec['name'],'prompt':spec['prompt'],'task':asdict(task),'allusion_required':required,'requirements':spec['requirements']}
    from poetry_agent.qijue_policy import unrestricted_regular_policy
    policy=unrestricted_regular_policy(spec['prompt'],genre)
    if policy:topic['meter_policy']=policy
    store=RunStore(ROOT/'runs'/spec['name'],{'spec':spec,'topic':topic,'sources':sources,
        'writer_system':poem_system(genre=genre),'planner_system':MethodsEvolution.concept_system,
        'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
        'scope':'Up to three planned verse paths plus bounded selected-parent revisions. Not a full GA or a quality benchmark.'})
    writer_tokens=spec.get('writer_max_tokens',6000)
    thinking=spec.get('writer_thinking','disabled')
    if thinking not in ('enabled','disabled') or not 1000<=writer_tokens<=16384:
        raise ValueError('invalid experimental writer settings')
    api=RecordedClient(DeepSeekClient(),store,max_calls=spec['max_calls'],seconds=spec['seconds'],generation_tokens=writer_tokens)
    def parse_plans(value):
        plans=validate_plans(value,sources)
        for plan in plans:validate_layout(plan.get('method_layout'),sources)
        return plans
    plans=None
    if not spec.get('production_concept_evolution',False):
        plans=api.json('study-plans',MethodsEvolution.concept_system,
            {'original_prompt':spec['prompt'],'requirements':topic['requirements'],'sources':sources,'allusion_required':required},
            parse_plans,max_tokens=6000)
        store.save('plans.json',plans)
    class Writer(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);t=inner.get('metrical_target')
                if t:t['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in row) for row in t['tones']]
                # Preserve the production writer's reasoning policy. Overriding
                # only thinking would also conflict with its explicit effort.
                user=json.dumps(data,ensure_ascii=False);kw.update(max_tokens=writer_tokens,thinking=thinking)
                if thinking=='enabled':kw['reasoning_effort']='low'
                else:kw.pop('reasoning_effort',None)
            return super().complete(system,user,**kw)
    proxy=Writer(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':spec['max_calls'],'seconds':spec['seconds'],'generation_tokens':writer_tokens},progress=phase)
    if spec.get('production_concept_evolution',False):
        try:plans=engine._plans()
        except (ValueError,KeyError,TypeError,RuntimeError):
            store.save('result.json',{'status':'concept_evolution_incomplete','archive':[],
                'budget':api.summary(),'submission':None,'scope':'No failed concept promoted to verse; inspect kernel checkpoints and call receipts'})
            print('production concept evolution incomplete; no verse generated',flush=True)
            return
        store.save('plans.json',plans)
    elif spec.get('review_plans',False):
        from classical_concept_agent import concept_rank
        population=engine._concept_read('study-concept-read',
            [{'id':f'plan-{i}','plan':plan} for i,plan in enumerate(plans)],engine._contract())
        store.save('reviewed-plans.json',population)
        plans=[p['plan'] for p in population if concept_rank(p)[0] and p['review']['score']>=2]
        if not plans:
            store.save('result.json',{'status':'no_supported_layout','archive':[],'budget':api.summary(),'submission':None})
            print('no supported prewriting layout; no verse generated',flush=True)
            return
    archive=[];history=[]
    for i,plan in enumerate(plans):
        child=engine._write(f'initial-{i}',0,plan)
        archive.append(engine._read(f'read-initial-{i}',[child])[0]);store.save('archive.json',archive)
    for generation in range(1,spec['revision_rounds']+1):
        parent=max(archive,key=engine._rank_key);operator=engine._operator(parent,generation)
        child=engine._write(f'revision-{generation}',generation,parent['plan'],parents=[parent],operator=operator,
            problem=(parent.get('review') or {}).get('problem','按实际审读处理'))
        archive.append(engine._read(f'read-revision-{generation}',[child])[0])
        history.append({'parent':parent['id'],'child':child['id'],'operator':operator,
                        'body_changed':parent['poem']['lines']!=child['poem']['lines']});store.save('archive.json',archive)
    result={'archive':archive,'history':history,'best':max(archive,key=engine._rank_key),
        'budget':api.summary(),'submission':None,'scope':'Requires fresh final review and contextual pronunciation before delivery.'}
    store.save('result.json',result)
    print(json.dumps({'candidate_records':len(archive),'unique_bodies':len({digest(c['poem']['lines']) for c in archive}),
                      'changed_body_revisions':sum(h['body_changed'] for h in history),
                      'calls':api.summary()['calls'],'history':history},ensure_ascii=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('spec');args=parser.parse_args()
    run(json.loads(Path(args.spec).read_text(encoding='utf-8')))
