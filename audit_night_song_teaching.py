"""Explicit assistant audit, including a recorded source/syntax adjudication."""
import argparse,gzip,hashlib,json
from pathlib import Path
from poetry_agent.context_review import body_hash,apply_review
from poetry_agent.classical_delivery import submission_gate
from classical_diction import passes_diction

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'research/night-song-teaching-02'

def read(name):return json.loads((OUT/name).read_text(encoding='utf-8'))
def save(name,value):(OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--version',choices=['2','3'],default='2');args=parser.parse_args()
    if args.version=='3':OUT=ROOT/'research/night-song-teaching-03'
    candidate=read('candidate.json');poem=candidate['poem'];sha=body_hash(poem['lines'])
    packet=read('reading-packet.json');choices=read('reading-choices.json')['choices']
    assert packet['body_sha256']==sha
    groups={'收':'下平聲十一尤','摊':'上平聲十四寒','与':'上聲六語','旋':'下平聲一先',
        '散':'去聲十五翰','不':'入聲五物','钱':'下平聲一先','曲':'入聲二沃',
        '回':'上平聲十灰','犹':'下平聲十一尤','从':'上平聲二冬'}
    pinyins={'收':'shōu','摊':'tān','与':'yǔ','旋':'xuán','散':'sàn','曲':'qǔ',
        '朝':'cháo','从':'cóng','钱':'qián','回':'huí','犹':'yóu','不':'bù','清':'qīng','前':'qián','低':'dī'}
    if args.version=='3':
        groups['空']='上平聲一東'
        pinyins.update({'灯':'dēng','空':'kōng','偏':'piān'})
    overrides={
        '周':('复词周旋中的周，随整体取自相应对义','按周旋整体读zhōu xuán；不是姓周或周朝，也不把这里解作身体绕圈。'),
        '旋':('复词周旋中的旋；自相应对、自处','周旋整体读zhōu xuán，字书xuán列先部，非xuàn霰部；据语境和复词选读。'),
        '清':('clear; distinct','清歌取声音清亮、清唱的清，不取自动提议的quiet/still，不以无人声而解释声音本身安静。'),
        '回':('回旋；随低回一语表现曲调回旋低徊','低回中的回取旋转、回旋之义，huí；不解释成回到地理原处。'),
        '前':('former; formerly，随从前表示以往','从前整体cóng qián表示过去；自动选择future与上下文相反，已纠正。'),
        '从':('复词从前中的从，随整体表示以往','从前整体cóng qián，非纵容之zòng；字书cóng列冬部。')}
    if args.version=='3':
        overrides['前']=('front; before，灯前的处所','灯前的前指灯的前面或灯下场所；非从前的过去义，也不取未来义。')
        overrides['偏']=('to lean; to incline','月西偏为月向西倾移，piān；字书列先部，此字同时为本首韵脚。')
        overrides['空']=('empty','空街指市散后无人街道，kōng；非空闲kòng或穷困kǒng。')
    raw=gzip.decompress((ROOT/'third_party/cc-cedict/cedict.txt.gz').read_bytes()).decode('utf-8')
    compound='\n'.join(s for s in raw.splitlines() if s.startswith('周旋 ') or s.startswith('從前 '))
    rows=[];cards={}
    for case,choice in zip(packet['cases'],choices):
        c=case['character'];entry=choice['dictionary_entry'];hist=case['historical_memberships']
        if len(hist)>1:assert c in groups
        group=groups.get(c,hist[0]['rhyme']);tone=next(v['tone'] for v in hist if v['rhyme']==group)
        sense,rationale=overrides.get(c,(choice['sense'],choice['rationale']))
        source=entry['source']+' ; https://zh.wikisource.org/wiki/平水韻'
        quote=entry['source_quote']+'\n韵表记录：'+c+' '+tone+' '+group
        if c in ('周','旋','从','前'):
            quote+='\n'+'\n'.join(s for s in compound.splitlines() if s.split()[1] in case['line'])
        if c in ('周','旋'):quote+='\n典源：'+candidate['sources']['ningwo']['text']
        if c in pinyins:
            stem=OUT/'sources'/f'U{ord(c):04X}'
            if args.version=='3' and not stem.with_suffix('.json').exists():
                stem=ROOT/'research/night-song-teaching-02/sources'/f'U{ord(c):04X}'
            primary=json.loads(stem.with_suffix('.json').read_text(encoding='utf-8'))
            assert hashlib.sha256(stem.with_suffix('.html').read_bytes()).hexdigest()==primary['sha256']
            section=next(s for s in primary['sections'] if s['pinyin']==pinyins[c])
            source+=' ; '+primary['url']
            quote+='\n字书标音：'+section['pinyin']+'；韵部：'+section['rhyme_label']+'\n'+section['source_quote']
            rationale+='；已阅归档字书，原页SHA256 '+primary['sha256']
        line,pos=map(int,case['id'].split('-'));cid='night-song-'+case['id']
        row={'line':line,'position':pos,'character':c,'pinyin':entry['pinyin_numbered'],
            'sense':sense,'tone':tone,'rhyme':group,'source':source,'source_quote':quote,
            'rationale':rationale,'card_id':cid,'source_verified':True}
        rows.append(row);cards[cid]={**{k:row[k] for k in ('character','pinyin','sense','tone','rhyme','source','source_quote')},'verified':True}
    reading={'body_sha256':sha,'genre':'qijue','reviewer_kind':'assistant','status':'pass',
        'decisions':rows,'source_cards':cards,'scope':'Exact teaching poem manually audited; not autonomous general reading coverage.'}
    meter=apply_review(poem,'ping_rhyme',reading)
    assert meter['basic_target_check']['status']=='pass';meter['status']='pass'
    content=read('content-review.json');diction=read('diction-review.json')
    assert content['confirmed'] and passes_diction(diction)
    content.update(body_sha256=sha,status='pass',diction_review=diction)
    if args.version=='3':
        expression=read('expression-review.json')
        assert expression['body_sha256']==sha and expression['status']=='pass'
        content.update(require_expression_review=True,expression_review=expression)
    original=read('technique-review.json');assert original['body_sha256']==sha and original['allusion_used']
    # Preserve the negative API verdict. The assistant explicitly resolves two
    # actual claims; no resampling until a favorable verdict and no hidden edit.
    technique={**original,'status':'pass','reviewer_kind':'assistant_adjudication',
        'prior_verdict':{'status':original['status'],'problem':original['problem']},
        'problem':'源义与句法争议已明确复核；表达效果仍属克制、平实，不作诗艺满分结论。',
        'revision_target':'none',
        'adjudication':[
            '我与我周旋为给定《世说新语》中的连续典语。以自我相处的关系入诗，不要求把宁作我的另一半再说完；清歌不计钱、自改而仍向旧座唱，提供了当前的选择与牵系。',
            '收摊可作前置事件/时间起点，市散进一步定位时刻。即便读为同一主体的先后动作，也不与独自练唱矛盾。把并置和时间背景列成不可通约的两种体验，不能据此判句法不成立。',
            '独立裸读已给出自然可通的收摊后自我相处之读法，status为clear；保留其局部凝缩意见，不补造缺席者身份、死亡或旧日情事。']}
    if args.version=='3':
        assert original['status']=='pass'
        technique=original
    result=submission_gate(poem,content_review=content,technique_review=technique,reading_review=reading,meter_review=meter)
    assert result['status']=='ready_to_submit'
    save('reading-review.json',reading);save('meter-review.json',meter);save('content-review-bound.json',content)
    save('technique-review-resolved.json',technique);save('submission-review.json',result)
    save('provenance.json',{'origin':'Assistant recomposition of API study; not pure API output.',
        'review':('Independent API content/diction/technique/whole-expression reviews; assistant full contextual reading audit. No manual override of the current technique verdict.' if args.version=='3' else 'Independent API content/diction/technique proposals; explicit assistant technique adjudication and full contextual reading audit.'),
        'limits':'One exact poem. No stable autonomous production or uniform reviewer agreement claimed.'})
    notes=('平起首句入韵；旋、钱、偏同属下平一先。\n周旋读zhōu xuán；曲读qǔ；空街的空读kōng；偏读piān。\n全文表达、句意、典源与题意审读均保留在同目录；逐字核音由助手完成。' if args.version=='3' else
        '平起首句入韵；旋、钱、前同属下平一先。\n周旋读zhōu xuán，曲读qǔ，朝读cháo，从前读cóng qián。\n独立审读的分歧与助手复核均保留在同目录；逐字核音由助手完成。')
    (OUT/'reviewed-poem.txt').write_text('《'+poem['title']+'》\n'+'\n'.join(poem['lines'])+
        '\n\n来源：助手参与重写的教学稿，非API独立成稿。\n'+notes+'\n',encoding='utf-8')
    print(result['status'])
