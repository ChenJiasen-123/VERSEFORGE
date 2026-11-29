"""Fresh-topic study of method-aware concept selection; not a final poem run."""
import json
from pathlib import Path
from classical_concept_agent import PLANS
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.protocol import validate_plan
from experiments.classical_evolution.store import RunStore, RecordedClient, digest
from poetry_agent.client import DeepSeekClient, load_env

ROOT = Path(__file__).resolve().parent
TOPIC = {
    'prompt':'写一首七绝：退休教师多年后回到旧课堂，发现当年常被自己责备的学生正在那里授课。探索重逢中对昔日判断的重新认识，不预设愧疚或欣慰；至少一处用典，不能复述典源故事，不以议论总结收尾。',
    'requirements':[], 'allusion_required':True,
}


def main():
    load_env(ROOT.parent/'poetry-agent/.env')
    library = json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources = {k:library[k] for k in ('lanke','jiasheng')}
    store = RunStore(ROOT/'runs/method-concept-selection-01',
        {'topic':TOPIC,'sources':sources,'code':{p:digest((ROOT/p).read_text(encoding='utf-8')) for p in
            ('classical_methods_agent.py','poetry_agent/concept_methods.py','classical_concept_agent.py',
             'poetry_agent/expression_methods.py', 'run_method_concept_study.py')}})
    api = RecordedClient(DeepSeekClient(),store,max_calls=10,seconds=480)
    def parse(value):
        rows=value.get('plans')
        if not isinstance(rows,list) or len(rows)!=3:raise ValueError('three plans required')
        return [validate_plan(p,sources) for p in rows]
    plans = api.json('plans',PLANS,
        {'original_prompt':TOPIC['prompt'],'sources':sources,'allusion_required':True},parse,max_tokens=6000)
    engine = MethodsEvolution.__new__(MethodsEvolution)
    engine.topic=TOPIC;engine.sources=sources;engine.store=store;engine.client=api
    dimensions=[{'id':'d1','quote':'发现当年常被自己责备的学生正在那里授课',
        'role':'昔日师生判断与如今身份之间的关系参与体验','replacement_applicable':True}]
    population=[{'id':f'seed-{i}','plan':p} for i,p in enumerate(plans)]
    reviewed=engine._concept_read('study-initial',population,dimensions)
    store.save('result.json',{'topic':TOPIC,'population':reviewed,'budget':api.summary(),
        'scope':'fresh-topic concept-method integration only; no finished verse or delivery claim'})
    print(json.dumps({'method_status':[p['method_plan_review']['status'] if p['method_plan_review'] else 'unknown'
        for p in reviewed],'calls':api.summary()},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
