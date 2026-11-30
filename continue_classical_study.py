"""Budget-carried recovery, explicitly separated from the original deadline."""
import argparse,hashlib,json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from poetry_agent.client import DeepSeekClient,load_env
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent

def run(args):
    prior=ROOT/args.prior;result_raw=(prior/'result.json').read_bytes();result=json.loads(result_raw)
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    spent=result['budget']['calls']+args.other_spent_calls;remaining=args.total_calls-spent
    if remaining<4:raise ValueError('insufficient remaining calls for replan, verse and independent review')
    topic,sources=binding['topic'],binding['sources'];load_env(ROOT.parent/'poetry-agent/.env')
    store=RunStore(ROOT/args.output,{'origin':str(prior.relative_to(ROOT)),
      'prior_result_sha256':hashlib.sha256(result_raw).hexdigest(),'prior_and_other_spent_calls':spent,
      'total_call_cap':args.total_calls,'remaining_call_cap':remaining,'phase_seconds':args.seconds,
      'writer_thinking':'enabled/low','writer_max_tokens':12000,
      'scope':'One post-fix continuation with changed reasoning settings; not a controlled causal comparison, full GA or uninterrupted old deadline',
      'topic':topic,'sources':sources,'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8'))})
    api=RecordedClient(DeepSeekClient(),store,max_calls=remaining,seconds=args.seconds,generation_tokens=12000)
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
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',config={'max_calls':remaining,
        'seconds':args.seconds,'generation_tokens':12000},progress=phase)
    archive=result['archive'];lookup={c['id']:c for c in archive};attempts=[]
    for h in result['history']:
        parent,child=lookup[h['parent']],lookup[h['child']]
        attempts.append({'child_id':child['id'],'parent_ids':[parent['id']],'operator':h['operator'],
            'exact_parent_duplicate':parent['id'] if parent['poem']==child['poem'] else None,
            'origin':'Observed in prior archived records, not executed in current phase'})
    engine.store.save('variation-attempts.json',attempts)
    parent=max(archive,key=engine._rank_key);operator=engine._operator(parent,3)
    store.save('strategy.json',{'parent_id':parent['id'],'operator':operator,'prior_attempts':attempts})
    child=engine._write('continued-recomposition',3,parent['plan'],parents=[parent],operator=operator,
        problem='此前同文审读有分歧。把不争高下、认取自身的选择当作值得试写的体验，不能把旧赏析当成原诗已实现的证明。新诗须让当前处境与所选体验相接，收束不只宣告泛泛自足；不强制悲喜或剧情。')
    store.save('written.json',child)
    child=engine._read('read-continued-recomposition',[child])[0]
    value={'candidate':child,'strategy':operator,'body_changed':child['poem']['lines']!=parent['poem']['lines'],
      'budget':api.summary(),'cumulative_calls':spent+api.summary()['calls'],'submission':None,
      'scope':'Text reviews saved; full source-bound pronunciation and final delivery review still required'}
    store.save('result.json',value)
    print(json.dumps({'body_changed':value['body_changed'],'poem':child['poem'],'budget':value['budget'],
                     'cumulative_calls':value['cumulative_calls']},ensure_ascii=False),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prior',required=True);p.add_argument('--output',required=True)
    p.add_argument('--total-calls',type=int,default=28);p.add_argument('--other-spent-calls',type=int,default=0)
    p.add_argument('--seconds',type=float,default=220);run(p.parse_args())
