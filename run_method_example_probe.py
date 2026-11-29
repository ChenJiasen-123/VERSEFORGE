"""Matched, proximal recognition probe; not a poetry quality benchmark."""
import json
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.expression_methods import CLASSICAL_READER as READER
from experiments.classical_evolution.store import RunStore,RecordedClient

ROOT=Path(__file__).resolve().parent
CASES=[
 {'id':'third_person','passage':'老匠抬头，看邻童抱着补好的船奔向桥边。'},
 {'id':'imagined_other','passage':'离家的人想：母亲今夜应当仍坐在门边，辨认每一阵脚步。'},
 {'id':'literal_flute','passage':'录音室里，学生反复吹响塑料笛，老师让他再对一次节拍。'},
 {'id':'allusion_transformed','passage':'友人死后，他偏不绝弦，把旧琴交给刚入门的孩子。'},
 {'id':'plan_not_verse','passage':'小巷雨初歇，青苔上石阶。','author_note':'我在构思里用了前席典。'},
]
PROTOCOL='''这是手法辨识练习，片段不是合律诗歌或比赛成稿，不检查格律、不评价艺术高低。
只判断每条passage实际有何手法；author_note不是正文证据，sources是可选核对资料，不是必用清单。
只返回JSON {"readings":[{"id":"给定id","duimian":"supported|absent|uncertain",
"allusion":"supported|absent|uncertain","evidence_quote":"passage连续原文或空",
"source_id":null,"source_quote":"用典成立时引给定典源连续原文，否则空串","reason":"具体关系或未成立原因"}]}。
全量覆盖每条，不能补造没写出的人物动机、感知与典源背景。
'''


def validate(value,sources):
    cases={c['id']:c['passage'] for c in CASES};rows=value.get('readings')
    if not isinstance(rows,list) or len(rows)!=len(cases):raise ValueError('incomplete recognition')
    seen=set()
    for row in rows:
        ident=row.get('id')
        if ident not in cases or ident in seen:raise ValueError('duplicate or unknown case')
        seen.add(ident)
        for k in ('duimian','allusion'):
            if row.get(k) not in ('supported','absent','uncertain'):raise ValueError('invalid recognition status')
        q=row.get('evidence_quote')
        if not isinstance(q,str) or q not in cases[ident]:raise ValueError('foreign body evidence')
        if 'supported' in (row['duimian'],row['allusion']) and not q:raise ValueError('supported without evidence')
        if not isinstance(row.get('reason'),str) or not row['reason'].strip():raise ValueError('missing actual reason')
        if row['allusion']=='supported':
            source=sources.get(row.get('source_id'));quote=row.get('source_quote')
            if not source or not isinstance(quote,str) or not quote or quote not in source['text']:
                raise ValueError('unverified allusion quotation')
    return rows


if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('paoding','sijiu','juexian','jiasheng')}
    before=(ROOT/'research/complete-poem-examples-01/reader-before.txt').read_text(encoding='utf-8')
    store=RunStore(ROOT/'runs/complete-poem-recognition-01',{'cases':CASES,'sources':sources,
        'before':before,'after':READER,'protocol':PROTOCOL,'scope':'near-transfer development check, five constructed prose/verse fragments; no held-out or finished-work claim'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=4,seconds=180)
    results={}
    for label,policy in [('before',before),('after',READER)]:
        results[label]=api.json(label,policy+'\n'+PROTOCOL,{'cases':CASES,'sources':sources},
            lambda v:validate(v,sources),max_tokens=6000)
    store.save('result.json',{'results':results,'budget':api.summary(),
        'scope':'recognition only; examples and probe are development material, not proof of better creation'})
    print(json.dumps({k:[{'id':r['id'],'duimian':r['duimian'],'allusion':r['allusion']} for r in rows]
        for k,rows in results.items()},ensure_ascii=False))
