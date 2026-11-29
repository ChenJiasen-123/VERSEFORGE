"""Whole-poem reading independent of the writer's intended explanation."""
import json
from .context_review import body_hash
from .expression_methods import CLASSICAL_READER

SYSTEM=CLASSICAL_READER+'''
独立读完整正文，不接收作者计划、改稿理由、读者偏好或评分。辨认实际读到的体验及各句的作用。
专看收束是否承接：末句可以添新内容、转折或幻想，关键是它怎样使前文已建立的经验获得新义。
不要求新人物先被点名，不把平静、熟悉意象、省略主语或必要复沓自动判作缺陷；具体投入的持续也可推进。
若你读到怀念、失去、超脱、释然等，指出正文怎样建立它；不能仅靠末句的抽象提示再代补旧事。
主体说法与实际反应的张力不自动是逻辑错误；须看正文能否让这种距离有意味。
只返回JSON {"status":"pass|revise|uncertain","experience":"实际读到的体验，可保留有依据的多义",
"line_functions":[{"passage_id":"p1","function":"此句参与全篇的具体作用"}],
"closure":{"status":"integrated|unconnected|uncertain","evidence_ids":["p1","p4"],
"reading":"末句怎样接住或偏离前文","basis":"实际承接依据或缺口"},"problem":"具体问题或无"}。
逐行全量一次。closure须引用末句及至少一句前文的编号。没有表达关联时不能用赏析补故事来判pass。
艺术上普通但表达成立可pass；pass不等于诗艺优秀。若明确脱节须revise，资料不足须uncertain。
'''

def validate_expression(value,poem):
    passages={f'p{i}':line for i,line in enumerate(poem['lines'],1)}
    if value.get('status') not in ('pass','revise','uncertain'):raise ValueError('invalid expression status')
    for key in ('experience','problem'):
        if not isinstance(value.get(key),str) or not value[key].strip():raise ValueError('missing expression finding')
    rows=value.get('line_functions')
    if (not isinstance(rows,list) or len(rows)!=len(passages) or
        {r.get('passage_id') for r in rows}!=set(passages) or
        any(not isinstance(r.get('function'),str) or not r['function'].strip() for r in rows)):
        raise ValueError('expression reading must cover each actual line')
    closure=value.get('closure') or {};ids=closure.get('evidence_ids');last=f'p{len(passages)}'
    if closure.get('status') not in ('integrated','unconnected','uncertain'):raise ValueError('invalid closure status')
    if (not isinstance(ids,list) or last not in ids or any(k not in passages for k in ids)
            or (len(passages)>1 and not any(k!=last for k in ids))):
        raise ValueError('closure needs ending and prior-line evidence')
    if any(not isinstance(closure.get(k),str) or not closure[k].strip() for k in ('reading','basis')):
        raise ValueError('missing closure basis')
    if value['status']=='pass' and closure['status']!='integrated':raise ValueError('pass with unresolved closure')
    return {**value,'body_sha256':body_hash(poem['lines']),
        'closure':{**closure,'evidence':[passages[k] for k in ids]},
        'scope':'Independent model whole-poem reading; evidence binding is not objective literary certification.'}

def review_expression(prompt,poem,sources,client,*,save_response=lambda _:None):
    payload={'original_prompt':prompt,'passages':{f'p{i}':line for i,line in enumerate(poem['lines'],1)},'sources':sources}
    response=client.complete(SYSTEM,json.dumps(payload,ensure_ascii=False),timeout=60,max_tokens=6000,thinking='disabled')
    save_response(response)
    return validate_expression(json.loads(response['content']),poem)
