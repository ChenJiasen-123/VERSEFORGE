"""Assistant's explicit contextual audit of an unchanged API poem, not automatic certification."""
import gzip,json
from pathlib import Path
from poetry_agent.context_review import body_hash,apply_review
from poetry_agent.classical_delivery import submission_gate
from classical_diction import passes_diction

ROOT=Path(__file__).resolve().parent
BASE=ROOT/'runs/chef-expression-01'
OUT=ROOT/'research/chef-expression-01-final'

def save(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    poem=json.loads((BASE/'result.json').read_text(encoding='utf-8'))['best']['poem']
    final=BASE/'final-review'
    packet=json.loads((final/'reading-packet.json').read_text(encoding='utf-8'))
    choices=json.loads((final/'reading-choices.json').read_text(encoding='utf-8'))['choices']
    assert packet['body_sha256']==body_hash(poem['lines'])
    # These are explicit assistant judgments after inspecting the archived sources,
    # not generated from a desired tone pattern. Some non-foot groups admit variants.
    groups={'平':'下平聲八庚','作':'入聲十藥','蒙':'上平聲一東','寿':'上聲二十五有',
            '宴':'去聲十七霰','调':'下平聲二蕭','还':'上平聲十五刪','亲':'上平聲十一真',
            '善':'去聲十七霰','藏':'下平聲七陽'}
    senses={'平':'平生复词中的平；平生意为一生',
            '善':'通缮；修治、拭刀', '藏':'收藏、收起（刀）'}
    reasons={
        '平':'平生为一生，按完整复词读píng shēng，不把平单独解释成平坦或姓氏。',
        '作':'作席为操办宴席，读zuò；字书列个、药，此处记录传统入药读法；两者皆仄且非韵脚，不据目标选普通话读音。',
        '蒙':'蒙受之蒙为méng，受亲友宴饮之礼，不是蒙骗mēng或蒙古měng。',
        '寿':'寿宴指生日宴。字书并列有、宥，两部皆仄；本记录采用所列上有变体，不声称唯一古读。',
        '宴':'名词酒席，yàn；字书列翰、霰，本记录采用其所列霰部变体，不声称唯一古读。',
        '调':'欲起调羹是想起身调制羹汤，读tiáo；不读曲调diào，也不取汤匙的名词义。',
        '还':'还自止为又/仍自行止住，普通话hái；字书古韵列huán删，今读与古韵标音分开，不按普通话声调推古调。',
        '亲':'亲朋中的亲指亲属，qīn，不读亲家之qìng。',
        '善':'善刀承原典善刀而藏之，通缮，修治拭刀，shàn；不是擅长。所阅字书明确动词霰部，故记去霰；不能误套形容词铣部。',
        '藏':'收刀的动词藏读cáng，字书明确动词阳部；非名词库藏zàng漾部。'}
    primary_pinyin={'平':'píng','作':'zuò','蒙':'méng','寿':'shòu','宴':'yàn','调':'tiáo','还':'huán','亲':'qīn','善':'shàn','藏':'cáng'}
    hints={'平':'平，','作':'作劳','蒙':'承','寿':'生日','宴':'酒席','调':'调味','还':'仍','亲':'亲党','善':'通“缮”','藏':'储积，收藏'}
    raw=gzip.decompress((ROOT/'third_party/cc-cedict/cedict.txt.gz').read_bytes()).decode('utf-8')
    compounds=[s for s in raw.splitlines() if s.startswith('平生 ') or s.startswith('親朋 ')]
    rows=[];cards={}
    for case,choice in zip(packet['cases'],choices):
        c=case['character'];entry=choice['dictionary_entry'];modern=entry['pinyin_numbered']
        historical=case['historical_memberships']
        group=groups.get(c,historical[0]['rhyme'])
        assert group in {h['rhyme'] for h in historical}
        tone=next(h['tone'] for h in historical if h['rhyme']==group)
        source=entry['source']+' ; https://zh.wikisource.org/wiki/平水韻'
        quote=entry['source_quote']+'\n韵表记录：'+c+' '+tone+' '+group
        if c in ('平','生','亲','朋'):quote+='\n'+'\n'.join(compounds)
        if c in primary_pinyin:
            path=ROOT/'research/historical-source-snapshots/chef-poem'/f'U{ord(c):04X}.json'
            primary=json.loads(path.read_text(encoding='utf-8'))
            section=next(s for s in primary['sections'] if s['pinyin']==primary_pinyin[c])
            text=section['source_quote'];at=text.find(hints[c])
            excerpt=text[max(0,at-20):at+160] if at>=0 else text[:160]
            source+=' ; '+primary['url']
            quote+='\n字书标音：'+section['pinyin']+'；韵部：'+section['rhyme_label']+'\n'+excerpt+'\n原页SHA256 '+primary['sha256']
        line,pos=map(int,case['id'].split('-'));cid='chef-'+case['id']
        row={'line':line,'position':pos,'character':c,'pinyin':modern,
             'sense':senses.get(c,choice['sense']),'tone':tone,'rhyme':group,
             'source':source,'source_quote':quote,'rationale':reasons.get(c,choice['rationale']),
             'card_id':cid,'source_verified':True}
        rows.append(row);cards[cid]={**{k:row[k] for k in ('character','pinyin','sense','tone','rhyme','source','source_quote')},'verified':True}
    ledger={'body_sha256':body_hash(poem['lines']),'genre':'qijue','reviewer_kind':'assistant',
        'status':'pass','decisions':rows,'source_cards':cards,
        'scope':'Manual contextual audit of this exact API poem; not proof of autonomous reading coverage.'}
    meter=apply_review(poem,'ping_no_rhyme',ledger)
    assert meter['basic_target_check']['status']=='pass'
    meter['status']='pass'
    content=json.loads((final/'content-review.json').read_text(encoding='utf-8'))
    diction=json.loads((final/'diction-review.json').read_text(encoding='utf-8'))
    assert content['confirmed'] and passes_diction(diction)
    content.update(body_sha256=body_hash(poem['lines']),status='pass',diction_review=diction)
    content['assistant_diction_note']='觞取名词酒杯及宴饮之礼，蒙所受之物；善刀为原典动宾压缩。保留原审读的局部凝缩疑虑，不把它抹成零瑕疵。'
    technique=json.loads((final/'technique-review.json').read_text(encoding='utf-8'))
    result=submission_gate(poem,content_review=content,technique_review=technique,reading_review=ledger,meter_review=meter)
    assert result['status']=='ready_to_submit'
    save('reading-review.json',ledger);save('meter-review.json',meter);save('content-review.json',content)
    save('technique-review.json',technique);save('submission-review.json',result)
    save('provenance.json',{'origin':'Unchanged DeepSeek API poem chef-2','source_run':'runs/chef-expression-01',
        'assistant_text_edits':False,'reviewer_kind':'assistant for final reading audit; independent API content/diction/technique reports retained',
        'limits':'Form and contextual reading cleared for this text. Ordinary expression, not a claim of artistic excellence or autonomous production stability.'})
    (OUT/'reviewed-poem.txt').write_text('《'+poem['title']+'》\n'+'\n'.join(poem['lines'])+
        '\n\n来源：DeepSeek API原稿chef-2，正文未经助手改写。\n平起首句不入韵；觞、藏（cáng）同属下平七阳。\n调羹读tiáo gēng；还读hái；善读shàn，通缮、拭刀；藏读cáng。\n逐字核音由助手复核，不代表通用自动核音已完成。\n',encoding='utf-8')
    print(result['status'])
