"""Continue terminal failed development with a changed writing setting, not a replay."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore, RecordedClient
from experiments.classical_evolution.engine import rank_key
from poetry_agent.client import DeepSeekClient, load_env

ROOT=Path(__file__).resolve().parent

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    prior=ROOT/'runs/ferry-verse-development-01'
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    plans=json.loads((prior/'plans.json').read_text(encoding='utf-8'))
    archive=json.loads((prior/'archive.json').read_text(encoding='utf-8'))
    topic,sources=binding['topic'],binding['sources']
    store=RunStore(ROOT/'runs/ferry-verse-completion-02',
        {'prior_directory':str(prior.relative_to(ROOT)),'topic':topic,'sources':sources,
         'plans':plans,'imported_candidates':archive,'writer_system':MethodsEvolution.writer_system,
         'change':'Prior second write terminated output_length. Remaining writes use thinking disabled, max 6000. New example material also present; not a matched quality comparison.',
         'scope':'Continue remaining paths plus one rewrite; no full GA or cleared submission claim'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=18,seconds=480,generation_tokens=6000)
    class CompletionWriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                kw['thinking']='disabled';kw['max_tokens']=6000
            return super().complete(system,user,**kw)
    proxy=CompletionWriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    kernel=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':18,'seconds':480,'generation_tokens':6000},progress=phase)
    for i in (1,2):
        candidate=kernel._write(f'ferry-c{i}',0,plans[i])
        archive.append(kernel._read(f'read-ferry-c{i}',[candidate])[0])
        store.save('archive.json',archive)
    parent=max(archive,key=lambda p:rank_key(p,topic))
    child=kernel._write('ferry-completion-rewrite',1,parent['plan'],parents=[parent],
        operator=kernel._operator(parent,1),problem=(parent.get('review') or {}).get('problem','复核表达关系'))
    archive.append(kernel._read('read-completion-rewrite',[child])[0])
    store.save('archive.json',archive)
    store.save('result.json',{'archive':archive,'best':max(archive,key=lambda p:rank_key(p,topic)),
        'budget':api.summary(),'submission':None,'scope':'Development only; final review and contextual pronunciation audit remain.'})
    print('development_complete',flush=True)
