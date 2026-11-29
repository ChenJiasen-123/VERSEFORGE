"""One actual meaning-preserving metrical recomposition, with fresh blind reviews."""
import argparse,json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--model');parser.add_argument('--out',default='ferry-recompose-04')
    parser.add_argument('--thinking',choices=['enabled','disabled'],default='disabled')
    parser.add_argument('--tokens',type=int,default=6000)
    args=parser.parse_args()
    load_env(ROOT.parent/'poetry-agent/.env')
    previous=ROOT/'runs/ferry-verse-completion-02'
    binding=json.loads((previous/'binding.json').read_text(encoding='utf-8'))
    archive=json.loads((previous/'archive.json').read_text(encoding='utf-8'))
    parent=next(p for p in archive if p['id']=='ferry-c2')
    topic,sources=binding['topic'],binding['sources']
    client=DeepSeekClient(model=args.model)
    store=RunStore(ROOT/'runs'/args.out,
        {'topic':topic,'sources':sources,'parent':parent,'writer_system':MethodsEvolution.writer_system,
         'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),'model':client.model,
         'writing_settings':{'thinking':args.thinking,'max_tokens':args.tokens},
         'scope':'One exposed developmental recomposition, no matched comparison or cleared submission'})
    api=RecordedClient(client,store,max_calls=8,seconds=240,generation_tokens=args.tokens)
    class WriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):kw.update(thinking=args.thinking,max_tokens=args.tokens)
            return super().complete(system,user,**kw)
    proxy=WriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':8,'seconds':240,'generation_tokens':args.tokens},progress=phase)
    operator=engine._operator(parent,1)
    assert operator=='prosodic_recompose'
    child=engine._write('recomposed',1,parent['plan'],parents=[parent],operator=operator)
    store.save('written.json',child)
    child=engine._read('read-recomposed',[child])[0]
    store.save('result.json',{'candidate':child,'budget':api.summary(),'submission':None,
        'scope':'Fresh whole-poem and technique review; contextual pronunciation and final audit not yet performed.'})
    print(json.dumps({'hard_issues':len(child['checks']['hard_issues']),
        'technique':(child.get('technique_review') or {}).get('status')},ensure_ascii=False),flush=True)
