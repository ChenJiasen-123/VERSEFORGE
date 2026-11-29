import pathlib,json
from dataclasses import asdict
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task,Poem
from poetry_agent.technique_review import review_technique
from experiments.classical_evolution.store import RunStore,RecordedClient
from experiments.classical_evolution.engine import known_checks,task_target
load_env('../poetry-agent/.env')
p=pathlib.Path('runs/joy-allusion-study-01');b=json.loads((p/'binding.json').read_text(encoding='utf-8'));parent=json.loads((p/'poems.json').read_text(encoding='utf-8'))['poems'][2]
client=DeepSeekClient(model='deepseek-reasoner')
report=review_technique(b['prompt'],parent,{'fangdai':b['source']},client,allusion_required=True,save_response=lambda r:(p/'parent-review-provider.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8'))
(p/'parent-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
task=Task(topic=b['prompt'],genre='qijue',qijue_pattern='ze_rhyme',max_lines=4)
store=RunStore(pathlib.Path('runs/joy-allusion-revision-01'),{'topic':b['prompt'],'parent':parent,'source':b['source'],'method_feedback':report,'task':asdict(task)})
api=RecordedClient(client,store,max_calls=4,seconds=180)
poem=api.json('revise','修改七绝，返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。让用典承担期待未遂的背景，让孩子带来的新兴致与堆雪后的身体感受成为当下增量，不以结尾解释道理。可保留成立的末句，不必整篇换词。按给定基本谱修正同韵，不靠臆选旧读过关，优先用通常读音自然的字。',{'topic':b['prompt'],'parent':parent,'sources':{'fangdai':b['source']},'method_feedback':report,'metrical_target':task_target(task),'checks':known_checks(parent,task)},lambda v:asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False))),thinking='enabled',max_tokens=12000)
store.save('candidate.json',{'poem':poem,'checks':known_checks(poem,task),'budget':api.summary(),'submission':None})
print('candidate generated',flush=True)
