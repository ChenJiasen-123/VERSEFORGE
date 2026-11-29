import json,pathlib
from poetry_agent.client import load_env,DeepSeekClient
from poetry_agent.core import Poem
from dataclasses import asdict
from experiments.classical_evolution.store import RunStore,RecordedClient
load_env('../poetry-agent/.env')
topic=json.loads(pathlib.Path('research/expression-method-trial-01.json').read_text(encoding='utf-8'))['prompt']
lib=json.loads(pathlib.Path('experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
sources={k:lib[k] for k in ('sijiu','juexian')}
system='你写古典诗词。先有要表达的体验，再让语言与手法为它服务。用典要省去冗余交代，把篇幅留给眼前新的关系；不翻译典源故事，不堆古词，不让解释代替诗。为同一题写三首不同的七绝，不附构思或自评。只返回JSON {"poems":[{"title":"","lines":["逐句正文"]}]}。'
store=RunStore(pathlib.Path('runs/expression-minimal-prompt-01'),{'topic':topic,'sources':sources,'system':system,'role':'short-prompt creative comparison, not equal-compute causal proof or submission'})
api=RecordedClient(DeepSeekClient(model='deepseek-reasoner'),store,max_calls=3,seconds=180)
def validate(v):
 rows=v.get('poems')
 if not isinstance(rows,list) or len(rows)!=3:raise ValueError('three poems required')
 return [asdict(Poem.parse(json.dumps(x,ensure_ascii=False))) for x in rows]
r=api.json('write',system,{'topic':topic,'verified_sources':sources},validate,thinking='enabled',max_tokens=12000)
store.save('poems.json',{'poems':r,'budget':api.summary(),'submission':None})
print('generated',len(r),flush=True)
