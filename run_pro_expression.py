import pathlib,json
from dataclasses import asdict
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from experiments.classical_evolution.store import RunStore,RecordedClient
load_env('../poetry-agent/.env')
b=json.loads(pathlib.Path('runs/expression-minimal-prompt-01/binding.json').read_text(encoding='utf-8'))
store=RunStore(pathlib.Path('runs/expression-minimal-pro-01'),{**b,'model':'deepseek-v4-pro','comparison':'same prompt/source/system/settings as minimal-prompt-01; exploratory model comparison'})
api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),store,max_calls=3,seconds=180)
def validate(v):
 rows=v.get('poems')
 if not isinstance(rows,list) or len(rows)!=3:raise ValueError('three poems required')
 return [asdict(Poem.parse(json.dumps(x,ensure_ascii=False))) for x in rows]
r=api.json('write',b['system'],{'topic':b['topic'],'verified_sources':b['sources']},validate,thinking='enabled',max_tokens=12000)
store.save('poems.json',{'poems':r,'budget':api.summary(),'submission':None})
print('generated',len(r),flush=True)
