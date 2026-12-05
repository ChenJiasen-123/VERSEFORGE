"""Whole-poem reading independent of the writer's intended explanation."""
import json
from .context_review import body_hash
from .expression_methods import CLASSICAL_READER

SYSTEM=CLASSICAL_READER+'''
独立读完整正文，不接收作者计划、改稿理由、读者偏好或评分。辨认实际读到的体验及各句的作用。
先分清原题中谁处于何种境况、谁做了什么，再逐句辨认正文实际归给了谁；诗题能补背景，不能替正文改换动作或感受的主体。
你的experience须与正文逐句读法相容。若表达之所以成立依赖把题定处境移给另一人，须指出这一转移有无正文依据；不能因为读得通便把换题判pass。
专看收束是否承接：末句可以添新内容、转折或幻想，关键是它怎样使前文已建立的经验获得新义。
同属书学、水景、离别等语义类别，只能说明材料相关，不能单独证明关系推进。须辨认同一人物的愿望、感知或行动如何在前后相接；不替句中疑难搭配补一层顺畅白话，再用补出的意思证明表达完整。没有语法或篇章支撑的补写应标明为推测。
不要求新人物先被点名，不把平静、熟悉意象、省略主语或必要复沓自动判作缺陷；具体投入的持续也可推进。
若你读到怀念、失去、超脱、释然等，指出正文怎样建立它；不能仅靠末句的抽象提示再代补旧事。
主体说法与实际反应的张力不自动是逻辑错误；须看正文能否让这种距离有意味。
先输出task_alignment，逐项对照原题明示的人物动作或境况；原题未定的不填。source_quote须为原题连续原文，poem_reading写实际读法，不能只重复要求。
status为supported、contradicted或uncertain。题定事实可由题目与正文共同支持，不要求逐项重述；省略未形成冲突可supported，实质换人或读不清才退回。
只返回JSON {"task_alignment":[{"source_quote":"原题连续原文","poem_reading":"谁做什么、谁处于何种境况",
"evidence_ids":["p1"],"status":"supported|contradicted|uncertain","reason":"关系对应或差异"}],
"status":"pass|revise|uncertain","experience":"实际读到的体验，可保留有依据的多义",
"line_functions":[{"passage_id":"p1","function":"此句参与全篇的具体作用"}],
"closure":{"status":"integrated|unconnected|uncertain","evidence_ids":["p1","p4"],
"reading":"末句怎样接住或偏离前文","basis":"实际承接依据或缺口"},"problem":"具体问题或无"}。
逐行全量一次。closure须引用末句及至少一句前文的编号。没有表达关联时不能用赏析补故事来判pass。
艺术上普通但表达成立可pass；pass不等于诗艺优秀。若明确脱节须revise，资料不足须uncertain。
'''

def validate_expression(value,poem,*,prompt=None):
    if not isinstance(value,dict):raise ValueError('expression report must be an object')
    passages={f'p{i}':line for i,line in enumerate(poem['lines'],1)}
    if value.get('status') not in ('pass','revise','uncertain'):raise ValueError('invalid expression status')
    for key in ('experience','problem'):
        if not isinstance(value.get(key),str) or not value[key].strip():raise ValueError('missing expression finding')
    rows=value.get('line_functions')
    if (not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows) or len(rows)!=len(passages) or
        {r.get('passage_id') for r in rows}!=set(passages) or
        any(not isinstance(r.get('function'),str) or not r['function'].strip() for r in rows)):
        raise ValueError('expression reading must cover each actual line')
    closure=value.get('closure') or {}
    if not isinstance(closure,dict):raise ValueError('closure must be an object')
    ids=closure.get('evidence_ids');last=f'p{len(passages)}'
    if closure.get('status') not in ('integrated','unconnected','uncertain'):raise ValueError('invalid closure status')
    if (not isinstance(ids,list) or last not in ids or any(k not in passages for k in ids)
            or (len(passages)>1 and not any(k!=last for k in ids))):
        raise ValueError('closure needs ending and prior-line evidence')
    if any(not isinstance(closure.get(k),str) or not closure[k].strip() for k in ('reading','basis')):
        raise ValueError('missing closure basis')
    if value['status']=='pass' and closure['status']!='integrated':raise ValueError('pass with unresolved closure')
    alignment=value.get('task_alignment')
    if prompt is not None and not isinstance(alignment,list):raise ValueError('missing task alignment')
    if alignment is not None:
        if not isinstance(alignment,list):raise ValueError('invalid task alignment')
        for item in alignment:
            if not isinstance(item,dict):raise ValueError('invalid aligned fact')
            if item.get('status') not in ('supported','contradicted','uncertain'):raise ValueError('invalid alignment verdict')
            for key in ('source_quote','poem_reading','reason'):
                if not isinstance(item.get(key),str) or not item[key].strip():raise ValueError('missing alignment evidence')
            if prompt is not None and item['source_quote'] not in prompt:raise ValueError('alignment must quote original prompt')
            alignment_ids=item.get('evidence_ids')
            if not isinstance(alignment_ids,list) or any(k not in passages for k in alignment_ids):raise ValueError('invalid alignment body evidence')
        if value['status']=='pass' and any(r['status']!='supported' for r in alignment):
            raise ValueError('pass with unresolved task relation')
    return {**value,'body_sha256':body_hash(poem['lines']),
        'closure':{**closure,'evidence':[passages[k] for k in ids]},
        'scope':'Independent model whole-poem reading; evidence binding is not objective literary certification.'}

def review_expression(prompt,poem,sources,client,*,save_response=lambda _:None):
    payload={'original_prompt':prompt,'title':poem.get('title',''),'passages':{f'p{i}':line for i,line in enumerate(poem['lines'],1)},'sources':sources}
    response=client.complete(SYSTEM,json.dumps(payload,ensure_ascii=False),timeout=60,max_tokens=6000,thinking='disabled')
    save_response(response)
    try:
        return validate_expression(json.loads(response['content']),poem,prompt=prompt)
    except (ValueError,KeyError,TypeError) as exc:
        # One format/evidence repair, not a search for a positive verdict.
        # The poem is fixed and both provider responses remain available.
        response=client.complete(SYSTEM+'\n上次报告的JSON结构或原文引证无效。仅返回一个完整JSON对象，保留实际审读判断；不能为了通过校验改判为pass，未解决的关系仍判revise或uncertain。不得改诗。',
            json.dumps({'original_input':payload,'invalid_report':response['content'],
                'validation_error':str(exc)},ensure_ascii=False),timeout=60,max_tokens=6000,thinking='disabled')
        save_response(response)
        return validate_expression(json.loads(response['content']),poem,prompt=prompt)
