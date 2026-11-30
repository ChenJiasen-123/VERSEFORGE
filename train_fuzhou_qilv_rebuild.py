"""Explicit new-source rebuild after the first study's inadequate task reading."""
import json
from train_fuzhou_qilv import ROOT,PROMPT,FACTS,REVIEW
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.classical_creation import SYSTEM
from poetry_agent.method_layout import GUIDE
from poetry_agent.lushi import evidence,specification
from experiments.classical_evolution.store import RunStore,RecordedClient

def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    sources={
      'lize':{'title':'《周易·兑》象传','text':'麗澤，兌；君子以朋友講習。','url':'https://zh.wikisource.org/wiki/周易/兌','scope':'两泽相丽与朋友讲习；可写学友相益，不能把地理水流本身自动判为用典。'},
      'hebo':{'title':'《庄子·秋水》','text':'河伯欣然自喜，以天下之美为尽在己。顺流而东行，至于北海，东面而视，不见水端。','url':'https://zh.wikisource.org/wiki/莊子/秋水','scope':'河伯见海知先前自满与见闻局限。求学拓识可化用；不强迫诗中友人自大，也不把北海误说为现实目的地。'},
    }
    store=RunStore(ROOT/'runs/fuzhou-taiwan-qilv-rebuild-01',{'prompt':PROMPT,'facts':FACTS,'sources':sources,
        'origin':'First study ignored study and used a weak visitor allusion; fresh layout and new sources, not a continuation claimed as full GA.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=7,seconds=300,generation_tokens=8000,progress=lambda a:print(a,flush=True))
    def ask(a,s,p,think=False):
        r=api.call(a,s,p,thinking='enabled' if think else 'disabled',max_tokens=10000 if think else 7000,
                   **({'reasoning_effort':'low'} if think else {}))
        v=json.loads(r['content']);store.save(a+'-parsed.json',v);return v
    plan=ask('new-layout',GUIDE+'\n只返回JSON，一份写前布局method_layout，不写正文。',
        {'original_prompt':PROMPT,'sources':sources,'facts':FACTS,
         'failed_trial':'先前变成航行叮嘱，求学只补一个横经，乘兴访戴没有内在必要。不要沿用。',
         'direction':'自选真正有推动力的体验。友人的学业与分隔后的友谊要发生关系；凝练典雅，典故承担省略背景的工作，避免大白话叮嘱。不强制两个典故。'})
    store.save('layout-before-verse.json',plan)
    poem=ask('new-draft',SYSTEM+'\n本次只返回JSON {"title":"","lines":[八句]}。不返回plan/change。',
        {'original_prompt':PROMPT,'sources':sources,'facts':FACTS,'method_layout':plan,
         'metrical_reference':specification('qilv','ping_rhyme'),
         'direction':'按七律写。出发地、目的地、求学、送友都进入诗意；不以题目代替正文。颔颈联自然对仗。原题未指定起式，参考谱可调整；不选错读音凑谱。'},True)
    history=[]
    for n in range(3):
        poem=poem.get('poem',poem)
        report=ask(f'review-{n}',REVIEW,{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'poem':poem,
           'check_carefully':'横经可以是讲授，不能见词便认定留学；正文是否能辨目的地；泛泛临海不能独指台湾。对仗不能只看字数。检查全篇有无真正推进，而不是罗列典语。'})
        diagnostics={p:evidence(poem['lines'],'qilv',p) for p in ('ping_rhyme','ping_no_rhyme','ze_rhyme','ze_no_rhyme')}
        history.append({'poem':poem,'review':report,'meter':diagnostics});store.save('history.json',history)
        if n==2:break
        poem=ask(f'revision-{n+1}',SYSTEM+'\n本次只返回JSON {"title":"","lines":[八句]}。不返回plan/change。',
            {'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'poem':poem,'review':report,
             'meter_diagnostics':diagnostics,'direction':'修正真实问题，保留表达推动力。字音按语境，非所选基本谱冲突不自动判错。不要为所有平仄疑项生造搭配。可增加、撤换手法。'},False)
    store.save('result.json',{'poem':poem,'review':report,'budget':api.summary(),'delivery':'training_not_final_certified'})
    print(json.dumps({'poem':poem,'budget':api.summary()},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
