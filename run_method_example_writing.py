"""Fresh-topic matched writing probe for whole-poem demonstrations."""
import json
from dataclasses import asdict
from pathlib import Path
from classical_agent import KernelClient,select_sources
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import PLANNER,WRITER_SYSTEM,validate_plans
from experiments.classical_evolution.engine import known_checks,task_target
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task,Poem
from poetry_agent.method_examples import instruction

ROOT=Path(__file__).resolve().parent
PROMPT='写七绝一首：小城雨夜停电，平日互不往来的两户人家第一次合用一盏灯。探索此刻值得表达的体验；至少一处用典，不限某典；不以感悟口号作结。'


if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    task=Task(PROMPT,genre='qijue',qijue_pattern='ze_rhyme',max_lines=4)
    added=instruction('writer')
    assert added in WRITER_SYSTEM and added in PLANNER
    baseline=WRITER_SYSTEM.replace(added,'')
    store=RunStore(ROOT/'runs/complete-poem-writing-01',{'prompt':PROMPT,'library':library,'task':asdict(task),
        'before_writer':baseline,'after_writer':WRITER_SYSTEM,'plan_rule':'first plan fixed before writing either arm',
        'limitations':'one new topic, one common first plan, one sample per arm; exposed development probe, not a replicated quality benchmark'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=14,seconds=600,generation_tokens=12000)
    choice,sources=select_sources(PROMPT,library,api)
    plans=api.json('common-plans',PLANNER.replace(added,''),
        {'original_prompt':PROMPT,'requirements':['七绝一首','至少一处用典'],'sources':sources,'allusion_required':True},
        lambda v:validate_plans(v,sources),max_tokens=6000)
    plan=plans[0]
    payload={'original_prompt':PROMPT,'requirements':['七绝一首','至少一处用典','不以感悟口号作结'],
        'expression_plan':plan,'sources':sources,'metrical_target':task_target(task),'operator':'initial'}
    poems=[]
    for label,system in [('before',baseline),('after',WRITER_SYSTEM)]:
        poem=api.json('write-'+label,system+'\n本次只返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。',
            payload,lambda v:asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False))),
            thinking='enabled',max_tokens=12000)
        ident='p'+digest([label,PROMPT])[:12]
        poems.append({'id':ident,'generation':0,'plan':plan,'poem':poem,'checks':known_checks(poem,task)})
        store.save('written.json',poems)
        print('written-'+label,flush=True)
    topic={'id':'lamp-development','prompt':PROMPT,'task':asdict(task),
        'requirements':['七绝一首','平日互不往来的两户人家在雨夜停电时第一次合用一盏灯',
            '至少一处用典','不以感悟口号作结'],'allusion_required':True}
    proxy=KernelClient(api)
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'review',
        config={'max_calls':8,'seconds':240,'generation_tokens':12000},progress=phase)
    # Fixed anonymous order; no arm labels or plans enter the actual body readers.
    reviewed=kernel._read('read-example-writing',sorted(poems,key=lambda p:p['id']))
    store.save('result.json',{'plan':plan,'source_selection':choice,'reviewed':reviewed,
        'mapping':{p['id']:label for p,label in zip(poems,['before','after'])},'budget':api.summary(),
        'submission':None,'scope':'two development candidates; final pronunciation clearance not performed'})
    print(json.dumps({'calls':api.summary()['calls'],'status':'development_review_complete'},ensure_ascii=False))
