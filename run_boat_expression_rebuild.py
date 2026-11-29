"""One real expression rebuild from the same previously reviewed parent."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent


if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    topic=json.loads((ROOT/'runs/methods-fresh-boat-01/effective-topic.json').read_text(encoding='utf-8'))
    trial=json.loads((ROOT/'runs/boat-review-repair-01/result.json').read_text(encoding='utf-8'))
    parent=next(p for p in trial['reassessed'] if p['id']==trial['parent_id'])
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in topic['source_ids']}
    store=RunStore(ROOT/'runs/boat-expression-rebuild-01',{'topic':topic,'parent':parent,'sources':sources,
        'methods_code':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
        'scope':'one exposed-case expression rebuild compared with prior word-polish child; no held-out claim'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=8,seconds=300)
    knowledge=json.loads((ROOT/'experiments/classical_expression/knowledge.json').read_text(encoding='utf-8'))
    proxy=KernelClient(api,json.dumps(knowledge,ensure_ascii=False))
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':8,'seconds':300,'generation_tokens':12000},progress=phase)
    operator=kernel._operator(parent,1)
    assert operator=='expression_rebuild',operator
    child=kernel._write('expression-child',1,parent['plan'],parents=[parent],operator=operator,
        problem=parent['review']['problem']+'；本轮优先重新组织体验和表现方式，不只换一个较雅的词；可调整构思，不规定反转、剧情或新典。')
    child=kernel._read('read-expression-child',[child])[0]
    store.save('result.json',{'operator':operator,'parent_id':parent['id'],'child':child,
        'budget':api.summary(),'submission':None})
    print(json.dumps({'operator':operator,'scores':(child.get('review') or {}).get('scores'),
        'technique_status':(child.get('technique_review') or {}).get('status'),'budget':api.summary()},ensure_ascii=False))
