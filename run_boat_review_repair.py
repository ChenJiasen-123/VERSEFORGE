"""Exposed-case reassessment after removing the generated-contract body veto."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.engine import known_checks,rank_key
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent


def main():
    load_env(ROOT.parent/'poetry-agent/.env')
    old=ROOT/'runs/methods-fresh-boat-01'
    topic=json.loads((old/'effective-topic.json').read_text(encoding='utf-8'))
    archived=json.loads((old/'kernel/state.json').read_text(encoding='utf-8'))['archive'][:3]
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in topic['source_ids']}
    pool=[{k:p[k] for k in ('id','generation','plan','poem','checks')} for p in archived]
    store=RunStore(ROOT/'runs/boat-review-repair-01',{'topic':topic,'sources':sources,'input_poems':pool,
        'entry_code':digest(Path(__file__).read_text(encoding='utf-8')),
        'methods_code':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
        'scope':'same exposed initial poems, no claim of independent generalization'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=16,seconds=480)
    knowledge=json.loads((ROOT/'experiments/classical_expression/knowledge.json').read_text(encoding='utf-8'))
    proxy=KernelClient(api,json.dumps(knowledge,ensure_ascii=False))
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':16,'seconds':480,'generation_tokens':12000},progress=phase)
    reviewed=kernel._read('read-after-veto-removal',pool)
    store.save('reassessed.json',reviewed)
    parent=max(reviewed,key=lambda p:rank_key(p,topic))
    operator=kernel._operator(parent,1)
    child=kernel._write('development-child',1,parent['plan'],parents=[parent],operator=operator,
        problem=(parent.get('review') or {}).get('problem','重新读原题和正文')+
        '；不为证明题中已给的身份与履历而重新罗列它们。把篇幅留给这次修理为何值得被感受。')
    child=kernel._read('read-development-child',[child])[0]
    store.save('result.json',{'reassessed':reviewed,'parent_id':parent['id'],'operator':operator,
        'child':child,'budget':api.summary(),'submission':None,
        'scope':'source-aware review and one actual rewrite on exposed material; final reading clearance not performed'})
    print(json.dumps({'parent_id':parent['id'],'operator':operator,
        'child_scores':(child.get('review') or {}).get('scores'),'budget':api.summary()},ensure_ascii=False))


if __name__=='__main__':main()
