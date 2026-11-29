"""One contextual-phonetic correction while preserving the expressive relation."""
import json
from pathlib import Path
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.store import RunStore,RecordedClient
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    previous=ROOT/'runs/night-song-study-01'
    binding=json.loads((previous/'binding.json').read_text(encoding='utf-8'))
    result=json.loads((previous/'result.json').read_text(encoding='utf-8'))
    parent=result['archive'][-1];topic,sources=binding['topic'],binding['sources']
    dictionary=json.loads((ROOT/'research/historical-source-snapshots/night-song/U5B81.json').read_text(encoding='utf-8'))
    evidence=next(s for s in dictionary['sections'] if s['pinyin']=='nìng')
    feedback=('保留整诗自我表态与朝空座练唱之间的距离，不替人物宣布最终想通；'
        '重写声律冲突的句法，允许改变典语锚点、句序、韵脚。'
        '宁作我之宁为宁愿的nìng、去径，不能选安宁的níng来凑目标平声。'
        '当前比量的词义和语气也需自然明确，不靠玄虚解释维持。'
        '既有有效关系须保留，表达有改动仍由新正文接受盲读；不要只换一个景物字。')
    store=RunStore(ROOT/'runs/night-song-repair-02',{'topic':topic,'sources':sources,'parent':parent,
        'feedback':feedback,'source':{'url':dictionary['url'],'sha256':dictionary['sha256'],'section':evidence},
        'writer_system':MethodsEvolution.writer_system,'origin':'Assistant supplied defects and one inspected reading, no replacement verse.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=8,seconds=240,generation_tokens=6000)
    class Writer(KernelClient):
        def complete(self,system,user,**kw):
            if self.action.startswith('write-'):
                data=json.loads(user);inner=data.get('original_input',data);target=inner.get('metrical_target')
                if target:target['tones_chinese']=[''.join({'P':'平','Z':'仄'}[c] for c in r) for r in target['tones']]
                user=json.dumps(data,ensure_ascii=False);kw.update(thinking='disabled',max_tokens=6000)
            return super().complete(system,user,**kw)
    proxy=Writer(api,creation_poetics='')
    def phase(action):proxy.action=action;print(action,flush=True)
    engine=MethodsEvolution(topic,sources,proxy,store.path/'kernel',
        config={'max_calls':8,'seconds':240,'generation_tokens':6000},progress=phase)
    child=engine._write('night-phonetic-repair',2,parent['plan'],parents=[parent],operator='meter_repair',problem=feedback)
    store.save('written.json',child)
    child=engine._read('read-night-phonetic-repair',[child])[0]
    store.save('result.json',{'candidate':child,'budget':api.summary(),'submission':None,
        'scope':'Development with inspected contextual correction; full final audit still required.'})
    print('repair_complete',flush=True)
