"""Focused revision with compact, explicitly adjudicated feedback."""
import json
from dataclasses import asdict
from train_fuzhou_qilv import ROOT,PROMPT,FACTS
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.classical_creation import poem_system
from poetry_agent.core import Poem
from poetry_agent.lushi import specification,evidence
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    poem=json.loads((ROOT/'runs/fuzhou-qilv-recomposition-01/poem.json').read_text(encoding='utf-8'))
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('famu','xueji','hebo')}
    feedback={'origin':'Assistant reading of actual text and archived independent reviews; judgments are revisable, not extra user requirements',
      'preserve':'送友求学与新旧友声相接，不只写风帆明月；嘤鸣可以压缩求友背景。希望朋友在新地方遇到学友，再把新的见闻带回双方的交谈，这可以形成全篇推动。此方向是共创建议，不是原题规定情绪。',
      'repair':[
        {'quote':'故里嘤鸣求友久／他乡学侣足相投','problem':'上下句组织不称，求友久的久又让故里关系偏泛。改成自然相对而参与表达的两句，不以说明代改正文。'},
        {'quote':'负笈乘桴向海陬','problem':'可保留负笈求学；乘桴有其它典源语境，不必硬加一个新典。目的地目前只在诗题，正文可选鲲岛等不犯禁的可辨称谓。'},
        {'quote':'归时共泛五湖舟','problem':'与首句重复舟韵，五湖泛游使收束偏向归隐或游乐；可让结尾接住朋友赴学对双方未来相知的意义，而非再约泛舟。'},
      ],
      'caution':'不必解释典故，不必全用这三源，也不要求悲伤、戏剧冲突或转折；任何修改仍须独立复核。'}
    store=RunStore(ROOT/'runs/fuzhou-qilv-compact-revision-01',{'prompt':PROMPT,'parent':poem,'sources':sources,'feedback':feedback,
       'writer_system_sha256':digest(poem_system(genre='qilv')),'scope':'One compact focused API revision; assistant feedback is explicit; not a full GA'})
    api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),store,max_calls=1,seconds=150)
    target=specification('qilv','ping_rhyme')
    raw=api.call('revision',poem_system(genre='qilv'),{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'poem':poem,
       'feedback':feedback,'metrical_reference':target,'form_note':'所列平起首句入韵是训练参考；可选其他常见正格，但自己核对粘对、同一平水韵及常规可平仄位。字按句义，不造读音。'},thinking='disabled',max_tokens=6500)
    result=asdict(Poem.parse(raw['content']))
    store.save('result.json',{'poem':result,'body_changed':result['lines']!=poem['lines'],
       'meter_diagnostics':{p:evidence(result['lines'],'qilv',p) for p in ('ping_rhyme','ping_no_rhyme','ze_rhyme','ze_no_rhyme')},
       'budget':api.summary(),'submission':None})
    print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__=='__main__':run()
