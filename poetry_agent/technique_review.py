"""Independent, source-bound assessment of expressive means in the actual poem."""
import json
from .context_review import body_hash
from .expression_methods import CLASSICAL_READER as READER

SYSTEM=READER+'''
只看原题、编号正文和已核典源，不接收作者构思或拟用手法。只返回JSON：
{"status":"pass|revise|uncertain","methods":["实际成立的表现方式"],"evidence_ids":["p1"],
"allusion_used":false,"source_id":null,"source_quote":"","anchor_ids":[],
"relation":"典源与当下的实际关系或未用典","compression":"省去何种交代或未用典",
"problem":"具体缺陷或无","revision_target":"whole_concept|allusion|syntax|none"}。
用典成立必须引给定典源连续原文，并在正文有可辨锚点。普通描写不因漂亮即自动判通过。
allusion_required为true且正文未实际用典时必须revise。压缩过度、硬贴、套写典源或搭配生硬均退回。
sources是可选资料库，不是必用清单；除非原题明示，不可指定某个典为核心典，也不可要求一首用遍多个典源。
不得仅因琴与笛等器物不同就判典故迁移失败；须判断人物关系、语境和转化是否有实际锚点。
视角可在诗中转换，省略主语也可成立；指出不清须说明有哪两种实质不同且无法辨别的读法，不强迫每句重复人称。
判断词性必须联系整句谓语结构，优先检验自然可通的读法；一个词能作名词，不代表在动词位置只能作名词。不可凭生造的歧义编出人物身份矛盾。
区分明确语义错误与艺术上普通、单薄、偏直。前者须有实际不相容证据，后者说明表达效果不足，不冒充题意冲突。
'''


def validate_technique(value,poem,sources,allusion_required=False):
    passages={f'p{i}':line for i,line in enumerate(poem['lines'],1)}
    if value.get('status') not in ('pass','revise','uncertain'):raise ValueError('invalid technique verdict')
    if type(value.get('allusion_used')) is not bool:raise ValueError('missing allusion verdict')
    if not isinstance(value.get('methods'),list) or any(not isinstance(m,str) or not m.strip() for m in value['methods']):
        raise ValueError('invalid actual methods')
    for key in ('relation','compression','problem'):
        if not isinstance(value.get(key),str) or not value[key].strip():raise ValueError('missing actual judgment')
    for key in ('evidence_ids','anchor_ids'):
        ids=value.get(key)
        if not isinstance(ids,list) or any(i not in passages for i in ids):raise ValueError('invalid body evidence')
    if value['allusion_used']:
        source=sources.get(value.get('source_id'));quote=value.get('source_quote')
        if not source or not isinstance(quote,str) or not quote or quote not in source['text'] or not value['anchor_ids']:
            raise ValueError('unverified allusion relation')
    elif value.get('source_id') is not None or value.get('source_quote') or value['anchor_ids']:
        raise ValueError('contradictory unused allusion')
    if value['status']=='pass' and (not value['methods'] or not value['evidence_ids']):
        raise ValueError('pass without actual expressive evidence')
    if allusion_required and not value['allusion_used']:
        value={**value,'status':'revise','problem':'用典目标未实现；'+value['problem']}
    return {**value,'body_sha256':body_hash(poem['lines']),
            'evidence':[passages[k] for k in value['evidence_ids']],
            'poem_anchor':'；'.join(passages[k] for k in value['anchor_ids']),
            'literary_certification':False}


def review_technique(prompt,poem,sources,client,*,allusion_required=False,save_response=lambda _:None):
    payload={'original_prompt':prompt,'passages':{f'p{i}':line for i,line in enumerate(poem['lines'],1)},
             'sources':sources,'allusion_required':allusion_required}
    response=client.complete(SYSTEM,json.dumps(payload,ensure_ascii=False),timeout=90,max_tokens=6000,thinking='disabled')
    save_response(response)
    return validate_technique(json.loads(response['content']),poem,sources,allusion_required)
