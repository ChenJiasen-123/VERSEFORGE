"""Three actual creative iterations with the dedicated classical writer."""
import copy,json
from dataclasses import asdict
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from experiments.classical_evolution.engine import rank_key
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task

ROOT=Path(__file__).resolve().parent
PROMPT='写七绝一首：做了一辈子宴席的厨师，第一次坐在亲友专为自己摆的寿宴上。至少一处用典；由你探索值得表达的体验，不预设被感动或受表彰，不用概念代替具体表达。'


if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    plans=json.loads((ROOT/'runs/complete-poem-transfer-plans-01/result.json').read_text(encoding='utf-8'))['plans']
    plan=copy.deepcopy(plans[1])
    plan['allusion_load']='原典施者投桃、受者报李。此处亲友为我备宴是眼前的给予，我如何回应这份照料是当前新增关系。厨师过往的有偿职业工作不自动等于施恩；咸淡偏差属于他的主观口味，不预定别人客观手艺差。可调整表达，保持源文事实准确。'
    task=Task(PROMPT,genre='qijue',qijue_pattern='ping_no_rhyme',max_lines=4)
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('taoli','paoding')}
    topic={'id':'chef-development','prompt':PROMPT,'task':asdict(task),'allusion_required':True,
        'requirements':['七绝一首','做了一辈子宴席的厨师第一次坐在亲友专为自己摆的寿宴上',
            '至少一处用典','由自己探索体验，不预设被感动或受表彰，不用概念代替具体表达']}
    store=RunStore(ROOT/'runs/chef-expression-01',{'topic':topic,'selected_plan':plan,'original_plan':plans[1],
        'source_role_clarification':'assistant clarified source direction only; no poem words supplied',
        'sources':sources,'writer_code':digest((ROOT/'poetry_agent/classical_creation.py').read_text(encoding='utf-8')),
        'methods_code':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8'))})
    api=RecordedClient(DeepSeekClient(),store,max_calls=18,seconds=600,generation_tokens=16384)
    proxy=KernelClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':18,'seconds':600,'generation_tokens':16384},progress=phase)
    archive=[]
    for generation in range(3):
        parent=max(archive,key=lambda p:rank_key(p,topic)) if archive else None
        operator=kernel._operator(parent,generation) if parent else 'initial'
        current_plan=parent['plan'] if parent else plan
        candidate=kernel._write(f'chef-{generation}',generation,current_plan,
            parents=[parent] if parent else [],operator=operator,
            problem=(parent.get('review') or {}).get('problem','重新核对原题与当前关系') if parent else '初稿')
        candidate=kernel._read(f'read-chef-{generation}',[candidate])[0]
        archive.append(candidate);store.save('archive.json',archive)
        print(json.dumps({'generation':generation,'operator':operator,'scores':(candidate.get('review') or {}).get('scores'),
            'technique':(candidate.get('technique_review') or {}).get('status')},ensure_ascii=False),flush=True)
    store.save('result.json',{'archive':archive,'best':max(archive,key=lambda p:rank_key(p,topic)),
        'budget':api.summary(),'submission':None,
        'scope':'three developmental poems and source-aware reviews; final reading clearance still required'})
