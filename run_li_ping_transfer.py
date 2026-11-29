import json,pathlib
from dataclasses import asdict
from poetry_agent.core import Task,Poem
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.expression_methods import WRITER
from experiments.classical_evolution.engine import task_target,known_checks
from experiments.classical_evolution.store import RunStore,RecordedClient
load_env('../poetry-agent/.env')
p=pathlib.Path('runs/li-ping-transfer-plans-01');b=json.loads((p/'binding.json').read_text(encoding='utf-8'));plans=json.loads((p/'plans.json').read_text(encoding='utf-8'))['plans']
task=Task(topic=b['prompt'],genre='qijue',qijue_pattern='ping_no_rhyme',max_lines=4)
store=RunStore(pathlib.Path('runs/li-ping-transfer-poems-01'),{'prompt':b['prompt'],'plans':plans,'lesson':b['lesson'],'task':asdict(task),'role':'internal method transfer study, not submission'})
api=RecordedClient(DeepSeekClient(model='deepseek-reasoner'),store,max_calls=3,seconds=180)
def validate(v):
 rows=v.get('poems')
 if not isinstance(rows,list) or len(rows)!=3:raise ValueError('three complete poems required')
 return [asdict(Poem.parse(json.dumps(x,ensure_ascii=False))) for x in rows]
r=api.json('write-three',WRITER+'每条构思写一首完整七绝，共三首。只返回JSON {"poems":[{"title":"","lines":["逐句正文"]}]}。学习感知改变与作用关系，不抄原诗成句，不堆神怪，不为形式拼合词组。',{'original_prompt':b['prompt'],'plans':plans,'lesson':b['lesson']['readings'],'metrical_target':task_target(task)},validate,thinking='enabled',max_tokens=12000)
store.save('poems.json',{'poems':[{'poem':x,'checks':known_checks(x,task)} for x in r],'budget':api.summary(),'submission':None})
print('generated',len(r),flush=True)
