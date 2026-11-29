"""Separate development study: apply independent method feedback to full rewrites."""
import json
from pathlib import Path
from dataclasses import asdict
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from poetry_agent.technique_review import SYSTEM as CRITIC,validate_technique
from poetry_agent.expression_methods import WRITER
from experiments.classical_evolution.engine import known_checks,make_task,task_target
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent


def main():
    load_env(ROOT.parent/'poetry-agent/.env')
    previous=ROOT/'runs/expression-method-trial-01'
    topic=json.loads((previous/'effective-topic.json').read_text(encoding='utf-8'))
    feedback=json.loads((ROOT/'research/expression-method-first-child-review.json').read_text(encoding='utf-8'))
    sources=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={'sijiu':sources['sijiu']}
    task=make_task(topic)
    store=RunStore(ROOT/'runs/expression-rebuild-study-01',{'role':'separate development full-rewrite study, not unseen-topic evidence',
        'source_sha256':digest(Path(__file__).read_text(encoding='utf-8')),'topic':topic,'sources':sources,'initial_feedback':feedback})
    api=RecordedClient(DeepSeekClient(model='deepseek-reasoner'),store,max_calls=12,seconds=360)
    rows=[]
    for i in range(3):
        def validate(v):return asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False)))
        poem=api.json(f'rebuild-{i}',WRITER+'''只返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。
重写完整七绝，不局部替词。用典先承担背景，不重复说明故友已亡；但也不强迫所有亡友字样一律删除，须按实际作用判断。
典源未承载的交付现场应有新的关系，避免编造晦涩动作。不抄原作，不把山阳当装饰；不要把琴与笛不同自动视为不能移用。
遵守原题与基本谱；禁止为押韵臆选读法。''',
            {'original_prompt':topic['prompt'],'sources':sources,'metrical_target':task_target(task),
             'independent_feedback':feedback,'previous_attempts':rows},validate,thinking='enabled',max_tokens=12000)
        passages={f'p{j}':line for j,line in enumerate(poem['lines'],1)}
        report=api.json(f'method-review-{i}',CRITIC,
            {'original_prompt':topic['prompt'],'passages':passages,'sources':sources,'allusion_required':True},
            lambda v:validate_technique(v,poem,sources,True),max_tokens=6000)
        checks=known_checks(poem,task)
        rows.append({'poem':poem,'technique_review':report,'checks':checks})
        store.save('study.json',{'attempts':rows,'budget':api.summary(),'submission':None,
            'scope':'internal expression research; no full reading clearance yet'})
        print('attempt',i,'technique',report['status'],'known_hard_errors',len(checks['hard_issues']),flush=True)
        if report['status']=='pass' and not checks['hard_issues']:break
        feedback=report


if __name__=='__main__':main()
