"""Resolve context decisions against a supplied, independently verified registry.

No source is created or verified by this module. A producer must populate the
registry from actual inspected dictionaries; model-supplied URLs are insufficient.
"""
import re
import json
from .context_review import body_hash


def select_registered_readings(poem,registry,client,*,save_response=lambda _:None):
    """Context-only source-card choice; unavailable senses remain unresolved."""
    cases=[]
    for i,original in enumerate(poem['lines'],1):
        line=''.join(re.findall(r'[\u4e00-\u9fff]',original))
        for j,char in enumerate(line,1):
            options=[{'id':key,'pinyin':card['pinyin'],'sense':card['sense'],
                       'source_quote':card['source_quote']} for key,card in registry.items()
                     if card.get('verified') is True and card['character']==char]
            cases.append({'id':f'{i}-{j}','line':line,'position':j,'character':char,'cards':options})
    response=client.complete('按当前句义选已核音义卡，不看目标格律。返回JSON {"choices":[{"id":"给定字位","card_id":"给定卡id或null","basis":"覆盖该字的本行连续短语","rationale":"义项依据"}]}。每字一次；唯一候选也不代表必然适用。人名、复合词须按语境辨认，无匹配卡就弃权，不猜历史声调。',
        json.dumps({'cases':cases},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='disabled')
    save_response(response)
    try:
        parsed=json.loads(response['content'])
    except (ValueError,TypeError):
        # One bounded structural retry. Keep the same source cards and complete
        # position list; never manufacture the absent tail of a broken reply.
        response=client.complete('上次响应不是完整JSON。重新逐字选择所给卡片，返回完整JSON {"choices":[{"id":"字位","card_id":"卡id或null","basis":"本行连续原文","rationale":"语境理由"}]}。必须覆盖全部字位，不猜缺项，不按格律选读音；无匹配卡就null。',
            json.dumps({'cases':cases},ensure_ascii=False),timeout=90,max_tokens=8192,thinking='disabled')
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
    return bind_reading_sources(poem,proposals,registry)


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
    return {'body_sha256':body_hash(poem['lines']),'status':'pass' if not unresolved else 'unknown',
            'decisions':decisions,'unresolved':unresolved,
            'source_cards':{r['card_id']:registry[r['card_id']] for r in decisions},
            'scope':'registered source match; contextual interpretation remains reviewable'}
