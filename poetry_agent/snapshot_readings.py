"""Batch contextual reading of hash-bound publisher dictionary snapshots.

Collection and interpretation are distinct. Neither a downloaded entry nor a
unique pinyin is a context decision. Metrical targets never enter either reader.
"""
import hashlib,json,re
from pathlib import Path
from urllib.parse import parse_qs,urlparse
from .historical_sources import extract_sections
from .reading_sources import bind_reading_sources


def usable_sense_quote(text):
    if not isinstance(text,str) or not text.strip():return False
    text=text.strip()
    if re.match(r'^(?:拼音|字书标音|韵部)\s*[:：]',text):return False
    if re.fullmatch(r'[〈<][^〉>]+[〉>]',text):return False
    # An orphan citation suffix is not a lexical definition or usage example.
    if re.fullmatch(r'(?:词义区段摘录\s*[:：])?\s*[。；，、）)]*\s*——.*',text):return False
    return True


def sense_passages(card):
    """Literal nonempty publisher lines; IDs avoid paraphrased quotations."""
    return {f's{i}':line for i,line in enumerate(
        (m.group().strip() for m in re.finditer(r'[^\n]+',card['source_quote'])
            if usable_sense_quote(m.group().strip())),1)}


def snapshot_cards(directory,characters):
    """Verify publisher bytes and derive candidate sections, not context passes."""
    from .rhyme_data import historical_lexicon
    from .glyphs import SHA256
    glyph_raw=(Path(__file__).resolve().parents[1]/'third_party/opencc/STCharacters.txt').read_bytes()
    if hashlib.sha256(glyph_raw).hexdigest()!=SHA256:raise ValueError('rhyme glyph source changed')
    aliases={}
    for line in glyph_raw.decode('utf-8').splitlines():
        if not line or line.startswith('#'):continue
        key,values=line.split('\t')
        for variant in values.split():aliases.setdefault(variant,set()).add(key)
    inventory={}
    for readings in historical_lexicon().values():
        for reading in readings:
            label=re.sub(r'^(?:上平|下平|平|上|去|入)[聲声]?[一二三四五六七八九十百]+','',reading.rhyme)
            inventory.setdefault(label,set()).add(reading.tone)
            for alias in aliases.get(label,()):inventory.setdefault(alias,set()).add(reading.tone)
    cards={};unavailable=[]
    for char in sorted(set(characters)):
        stem=Path(directory)/f'U{ord(char):04X}'
        try:
            row=json.loads(stem.with_suffix('.json').read_text(encoding='utf-8'))
            raw=stem.with_suffix('.html').read_bytes();url=urlparse(row['url'])
            if (row['character']!=char or hashlib.sha256(raw).hexdigest()!=row['sha256'] or
                url.scheme!='https' or url.hostname!='sou-yun.cn' or
                url.path!='/QR.aspx' or parse_qs(url.query).get('c')!=[char]):
                raise ValueError('snapshot identity mismatch')
            sections,_=extract_sections(raw.decode('utf-8-sig'))
            if row['sections']!=sections:raise ValueError('snapshot sections changed')
            for index,section in enumerate(sections):
                tones=inventory.get(section['rhyme_label'],set())
                if len(tones)!=1:continue
                ident=f'snapshot-{ord(char):04X}-{row["sha256"][:16]}-{index}'
                cards[ident]={'character':char,'pinyin':section['pinyin'],
                    'tone':next(iter(tones)),'rhyme':section['rhyme_label'],
                    'source':row['url'],'source_quote':section['source_quote'],
                    'source_sha256':row['sha256'],'source_verified':True}
            if not any(c['character']==char for c in cards.values()):unavailable.append(char)
        except (OSError,ValueError,KeyError,TypeError,UnicodeError):unavailable.append(char)
    return cards,unavailable


def select_snapshot_readings(poem,directory,client,*,save_response=lambda _:None,registered_cards=None):
    lines=[''.join(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
    cards,unavailable=snapshot_cards(directory,''.join(lines))
    for ident,card in (registered_cards or {}).items():
        if (card.get('verified') is True and card.get('character') in ''.join(lines) and
            card.get('tone') in ('P','Z') and all(isinstance(card.get(k),str) and card[k].strip()
                for k in ('pinyin','sense','rhyme','source','source_quote'))):
            cards['registered-'+ident]={**card,'source_verified':True}
    cases=[{'id':f'{i}-{j}','line':line,'position':j,'character':char,
        'entries':[{'id':key,'pinyin':c['pinyin'],'sense_passages':sense_passages(c),
                    **({'prior_sense':c['sense']} if c.get('sense') else {})}
                   for key,c in cards.items() if c['character']==char]}
        for i,line in enumerate(lines,1) for j,char in enumerate(line,1)]
    context={'title':poem.get('title',''),'passages':{f'p{i}':s for i,s in enumerate(poem['lines'],1)}}
    response=client.complete('逐字按当前整首诗选择给定字书音义区段，不看格律。返回JSON {"choices":[{"id":"字位","card_id":"给定id或null","sense_id":"该条目sense_passages中的给定编号或null","basis":"覆盖该字的本行连续短语","rationale":"当前语境为何取此义"}]}。全量覆盖；无据则card_id=null。选适用于当前词组的实际释义或用例片段，不选拼音韵部等元数据冒充释义；程序按编号取原文，不自行缩写或拼接引文。不能因唯一候选便默认适用；不能把现代声调当古声。prior_sense若包含旧诗语境，不可将旧人物、情绪、动作移入本诗；只比较当前用法是否受原文支持。',
        json.dumps({**context,'cases':cases},ensure_ascii=False),timeout=90,max_tokens=12000,thinking='disabled')
    save_response(response);rows=json.loads(response['content']).get('choices')
    expected={c['id']:c for c in cases};seen=set();proposals=[];registry={};rejections=[]
    if not isinstance(rows,list) or len(rows)!=len(cases):raise ValueError('incomplete snapshot choices')
    for row in rows:
        key=row.get('id');cid=row.get('card_id')
        if key not in expected or key in seen:raise ValueError('invalid snapshot position')
        seen.add(key)
        if cid is None:continue
        case=expected[key];card=cards.get(cid);quote=row.get('sense_quote');basis=row.get('basis')
        if card and row.get('sense_id') is not None:
            actual=sense_passages(card).get(row['sense_id']) if isinstance(row['sense_id'],str) else None
            if not actual or quote not in (None,'',actual):
                rejections.append({'id':key,'character':case['character'],
                    'reason':'unknown_or_conflicting_sense_reference'})
                continue
            quote=actual
        if (not card or card['character']!=case['character'] or not isinstance(quote,str) or
            not usable_sense_quote(quote) or quote not in card['source_quote'] or not isinstance(basis,str) or not basis or
            not any(case['line'][s:s+len(basis)]==basis and s<=case['position']-1<s+len(basis)
                    for s in range(len(case['line']))) or not row.get('rationale')):
            rejections.append({'id':key,'character':case['character'],
                'reason':'selected_entry_quote_or_context_not_bound'})
            continue
        # Different positions may choose different senses within one section.
        bound=cid+'-'+hashlib.sha256(quote.encode()).hexdigest()[:16]
        registry[bound]={**card,'sense':quote,'verified':True,
            'verification_scope':'Publisher bytes and selected continuous quote, not context approval'}
        i,j=map(int,key.split('-'))
        proposals.append({'line':i,'position':j,'character':card['character'],'card_id':bound,
            **{k:registry[bound][k] for k in ('pinyin','sense','tone','rhyme')},
            'basis':basis,'rationale':row['rationale']})
    checks=[]
    if proposals:
        proposed=[{'id':f'{r["line"]}-{r["position"]}','character':r['character'],
            'pinyin':r['pinyin'],'sense_quote':r['sense'],
            'source_quote':registry[r['card_id']]['source_quote'],'basis':r['basis'],'rationale':r['rationale'],
            'alternative_readings':[{'pinyin':c['pinyin'],'sense_passages':sense_passages(c)}
                for c in cards.values() if c['character']==r['character'] and c['pinyin']!=r['pinyin']]}
            for r in proposals]
        response=client.complete('独立核对每个当前字位的读音与所引释义是否适用于全诗词组，不默认提案正确，不看格律。逐项比较pinyin、sense_quote与rationale是否指向同一字义；理由若实际使用另一读音的义项，须contradicted，不能因该字总体意思猜得通就放行。alternative_readings是竞争音义证据，须比较但不替提案重新选音。允许正常省略、复词、专名与修辞，但不得改变实际字义。返回JSON {"checks":[{"id":"字位","character":"该位字","verdict":"supported|contradicted|uncertain","reason":"具体依据"}]}。覆盖全部给定提案；材料不足弃权。',
            json.dumps({**context,'proposals':proposed},ensure_ascii=False),timeout=90,max_tokens=10000,thinking='disabled')
        save_response(response);checks=json.loads(response['content']).get('checks')
        index={p['id']:p['character'] for p in proposed};seen=set()
        if not isinstance(checks,list) or len(checks)!=len(index):raise ValueError('incomplete snapshot verification')
        for check in checks:
            key=check.get('id')
            if (key not in index or key in seen or check.get('character')!=index[key] or
                check.get('verdict') not in ('supported','contradicted','uncertain') or
                not isinstance(check.get('reason'),str) or not check['reason'].strip()):
                raise ValueError('invalid snapshot verification')
            seen.add(key)
    accepted={c['id'] for c in checks if c['verdict']=='supported'}
    result=bind_reading_sources(poem,[p for p in proposals if f'{p["line"]}-{p["position"]}' in accepted],registry)
    return {**result,'context_verification':checks,'rejected_proposals':rejections,
        'unavailable_source_characters':unavailable,
        'review_origin':'Hash-bound publisher sections, contextual selection and independent exact-position verification'}
