"""Last four calls of the original 28-call study; no hidden budget reset."""
import copy,json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.parallelism_review import SYSTEM,validate_parallelism
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent

def run():
    old=json.loads((ROOT/'runs/bridge-last-mooring-recompose-01/result.json').read_text(encoding='utf-8'))
    reviews=json.loads((ROOT/'runs/bridge-last-mooring-text-review-01/result.json').read_text(encoding='utf-8'))
    binding=json.loads((ROOT/'runs/bridge-last-mooring-02/binding.json').read_text(encoding='utf-8'))
    remaining=28-reviews['cumulative_calls']
    if remaining!=4:raise ValueError('unexpected original budget balance')
    store=RunStore(ROOT/'runs/bridge-last-mooring-local-revision-01',{
        'prior_result_sha256':digest(old),'prior_review_sha256':digest(reviews),
        'prior_calls':24,'original_total_cap':28,'scope':'One local revision with fresh body reviews; no guarantee of final qualification'})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(),store,max_calls=remaining,seconds=180,generation_tokens=12000)
    class Writer(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):kw.update(thinking='enabled',reasoning_effort='low',max_tokens=12000)
            return super().complete(system,user,**kw)
    proxy=Writer(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(binding['topic'],binding['sources'],proxy,store.path/'kernel',
        config={'max_calls':remaining,'seconds':180,'generation_tokens':12000},progress=phase)
    parent=copy.deepcopy(old['candidate']);parent['technique_review']=reviews['reports']['technique']
    problem={'technique':reviews['reports']['technique'],'parallelism':reviews['reports']['parallelism'],
        'scope':'保留已建立的自处关系，修补真正影响表达的局部；审查意见不是原题新要求。春潮作认的主语是可通的拟人，不必为迎合歧义批评改坏。原题桥通停渡的关系仍须成立，新堤不自动等于桥。'}
    child=engine._write('local-revision',4,parent['plan'],parents=[parent],operator='diction_revision',
        problem=json.dumps(problem,ensure_ascii=False))
    store.save('written.json',child)
    child=engine._read('read-local-revision',[child])[0]
    parallel=None
    try:parallel=api.json('parallelism-local-revision',SYSTEM,
        {'passages':{f'p{i}':s for i,s in enumerate(child['poem']['lines'],1)}},
        lambda v:validate_parallelism(v,child['poem']))
    except (ValueError,KeyError,TypeError,RuntimeError):pass
    result={'candidate':child,'parallelism':parallel,'body_changed':child['poem']['lines']!=parent['poem']['lines'],
        'budget':api.summary(),'cumulative_calls':24+api.summary()['calls'],'submission':None,
        'scope':'Full pronunciation and final delivery unresolved; negative reports retained'}
    store.save('result.json',result)
    print(json.dumps({'poem':child['poem'],'body_changed':result['body_changed'],
        'technique':(child.get('technique_review') or {}).get('status'),
        'parallelism':(parallel or {}).get('status'),'cumulative_calls':result['cumulative_calls']},ensure_ascii=False))

if __name__=='__main__':run()
