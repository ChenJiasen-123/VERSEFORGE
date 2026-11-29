"""Develop a selected mechanism through actual verse and independent rereading."""
import json
from dataclasses import asdict
from pathlib import Path
from classical_diction import SYSTEM as DICTION, validate_diction
from experiments.classical_evolution.protocol import WRITER_SYSTEM
from experiments.classical_evolution.store import RunStore, RecordedClient, digest
from experiments.classical_evolution.engine import known_checks,task_target
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem,Task
from poetry_agent.requirement_checks import safe_review
from poetry_agent.technique_review import SYSTEM as TECHNIQUE,validate_technique

ROOT=Path(__file__).resolve().parent


def main():
    load_env(ROOT.parent/'poetry-agent/.env')
    study=json.loads((ROOT/'runs/method-concept-role-recheck-01/result.json').read_text(encoding='utf-8'))
    selected=next(p for p in study['population'] if p['id']=='seed-1')
    topic=json.loads((ROOT/'runs/method-concept-selection-01/result.json').read_text(encoding='utf-8'))['topic']
    topic['requirements']=['退休教师多年后回到旧课堂，发现当年常被自己责备的学生正在那里授课',
        '至少一处用典','不能复述典源故事','不以议论总结收尾']
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('lanke','jiasheng')}
    task=Task(topic=topic['prompt'],genre='qijue',qijue_pattern='ze_rhyme',max_lines=4)
    store=RunStore(ROOT/'runs/method-verse-development-01',{'topic':topic,'plan':selected['plan'],
        'sources':sources,'task':asdict(task),'code':{p:digest((ROOT/p).read_text(encoding='utf-8')) for p in
            ('run_method_verse_study.py','poetry_agent/expression_methods.py','poetry_agent/technique_review.py')}})
    api=RecordedClient(DeepSeekClient(),store,max_calls=18,seconds=600)
    counter=0
    class Adapter:
        def complete(self,system,user,**kw):
            nonlocal counter
            counter+=1
            return api.call(f'requirement-{counter:02}',system,json.loads(user),
                thinking='disabled',max_tokens=6000)
    archive=[]
    for generation in range(3):
        feedback=archive[-1] if archive else None
        payload={'original_prompt':topic['prompt'],'plan':selected['plan'],'sources':sources,
            'metrical_target':task_target(task),'feedback':feedback}
        policy=WRITER_SYSTEM+'\n本轮是表现机制试写。只返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。不把物件列表当成新体验；让昔日判断与今日听见的课堂形成关系。反馈是待核意见，可保留成立处；不因审查者要求可见动作而强加剧情。若重建，不受旧稿句序约束。'
        poem=api.json(f'write-{generation}',policy,payload,
            lambda v:asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False))),
            thinking='enabled',max_tokens=12000)
        passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
        technique=api.json(f'technique-{generation}',TECHNIQUE,
            {'original_prompt':topic['prompt'],'passages':passages,'sources':sources,'allusion_required':True},
            lambda v:validate_technique(v,poem,sources,True),max_tokens=6000)
        diction=api.json(f'diction-{generation}',DICTION,{'passages':passages},
            lambda v:validate_diction(v,passages),max_tokens=6000)
        content=safe_review(topic['prompt'],poem,topic['requirements'],Adapter())
        row={'generation':generation,'poem':poem,'technique':technique,'diction':diction,
            'content':content,'known_checks':known_checks(poem,task)}
        archive.append(row);store.save('development.json',archive)
        print(json.dumps({'generation':generation,'technique':technique['status'],
            'diction':diction['status'],'content_confirmed':content['confirmed']},ensure_ascii=False),flush=True)
    store.save('result.json',{'archive':archive,'budget':api.summary(),
        'submission':None,'scope':'three actual creative revisions; final pronunciation and source audit outstanding'})


if __name__=='__main__':main()
