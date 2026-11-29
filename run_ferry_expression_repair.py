"""Verify the revised parent ranking on actual archived poems, then repair verse."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.engine import rank_key
from experiments.classical_evolution.store import RunStore,RecordedClient
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    previous=ROOT/'runs/ferry-verse-completion-02'
    binding=json.loads((previous/'binding.json').read_text(encoding='utf-8'))
    archive=json.loads((previous/'archive.json').read_text(encoding='utf-8'))
    topic,sources=binding['topic'],binding['sources']
    ranker=MethodsEvolution.__new__(MethodsEvolution);ranker.topic=topic
    parent=max(archive,key=ranker._rank_key)
    old=max(archive,key=lambda p:rank_key(p,topic))
    store=RunStore(ROOT/'runs/ferry-expression-repair-03',
        {'topic':topic,'sources':sources,'parent':parent,'old_ranking_parent':old['id'],
         'writer_system':MethodsEvolution.writer_system,'thinking':'disabled',
         'scope':'Exposed development repair; no independent quality benchmark or final submission claim'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=12,seconds=360,generation_tokens=6000)
    class WriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=WriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':12,'seconds':360,'generation_tokens':6000},progress=phase)
    store.save('selection.json',{'old_parent':old['id'],'new_parent':parent['id'],
        'new_rank':engine._rank_key(parent),'old_parent_new_rank':engine._rank_key(old)})
    produced=[]
    for i in range(2):
        operator=engine._operator(parent,i+1)
        child=engine._write(f'expression-repair-{i}',i+1,parent['plan'],parents=[parent],operator=operator,
            problem='修复给定基本谱的明确冲突，保留已成立的表达关系与实际用典。判断句不因直抒而必删；不能为修谱退回通用风景。'+(parent.get('review') or {}).get('problem',''))
        child=engine._read(f'read-expression-repair-{i}',[child])[0]
        produced.append(child);store.save('archive.json',produced)
        if not child['checks']['hard_issues'] and (child.get('technique_review') or {}).get('status')=='pass':break
        parent=max([parent,child],key=engine._rank_key)
    store.save('result.json',{'parent_selection':store.load('selection.json'),'children':produced,
        'best':max([binding['parent']] + produced,key=engine._rank_key) if 'parent' in binding else max([parent]+produced,key=engine._rank_key),
        'budget':api.summary(),'submission':None,'scope':'Requires fresh final review and contextual pronunciation audit before delivery.'})
    print('repair_complete',flush=True)
