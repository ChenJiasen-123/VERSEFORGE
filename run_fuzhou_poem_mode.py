"""One new layout, poem-only Pro draft, blind Flash reviews and one revision.

An explicit model experiment, not the default production model or full GA.
"""
import json
from dataclasses import asdict
from train_fuzhou_qilv import ROOT,PROMPT,FACTS
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from poetry_agent.classical_creation import poem_system
from poetry_agent.method_layout import GUIDE,validate_layout
from poetry_agent.technique_review import review_technique
from poetry_agent.expression_review import review_expression
from poetry_agent.parallelism_review import review_parallelism
from classical_diction import SYSTEM as DICTION,validate_diction
from experiments.classical_evolution.store import RunStore,RecordedClient,digest


def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    old=json.loads((ROOT/'runs/fuzhou-taiwan-qilv-rebuild-01/binding.json').read_text(encoding='utf-8'))
    sources={**old['sources'],
      'xueji':{'title':'《礼记·学记》','text':'獨學而無友，則孤陋而寡聞。','url':'https://zh.wikisource.org/wiki/禮記/學記','scope':'学习需要朋友切磋；不等于离开一个旧友便无从求学。'},
      'famu':{'title':'《诗经·小雅·伐木》','text':'伐木丁丁，鳥鳴嚶嚶。出自幽谷，遷于喬木。嚶其鳴矣，求其友聲。','url':'https://zh.wikisource.org/wiki/詩經/伐木','scope':'鸟求友声，引向人须友生；迁乔可化用，不只贴高升祝词。'},
    }
    root=ROOT/'runs/fuzhou-qilv-poem-mode-01'
    store=RunStore(root,{'prompt':PROMPT,'facts':FACTS,'sources':sources,
      'writer_model':'deepseek-v4-pro','reader_model':'deepseek-flash',
      'writer_system_sha256':digest(poem_system(genre='qilv')),
      'scope':'One independently planned poem, at most one revision, four blind reader axes. Not a full GA; pronunciation audit separate.'})
    writer=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),RunStore(root/'writer',{'parent':store.binding_hash}),
                          max_calls=3,seconds=240,progress=lambda a:print(a,flush=True))
    reader=RecordedClient(DeepSeekClient(model='deepseek-flash'),RunStore(root/'reader',{'parent':store.binding_hash}),
                          max_calls=10,seconds=300,progress=lambda a:print(a,flush=True))
    raw=reader.call('prewriting',GUIDE+'\n只返回JSON {"method_layout":上述布局}，不写诗。',
       {'original_prompt':PROMPT,'facts':FACTS,'sources':sources,
        'previous_failure':'上轮只有拓识、相益的泛泛劝勉，典语挤成丽泽资人胜一堂，尾句有辉光空泛；不要继承这些旧句。',
        'direction':'先想这位送者与友人具体有什么值得写的感受、愿望或认识，喜悦和惜别皆可。求学不只是加读书字眼，别把他写成讲学先生。进阶手法服务所选体验，允许多个典，也可以只用有必要的一典。'},max_tokens=4500)
    plan=validate_layout(json.loads(raw['content'])['method_layout'],sources);store.save('prewriting.json',plan)
    raw=writer.call('draft',poem_system(genre='qilv'),{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,
        'method_layout':plan,'direction':'典雅凝练而不生硬；正文有两地和求学的可辨线索，也有贯穿全诗的人的体验。起式和韵部自选，按句义读音，不编音凑律。'},max_tokens=8000)
    poem=asdict(Poem.parse(raw['content']));store.save('draft.json',poem)
    class Adapter:
        def __init__(self):self.counter=0
        def complete(self,system,user,**kw):
            self.counter+=1
            return reader.call(f'blind-{self.counter:02d}',system,json.loads(user),thinking='disabled',max_tokens=kw.get('max_tokens',6000))
    adapter=Adapter();history=[]
    for n in range(2):
        reports={}
        calls={
          'expression':lambda:review_expression(PROMPT,poem,sources,adapter),
          'technique':lambda:review_technique(PROMPT,poem,sources,adapter),
          'parallelism':lambda:review_parallelism(poem,adapter),
        }
        for name,fn in calls.items():
            try:reports[name]=fn()
            except (ValueError,KeyError,TypeError,RuntimeError) as exc:reports[name]={'status':'incomplete','error':type(exc).__name__}
        passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
        raw=adapter.complete(DICTION,json.dumps({'title':poem['title'],'passages':passages},ensure_ascii=False),max_tokens=6000)
        reports['diction']=validate_diction(json.loads(raw['content']),passages)
        history.append({'poem':poem,'reviews':reports});store.save('history.json',history)
        if n==1:break
        raw=writer.call('revision',poem_system(genre='qilv'),{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,
           'poem':poem,'feedback':reports,'direction':'逐项辨别审读是否有据；修正真实缺陷，保留有效表达。可重组与撤换手法，不以改说明代替改正文。'},max_tokens=8000)
        updated=asdict(Poem.parse(raw['content']));store.save('revision.json',updated)
        if updated['lines']==poem['lines']:
            store.save('unchanged.json',{'body_changed':False,'not_a_completed_repair':True});break
        poem=updated
    store.save('result.json',{'poem':poem,'history':history,'writer_budget':writer.summary(),'reader_budget':reader.summary(),
        'delivery':'text study pending source-bound pronunciation and final review'})
    print(json.dumps({'poem':poem,'calls':writer.summary()['calls']+reader.summary()['calls']},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
