"""Resolve context decisions against a supplied, independently verified registry.

No source is created or verified by this module. A producer must populate the
registry from actual inspected dictionaries; model-supplied URLs are insufficient.
"""
import re
import json
from .context_review import body_hash


def select_registered_readings(poem,registry,client,*,save_response=lambda _:None,verify_context=False):
    """Context-only source-card choice; unavailable senses remain unresolved."""
    cases=[]
    for i,original in enumerate(poem['lines'],1):
        line=''.join(re.findall(r'[\u4e00-\u9fff]',original))
        for j,char in enumerate(line,1):
            options=[{'id':key,'pinyin':card['pinyin'],'sense':card['sense'],
                       'source_quote':card['source_quote']} for key,card in registry.items()
                     if card.get('verified') is True and card['character']==char]
            cases.append({'id':f'{i}-{j}','line':line,'position':j,'character':char,'cards':options})
    context={'title':poem.get('title',''),'passages':{f'p{i}':s for i,s in enumerate(poem['lines'],1)}}
    response=client.complete('按当前整首诗的词组、句义选已核音义卡，不看目标格律。返回JSON {"choices":[{"id":"给定字位","card_id":"给定卡id或null","basis":"覆盖该字的本行连续短语","rationale":"当前义项依据"}]}。每字一次；唯一候选也不代表必然适用。卡片sense可能带旧诗语境，只可作为历史用例，不能把旧诗中的情绪、人物或动作抄入本诗；应选与当前用法相容的卡。人名、复合词须结合标题与全诗辨认；字的通用义可以作为复词构词成分，不强迫当前修辞逐字等于字典释义。无可靠匹配卡就弃权，不猜历史声调。',
        json.dumps({**context,'cases':cases},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='disabled')
    save_response(response)
    try:
        parsed=json.loads(response['content'])
    except (ValueError,TypeError):
        # One bounded structural retry. Keep the same source cards and complete
        # position list; never manufacture the absent tail of a broken reply.
        response=client.complete('上次响应不是完整JSON。重新逐字选择所给卡片，返回完整JSON {"choices":[{"id":"字位","card_id":"卡id或null","basis":"本行连续原文","rationale":"语境理由"}]}。必须覆盖全部字位，不猜缺项，不按格律选读音；无匹配卡就null。',
            json.dumps({**context,'cases':cases},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='disabled')
        save_response(response)
        parsed=json.loads(response['content'])
    rows=parsed.get('choices');index={c['id']:c for c in cases};seen=set();proposals=[]
    if not isinstance(rows,list) or len(rows)!=len(cases):raise ValueError('incomplete contextual source choice')
    for row in rows:
        key=row.get('id');cid=row.get('card_id')
        if key not in index or key in seen:raise ValueError('invalid source choice position')
        seen.add(key);case=index[key]
        if cid is None:continue
        if cid not in {c['id'] for c in case['cards']}:raise ValueError('source card not offered for this character')
        card=registry[cid];i,j=map(int,key.split('-'))
        proposals.append({'line':i,'position':j,'character':case['character'],'card_id':cid,
                          **{k:card[k] for k in ('pinyin','sense','tone','rhyme')},
                          'basis':row.get('basis'),'rationale':row.get('rationale')})
    verification=None
    if verify_context and proposals:
        proposed=[{'id':f'{r["line"]}-{r["position"]}','character':r['character'],
            'line':index[f'{r["line"]}-{r["position"]}']['line'],
            'position':r['position'],'pinyin':r['pinyin'],'sense':r['sense'],
            'source_quote':registry[r['card_id']]['source_quote'],
            'basis':r['basis'],'rationale':r['rationale']} for r in proposals]
        checked=client.complete('独立逐字复核当前句义与所选音义卡是否相容，不看格律，不默认提案正确。'
            '特别检查重复字、多音字、词组、人称和理由错位。职责是核音义，不能要求字典证明诗中人物的具体身份。'
            '例如我取第一人称，君取对人的敬称；若这层字义与当前句法相合，不能仅因字典未证明谁是送友者或收信者便弃权。'
            '人物身份推断属于篇章内容审读；只有实际归属冲突影响了所取字义，或另一个读音义项才适用时，此处才退回。'
            '专名构词有复词证据时须结合全词，不要求每个构词字仍实指其字典实体。只返回JSON '
            '{"checks":[{"id":"给定字位","character":"该位实际字","verdict":"supported|contradicted|uncertain",'
            '"reason":"依据"}]}。每个给定字位恰好一次，义项无据时弃权，不另选卡。',
            json.dumps({**context,'proposals':proposed},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='disabled')
        save_response(checked)
        rows=json.loads(checked['content']).get('checks');expected={p['id']:p['character'] for p in proposed}
        if not isinstance(rows,list) or len(rows)!=len(expected):raise ValueError('incomplete context verification')
        seen=set()
        for row in rows:
            key=row.get('id')
            if (key not in expected or key in seen or row.get('character')!=expected[key] or
                row.get('verdict') not in ('supported','contradicted','uncertain') or
                not isinstance(row.get('reason'),str) or not row['reason'].strip()):
                raise ValueError('invalid context verification')
            seen.add(key)
        supported={r['id'] for r in rows if r['verdict']=='supported'}
        proposals=[p for p in proposals if f'{p["line"]}-{p["position"]}' in supported]
        verification={'checks':rows,'scope':'Independent model context check; not new dictionary evidence'}
    result=bind_reading_sources(poem,proposals,registry)
    if verification is not None:
        result['context_verification']=verification
        rejected={r['id']:r for r in verification['checks'] if r['verdict']!='supported'}
        for item in result['unresolved']:
            i,j,_=item['position'];finding=rejected.get(f'{i}-{j}')
            if finding:
                item.update(reason='context_not_supported',context_verdict=finding['verdict'],
                            context_reason=finding['reason'])
    return result


def bind_reading_sources(poem, proposals, registry):
    decisions=[];unresolved=[]
    lines=[''.join(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
    expected={(i,j,c) for i,s in enumerate(lines,1) for j,c in enumerate(s,1)}
    seen=set()
    for row in proposals:
        key=(row.get('line'),row.get('position'),row.get('character'))
        if key not in expected or key in seen:raise ValueError('invalid or duplicate contextual position')
        seen.add(key);card=registry.get(row.get('card_id'))
        valid=isinstance(card,dict) and card.get('verified') is True
        if valid:
            valid=all(card.get(k)==row.get(k) for k in ('character','pinyin','sense','tone','rhyme'))
            valid=valid and all(isinstance(card.get(k),str) and card[k].strip()
                                for k in ('source','source_quote','sense','pinyin'))
            basis=row.get('basis','');line=lines[key[0]-1];position=key[1]-1
            valid=valid and bool(basis) and any(line[start:start+len(basis)]==basis and
                start<=position<start+len(basis) for start in range(len(line)))
            valid=valid and isinstance(row.get('rationale'),str) and bool(row['rationale'].strip())
        if not valid:
            unresolved.append({'position':key,'reason':'missing_verified_matching_source_or_context'})
            continue
        decisions.append({**row,'source':card['source'],'source_quote':card['source_quote'],
                          'source_verified':True})
    unresolved.extend({'position':p,'reason':'no_contextual_proposal'} for p in sorted(expected-seen))
    return {'body_sha256':body_hash(poem['lines']),'context_title':poem.get('title',''),'status':'pass' if not unresolved else 'unknown',
            'decisions':decisions,'unresolved':unresolved,
            'source_cards':{r['card_id']:registry[r['card_id']] for r in decisions},
            'scope':'registered source match; contextual interpretation remains reviewable'}
