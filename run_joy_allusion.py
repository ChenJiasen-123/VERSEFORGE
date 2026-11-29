import pathlib,json
from dataclasses import asdict
from poetry_agent.core import Poem
from poetry_agent.client import DeepSeekClient,load_env
from experiments.classical_evolution.store import RunStore,RecordedClient
load_env('../poetry-agent/.env')
prompt='写七绝：雪夜访友未遇，却同邻家孩子堆了半夜雪人。至少一处用典。写这一夜意外的尽兴，不以议论总结。'
source={'title':'《世说新语·任诞》47','url':'https://zh.wikisource.org/wiki/世說新語/任誕','text':'忽憶戴安道。時戴在剡，即便夜乘小船就之。經宿方至，造門不前而返。吾本乘興而行，興盡而返，何必見戴？','scope':'原典主动到门不入，非访友不在；本题未遇是新处境，不能说原典戴不在家。可迁移不以见友为唯一收获的关系，不照写原故事。'}
store=RunStore(pathlib.Path('runs/joy-allusion-study-01'),{'prompt':prompt,'source':source,'role':'new emotional-register allusion writing study; no submission until complete review'})
api=RecordedClient(DeepSeekClient(model='deepseek-reasoner'),store,max_calls=3,seconds=180)
def validate(v):
 r=v.get('poems')
 if not isinstance(r,list) or len(r)!=3:raise ValueError('three poems required')
 return [asdict(Poem.parse(json.dumps(p,ensure_ascii=False))) for p in r]
r=api.json('write','写古典诗。用典承担背景与关系，把篇幅留给眼前新的体验；不用典名装饰，不复述典源，不堆古词。写三首不同的七绝，只返回JSON {"poems":[{"title":"","lines":["逐句正文"]}]}。',{'prompt':prompt,'verified_sources':{'fangdai':source}},validate,thinking='enabled',max_tokens=12000)
store.save('poems.json',{'poems':r,'budget':api.summary(),'submission':None})
print('generated',len(r),flush=True)
