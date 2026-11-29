"""One low-effort thinking continuation, within the prior study's unused call allowance."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    prior=ROOT/'runs/revisit-moved-friend-01'
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    previous=json.loads((prior/'result.json').read_text(encoding='utf-8'))
    topic,sources=binding['topic'],binding['sources'];parent=previous['best']
    allowance=binding['spec']['max_calls']-previous['budget']['calls']
    store=RunStore(prior/'low-effort-repair',{'topic':topic,'sources':sources,'parent':parent,
        'prior_budget':previous['budget'],'max_additional_calls':allowance,
        'writer_system':MethodsEvolution.writer_system,
        'settings':{'thinking':'enabled','reasoning_effort':'low','max_tokens':12000},
        'reference':'https://api-docs.deepseek.com/guides/thinking_mode/',
        'scope':'One exposed continuation with changed reasoning and token settings; not a replicated improvement benchmark.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=allowance,seconds=180,generation_tokens=12000)
    class Writer(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);target=inner.get('metrical_target')
                if target:target['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in row) for row in target['tones']]
                user=json.dumps(data,ensure_ascii=False)
                kw.update(thinking='enabled',reasoning_effort='low',max_tokens=12000)
            return super().complete(system,user,**kw)
    proxy=Writer(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':allowance,'seconds':180,'generation_tokens':12000},progress=phase)
    child=engine._write('low-effort-child',2,parent['plan'],parents=[parent],operator=engine._operator(parent,2),
        problem=(parent.get('review') or {}).get('problem','依据实际缺陷修订'))
    store.save('written.json',child)
    child=engine._read('read-low-effort-child',[child])[0]
    store.save('result.json',{'candidate':child,'budget':api.summary(),'submission':None,
        'scope':'Exact independent literary reviews only; final source-bound requirement and pronunciation audits still required.'})
    print(json.dumps({'issues':len(child['checks']['hard_issues']),
        'method':(child.get('technique_review') or {}).get('status'),'calls':api.summary()['calls']},ensure_ascii=False),flush=True)
