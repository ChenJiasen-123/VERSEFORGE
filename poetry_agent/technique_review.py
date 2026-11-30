"""Independent, source-bound assessment of expressive means in the actual poem."""
import json
import re
from .context_review import body_hash
from .expression_methods import CLASSICAL_READER as READER

SYSTEM=READER+'''
只看原题、编号正文和已核典源，不接收作者构思或拟用手法。只返回JSON：
{"status":"pass|revise|uncertain","methods":["实际成立的表现方式"],"evidence_ids":["p1"],
"allusion_used":true,"source_id":"给定典源id","source_evidence_id":"该典源的给定片段id","anchor_ids":["p1"],
"relation":"典源与当下的实际关系或未用典","compression":"省去何种交代或未用典",
"allusion_uses":[{"source_id":"给定典源id","source_evidence_id":"该典源的给定片段id","anchor_ids":["p1"],"relation":"此典在正文承担的关系","compression":"此典省去的交代"}],
"problem":"具体缺陷或无","revision_target":"whole_concept|allusion|syntax|none"}。
上例只展示完整字段，不预设正文实际用典。未用典时allusion_used=false，source_id和source_evidence_id均为null，anchor_ids与allusion_uses均为空数组。用典时逐项列正文实际成立的全部典故，单典字段概括主典；id必须从给定资料中选择，不能照抄示例占位文字。
多典时分别辨认承载作用与相互联系，不因一典已足题目最低要求便忽略其他典，也不把多个典故本身当成堆砌。典故所省去的背景不必再用白话说明补齐。
审查各处是否共同推进一种关系、体验或思考，而不是分别完成地点、典故、漂亮描写。不能替正文补出不存在的承接，也不要求每首明说主题或安排戏剧转折。
用典成立必须引给定典源连续原文，并在正文有可辨锚点。普通描写不因漂亮即自动判通过。
引用优先用source_passages中给定的source_evidence_id，不重抄原文；主典与allusion_uses每一项都可填该字段，并省略source_quote。程序会取回实际连续原文。编号必须属于本项source_id；不拼接省略号引文。兼容直接引文时仍须为连续原文，不能同时给出与编号冲突的引文。
allusion_required为true且正文未实际用典时必须revise。压缩过度、硬贴、套写典源或搭配生硬均退回。
sources是可选资料库，不是必用清单；除非原题明示，不可指定某个典为核心典，也不可要求一首用遍多个典源。
先找正文最有辨识度的实际锚点，再判断它对应哪个典源。若已由一个典满足要求，不因资料库另有一个典便要求补写。
例如正文明确写“投桃报李”，先审施报关系；不能仅凭“停箸”“慢吞”又认作庖丁而要求补刀。
普通职业、器具、谨慎或身体动作本身不能独立证明用典。写厨师、刀路或遇阻放缓，不自动等于化用庖丁；
须说明正文还有哪一处独特语词或关系使该典可辨，而不是读过资料库后才把相似气氛回填成典故。
不得仅因琴与笛等器物不同就判典故迁移失败；须判断人物关系、语境和转化是否有实际锚点。
视角可在诗中转换，省略主语也可成立；指出不清须说明有哪两种实质不同且无法辨别的读法，不强迫每句重复人称。
判断词性必须联系整句谓语结构，优先检验自然可通的读法；一个词能作名词，不代表在动词位置只能作名词。不可凭生造的歧义编出人物身份矛盾。
区分明确语义错误与艺术上普通、单薄、偏直。前者须有实际不相容证据，后者说明表达效果不足，不冒充题意冲突。
'''


def source_passages(sources):
    """Stable references to actual contiguous text, not generated quotations."""
    result={}
    for sid in sorted(sources):
        for i,match in enumerate(re.finditer(r'[^。！？；]+[。！？；]?',sources[sid]['text']),1):
            result[f'{sid}:s{i}']={'source_id':sid,'text':match.group()}
    return result


def _resolve_reference(row,references):
    ident=row.get('source_evidence_id')
    if ident is None:return row
    if not isinstance(ident,str) or ident not in references:raise ValueError('unknown source evidence id')
    ref=references[ident]
    if row.get('source_id')!=ref['source_id']:raise ValueError('source evidence belongs to another source')
    if row.get('source_quote') not in (None,'',ref['text']):raise ValueError('conflicting quote and source reference')
    return {**row,'source_quote':ref['text']}


def validate_technique(value,poem,sources,allusion_required=False):
    references=source_passages(sources)
    value=_resolve_reference(value,references)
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
    elif value.get('source_id') is not None or value.get('source_quote') or value.get('source_evidence_id') or value['anchor_ids']:
        raise ValueError('contradictory unused allusion')
    uses=value.get('allusion_uses')
    if uses is not None:
        if not isinstance(uses,list):raise ValueError('invalid allusion uses')
        seen=set();resolved=[]
        for use in uses:
            if not isinstance(use,dict):raise ValueError('invalid allusion item')
            use=_resolve_reference(use,references)
            sid=use.get('source_id');source=sources.get(sid);quote=use.get('source_quote')
            ids=use.get('anchor_ids')
            if (not source or sid in seen or not isinstance(quote,str) or not quote or quote not in source['text'] or
                not isinstance(ids,list) or not ids or any(i not in passages for i in ids) or
                any(not isinstance(use.get(k),str) or not use[k].strip() for k in ('relation','compression'))):
                raise ValueError('unverified multiple allusion relation')
            seen.add(sid)
            resolved.append(use)
        if bool(uses)!=value['allusion_used'] or (uses and value['source_id'] not in seen):
            raise ValueError('inconsistent primary and multiple allusions')
        value={**value,'allusion_uses':resolved}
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
             'sources':sources,'source_passages':source_passages(sources),'allusion_required':allusion_required}
    response=client.complete(SYSTEM,json.dumps(payload,ensure_ascii=False),timeout=90,max_tokens=6000,thinking='disabled')
    save_response(response)
    return validate_technique(json.loads(response['content']),poem,sources,allusion_required)
