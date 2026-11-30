"""Explicit assistant-planned, API-written recomposition, without old verse."""
import json
from dataclasses import asdict
from train_fuzhou_qilv import ROOT,PROMPT,FACTS
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from poetry_agent.classical_creation import poem_system
from poetry_agent.lushi import evidence
from poetry_agent.method_layout import validate_layout
from poetry_agent.technique_review import review_technique
from poetry_agent.expression_review import review_expression
from poetry_agent.parallelism_review import review_parallelism
from classical_diction import SYSTEM as DICTION,validate_diction
from experiments.classical_evolution.store import RunStore,RecordedClient,digest


def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    previous=json.loads((ROOT/'runs/fuzhou-qilv-poem-mode-01/binding.json').read_text(encoding='utf-8'))
    sources=previous['sources']
    plan=validate_layout({'expression_center':'送友赴远方求学，既盼他找到更好的学友、长成新的自己，也意识到自己将不再日日参与他的成长。愿意相送与舍不得失去日常相知同时存在；不预设最后一定释然。',
      'opportunities':[
        {'method':'化用嘤鸣求友','fit':'眼前旧友相送与未来另求友声之间既相接又有距离','gain':'省去友情和新学友背景，让鸟声中的朋友关系变化'},
        {'method':'对面落笔','fit':'设想友人他乡讲习时偶尔想到旧日同窗，反照送者此刻的牵挂','gain':'可使求学与友谊通过异地感知相联；如果正文没有对方的回望便不冒称此法'},
        {'method':'虚实与时间组织','fit':'此刻送行与未来新的讲习生活互相映照','gain':'让成长带来的分隔进入体验，不只写海景与祝愿'}],
      'selected':[{'method':'化用嘤鸣求友','role':'让新旧友声之间承载祝愿与惜别','organization':'从当下送别展开到未来求学与相知的变化；典故不重讲，后文发生当前关系的新内容','source_ids':['famu']}],
      'choice_reason':'助手提出这一新体验作有标注的共创试验，正文全部交API写；并非用户题定情绪。方法是起点，后续允许增加、撤换。'},sources)
    path=ROOT/'runs/fuzhou-qilv-recomposition-01'
    store=RunStore(path,{'prompt':PROMPT,'facts':FACTS,'sources':sources,'prewriting_plan':plan,
        'plan_origin':'assistant-authored experimental expression plan, not user requirement',
        'writer_system_sha256':digest(poem_system(genre='qilv')),'verse_origin':'API only; no assistant verse editing',
        'scope':'One bounded recomposition from a new plan, not a full GA and not proof of stable output'})
    store.save('prewriting-before-verse.json',plan)
    api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),RunStore(path/'writer',{'parent':store.binding_hash}),max_calls=1,seconds=240)
    print('recomposition-pro-low',flush=True)
    raw=api.call('write',poem_system(genre='qilv'),{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'method_layout':plan,
      'direction':'写一首完整七律，中二联句法自然、表意相接。原题未定起式与韵，自己选择常见正格与同一平水韵，不据普通话认平仄。用典可多可少，但真正参与本诗当前关系。表达凝练典雅，不逐句翻译布局，不把结尾写成空泛祝词。'},
      thinking='enabled',reasoning_effort='low',max_tokens=12000)
    poem=asdict(Poem.parse(raw['content']));store.save('poem.json',poem)
    reader=RecordedClient(DeepSeekClient(model='deepseek-flash'),RunStore(path/'reader',{'parent':store.binding_hash}),max_calls=6,seconds=180)
    class Adapter:
        counter=0
        def complete(self,system,user,**kw):
            self.counter+=1;print('blind-'+str(self.counter),flush=True)
            return reader.call(f'review-{self.counter}',system,json.loads(user),thinking='disabled',max_tokens=kw.get('max_tokens',6000))
    adapter=Adapter();reports={}
    jobs={'expression':lambda:review_expression(PROMPT,poem,sources,adapter),
          'technique':lambda:review_technique(PROMPT,poem,sources,adapter),
          'parallelism':lambda:review_parallelism(poem,adapter)}
    for name,fn in jobs.items():
        try:reports[name]=fn()
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:reports[name]={'status':'incomplete','error':type(exc).__name__}
        store.save('reviews.json',reports)
    passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
    raw=adapter.complete(DICTION,json.dumps({'title':poem['title'],'passages':passages},ensure_ascii=False),max_tokens=6000)
    reports['diction']=validate_diction(json.loads(raw['content']),passages)
    meter={p:evidence(poem['lines'],'qilv',p) for p in ('ping_rhyme','ping_no_rhyme','ze_rhyme','ze_no_rhyme')}
    store.save('result.json',{'poem':poem,'reviews':reports,'meter':meter,'writer_budget':api.summary(),'reader_budget':reader.summary(),
      'delivery':'source-bound contextual reading still required'})
    print(json.dumps({'poem':poem,'statuses':{k:r['status'] for k,r in reports.items()}},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
