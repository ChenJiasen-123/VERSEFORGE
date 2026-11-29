"""One editorial-feedback revision of the completed GA archive; no supplied verse."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    prior=ROOT/'runs/peer-farewell-evolution-01'
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    result=json.loads((prior/'result.json').read_text(encoding='utf-8'))
    parent=result['evolution']['best_unfinished'];topic,sources=binding['topic'],binding['sources']
    feedback=('保留比较与自处的关系，重写不自然或声律冲突的句子。'
        '“明日风帆各自开”容易把留者也写成出发，原题只有同窗赴任而自己留在故里。'
        '周旋的旋读xuán，不能借去声候选来凑谱。保留典源关系不等于保留“故山周旋”的搭配。'
        '末句须参与表达：这种自处是坚定、自我安慰，还是其他体验？由你选择，通过全篇关系使它成立。'
        '已给定的平起首句不入韵基本谱不变，各行对照后再输出，不因修谱丢掉实际用典。')
    store=RunStore(ROOT/'runs/peer-farewell-revision-02',
        {'parent':parent,'topic':topic,'sources':sources,'feedback':feedback,
         'origin':'Assistant supplied defects and sense clarification, no replacement verse.',
         'writer_system':MethodsEvolution.writer_system,'prior_budget':result['budget'],
         'scope':'Exposed editorial development after GA; source material changed after the original run; no matched quality comparison.'})
    api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),store,max_calls=14,seconds=360,generation_tokens=6000)
    class WriterClient(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);t=inner.get('metrical_target')
                if t:
                    t['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in row) for row in t['tones']]
                user=json.dumps(data,ensure_ascii=False);kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=WriterClient(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':14,'seconds':360,'generation_tokens':6000},progress=phase)
    child=engine._write('peer-revision',3,parent['plan'],parents=[parent],operator='meter_repair',problem=feedback)
    store.save('written.json',child)
    child=engine._read('read-peer-revision',[child])[0]
    store.save('result.json',{'candidate':child,'budget':api.summary(),'submission':None,
        'scope':'Fresh whole-poem and technique reviews; final contextual reading audit remains.'})
    print(json.dumps({'hard_issues':len(child['checks']['hard_issues']),
        'technique':(child.get('technique_review') or {}).get('status')},ensure_ascii=False),flush=True)
