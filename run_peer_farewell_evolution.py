"""Full existing concept/body evolution on a fresh, source-guided practice topic."""
import json
from pathlib import Path
from dataclasses import asdict
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task

ROOT=Path(__file__).resolve().parent
PROMPT='同窗先登第，明日赴任。尚留故里的你写一首送行七绝，至少一处用典；体验、情绪与表达路径由你选择。'

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={key:library[key] for key in ('zusheng','ningwo')}
    task=Task(PROMPT,genre='qijue',qijue_pattern='ping_no_rhyme',max_lines=4)
    topic={'id':'peer-farewell','prompt':PROMPT,'task':asdict(task),'allusion_required':True,
        'requirements':['七绝一首','同窗先登第明日赴任，送行者尚留故里','至少一处用典']}
    store=RunStore(ROOT/'runs/peer-farewell-evolution-01',
        {'topic':topic,'sources':sources,'writer_system':MethodsEvolution.writer_system,
         'concept_system':MethodsEvolution.concept_system,
         'methods_sha256':digest((ROOT/'classical_methods_agent.py').read_text(encoding='utf-8')),
         'writing_settings':{'thinking':'disabled','max_tokens':6000,'added_target':'Chinese 平仄 transcription of same preassigned P/Z pattern'},
         'scope':'Source-guided new-topic practice; original two-generation concept and two-generation verse GA. No broad stability or automatic final-audit claim.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=72,seconds=700,generation_tokens=6000)
    class WriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user)
                inner=data.get('original_input',data)
                target=inner.get('metrical_target') or {}
                target['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in row) for row in target.get('tones',[])]
                user=json.dumps(data,ensure_ascii=False)
                kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=WriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':72,'seconds':700,'generation_tokens':6000,'pairwise':False},progress=phase)
    result=engine.run()
    store.save('result.json',{'evolution':result,'budget':api.summary(),'submission':None,
        'scope':'No final delivery until fresh content, diction, technique and contextual reading audit.'})
    print(json.dumps({'status':result['status'],'candidate_count':result.get('candidate_count'),
        'generations':result.get('completed_generations'),'calls':api.summary()['calls']},ensure_ascii=False),flush=True)
