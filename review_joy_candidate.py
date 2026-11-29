import pathlib,json,concurrent.futures
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.technique_review import review_technique
from poetry_agent.requirement_checks import safe_review
from classical_diction import SYSTEM,validate_diction
load_env('../poetry-agent/.env')
p=pathlib.Path('runs/joy-allusion-revision-01');poem=json.loads((p/'candidate.json').read_text(encoding='utf-8'))['poem'];b=json.loads((p/'binding.json').read_text(encoding='utf-8'))
def save(name,v):(p/name).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def methods():
 r=review_technique(b['topic'],poem,{'fangdai':b['source']},DeepSeekClient(model='deepseek-reasoner'),allusion_required=True,save_response=lambda v:save('technique-provider.json',v));save('technique-review.json',r);return ('technique',r['status'])
def diction():
 passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
 r=DeepSeekClient(model='deepseek-reasoner').complete(SYSTEM,json.dumps({'title':poem['title'],'passages':passages},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='enabled');save('diction-provider.json',r);v=validate_diction(json.loads(r['content']),passages);save('diction-review.json',v);return ('diction',v['status'])
def requirements():
 v=safe_review(b['topic'],poem,['七绝一首','雪夜访友未遇','与邻家孩子堆雪人并意外尽兴','至少一处用典','不以议论总结'],DeepSeekClient(model='deepseek-reasoner'));save('requirement-review.json',v);return ('requirements',v['confirmed'])
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 for r in pool.map(lambda f:f(),[methods,diction,requirements]):print(r,flush=True)
