"""Fresh-topic mechanism exploration; concepts only, never submission poems."""
import json
from pathlib import Path
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import validate_plans, validate_plan
from experiments.classical_evolution.store import RunStore, RecordedClient
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.concept_methods import SYSTEM, validate_method_plans

ROOT=Path(__file__).resolve().parent
PROMPT='写七绝一首：故乡的渡口通了桥，老艄公最后一次把空船系在岸边。至少一处用典。由你探索值得表达的体验，不预定悲喜，不要求反转；不要把职业消失简单等同于人生失去价值。'

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    sources=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    payload={'original_prompt':PROMPT,'requirements':['七绝一首','至少一处用典'],
             'sources':sources,'allusion_required':True,'dimensions':[]}
    store=RunStore(ROOT/'runs/expressive-routes-ferry-01',
        {'prompt':PROMPT,'sources':sources,'system':MethodsEvolution.concept_system,
         'scope':'new-topic planning development probe, not verse generation or controlled evidence of improvement'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=8,seconds=360,generation_tokens=7000)
    plans=api.json('route-plans',MethodsEvolution.concept_system,payload,
        lambda v:validate_plans(v,sources),max_tokens=7000)
    store.save('plans.json',plans)
    candidates=[{'id':f'p{i}','plan':p} for i,p in enumerate(plans)]
    reports=api.json('source-method-review',SYSTEM,
        {'original_prompt':PROMPT,'sources':sources,'allusion_required':True,'candidates':candidates},
        lambda v:validate_method_plans(v,candidates,sources,True),max_tokens=7000)
    store.save('result.json',{'candidates':candidates,'reviews':reports,'budget':api.summary(),
        'submission':None,'limitation':'Reviewer labels and diverse plans do not establish successful verse or improved quality.'})
    operations=[{'id':'g1-r0','operator':'rebuild','parents':['p0']},
                {'id':'g1-r1','operator':'rebuild','parents':['p1']},
                {'id':'g1-x0','operator':'crossover','parents':['p0','p2']}]
    def parse_children(value):
        rows=value.get('children',[])
        if len(rows)!=3 or {r.get('id') for r in rows}!={o['id'] for o in operations}:
            raise ValueError('children must match fixed operations')
        return [{'id':r['id'],'plan':validate_plan(r['plan'],sources)} for r in rows]
    caveat=('审读是待检验意见：原典事实须准确，当前迁移可自由。'
            '原典一次事毕收刀不等于刀永远不用；这是事实边界。'
            '另一方面，借典不必复制原典的全部人物与对照，审读建议的剧情不是新增题目要求。'
            '重建表达关系，勿靠增加景物、补心理解释或把手法名写进方案来应付。')
    children=api.json('route-offspring-01',MethodsEvolution.concept_offspring_system,
        {**payload,'parents':[{**c,'method_plan_review':reports[c['id']]} for c in candidates],
         'operations':operations,'editorial_caveat':caveat},parse_children,max_tokens=7000)
    store.save('offspring.json',{'operations':operations,'editorial_caveat':caveat,'children':children})
    reviewed=api.json('offspring-method-review',SYSTEM,
        {'original_prompt':PROMPT,'sources':sources,'allusion_required':True,'candidates':children},
        lambda v:validate_method_plans(v,children,sources,True),max_tokens=7000)
    store.save('offspring-review.json',{'children':children,'reviews':reviewed,'budget':api.summary(),
        'scope':'one fixed rebuild/crossover development generation; no survivor selection or finished verse',
        'submission':None})
    print(json.dumps({'calls':api.summary()['calls'],'reviews':{k:v['status'] for k,v in reports.items()}},ensure_ascii=False))
