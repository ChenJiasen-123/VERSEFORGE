"""Assistant source audit of the unchanged output-contract probe, not autonomy proof."""
import gzip,hashlib,json
from pathlib import Path
from poetry_agent.context_review import body_hash,apply_review
from poetry_agent.qijue_forms import review_forms
from poetry_agent.classical_delivery import submission_gate
from classical_diction import passes_diction

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'research/poem-only-final-audit-01'
REV=ROOT/'research/poem-only-text-review-01'
CHOICES=[
 ('手','shǒu','上聲二十五有','用手递书的手'),
 ('递','dì','去聲八霽','传递、交还书'),
 ('残','cán','上平聲十四寒','残旧、不完整；修饰书册'),
 ('编','biān','下平聲一先','书籍、书册；非编纂的动作'),
 ('认','rèn','去聲十二震','辨认'),
 ('未','wèi','去聲五未','尚未'),
 ('真','zhēn','上平聲十一真','认得清楚、真切'),
 ('墨','mò','入聲十三職','纸上书写的墨迹，不是墨锭'),
 ('痕','hén','上平聲十三元','字迹的痕迹'),
 ('浓','nóng','上平聲二冬','墨色深、浓厚'),
 ('淡','dàn','去聲二十八勘','墨色浅淡'),
 ('少','shào','去聲十八嘯','少年人的少，年纪轻；非多少的shǎo'),
 ('年','nián','下平聲一先','少年复词中的年；年轻时的年龄阶段'),
 ('人','rén','上平聲十一真','年轻时的人'),
 ('分','fēn','上平聲十二文','分明复词中的分，合词表示清楚、显然；不读fèn'),
 ('明','míng','下平聲八庚','分明合词表示清楚、显然'),
 ('旧','jiù','去聲二十六宥','旧时、从前的'),
 ('我','wǒ','上聲二十哿','自己；旧我为从前的自己'),
 ('随','suí','上平聲四支','跟随'),
 ('书','shū','上平聲六魚','归还的书册'),
 ('到','dào','去聲二十號','到来；旧我随书到的拟想'),
 ('翻','fān','上平聲十三元','转折副词，反而、却；不必增补翻页动作'),
 ('对','duì','去聲十一隊','面对友人'),
 ('君','jūn','上平聲十二文','对友人的尊称，相当于您'),
 ('颜','yán','上平聲十五刪','面容'),
 ('似','sì','上聲四紙','像、仿佛；非似的shì'),
 ('客','kè','入聲十一陌','客人；此处以如客感写彼此的陌生'),
 ('身','shēn','上平聲十一真','人自身、此身；保留原审读对自我或对方的多义'),
]

def load(path):return json.loads(path.read_text(encoding='utf-8'))
def save(name,obj):(OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    poem=load(OUT/'poem.json');sha=body_hash(poem['lines']);packet=load(OUT/'reading-packet.json')
    assert packet['body_sha256']==sha and ''.join(c[0] for c in CHOICES)==''.join(poem['lines'])
    raw=gzip.decompress((ROOT/'third_party/cc-cedict/cedict.txt.gz').read_bytes()).decode('utf-8')
    compounds=[s for s in raw.splitlines() if s.startswith(('分明 ','少年 '))]
    translate=str.maketrans({'東':'东','覺':'觉','紙':'纸','蕭':'萧','藥':'药','齊':'齐','魚':'鱼','隊':'队','葉':'叶','職':'职','薺':'荠','霽':'霁','嘯':'啸','號':'号','刪':'删'})
    rows=[];cards={}
    for case,(char,pinyin,group,sense) in zip(packet['cases'],CHOICES):
        material=load(OUT/'sources'/f'U{ord(char):04X}.json')
        assert hashlib.sha256((OUT/'sources'/f'U{ord(char):04X}.html').read_bytes()).hexdigest()==material['sha256']
        section=next(s for s in material['sections'] if s['pinyin']==pinyin)
        assert group[-1].translate(translate) in section['rhyme_label']
        tone='P' if group.startswith(('上平','下平')) else 'Z'
        quote=section['source_quote']+'\n原页SHA256 '+material['sha256']
        source=material['url']
        if char in ('分','明','少','年'):
            quote+='\n'+'\n'.join(compounds)
            source+=' ; https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz'
        reason=f'本句“{case["line"]}”取{sense}，读{pinyin}，据字书所列{group}。'
        if char in ('递','淡','似'):
            reason+='原页并列历史韵部；本录采用其中传统读法，不声称唯一。其他所列部亦仄，且本字不是韵脚，不依目标选择普通话读音。'
        i,j=map(int,case['id'].split('-'));cid='poem-only-'+case['id']
        row={'line':i,'position':j,'character':char,'pinyin':pinyin,'sense':sense,'tone':tone,
            'rhyme':group,'source':source,'source_quote':quote,'rationale':reason,'card_id':cid,'source_verified':True}
        rows.append(row);cards[cid]={**{k:row[k] for k in ('character','pinyin','sense','tone','rhyme','source','source_quote')},'verified':True}
    ledger={'body_sha256':sha,'status':'pass','genre':'qijue','reviewer_kind':'assistant',
        'decisions':rows,'source_cards':cards,'scope':'Assistant audit of this fixed text, no model-selected target supplied to reading choices'}
    form=review_forms(poem,ledger)
    assert form['status']=='pass' and form['matches']==['ze_rhyme']
    original=apply_review(poem,'ping_rhyme',ledger)
    meter={**form,'status':'pass','profile':'ze_rhyme','conventional_form_check':form,
        'original_internal_hint_check':original,
        'profile_adjudication':'Original prompt specifies qijue but no starting form; ping_rhyme was an internal study hint. Fixed contextual readings match ze_rhyme with covered regular variants. No reading or verse changed.'}
    content=load(REV/'content-review.json');diction=load(REV/'diction-review.json')
    assert content['confirmed'] and passes_diction(diction)
    expression=load(REV/'expression-review-repaired.json')
    assert expression['status']=='pass' and expression['body_sha256']==sha
    content.update(body_sha256=sha,status='pass',diction_review=diction,
        require_expression_review=True,expression_review=expression)
    technique=load(REV/'technique-review.json')
    # Its first label overstates opposite-side perspective; no one else's
    # imagined perception of the speaker appears. Retain the supported effects.
    technique['methods']=['以物为媒的今昔对照','旧我到来的虚实相生','自我回照与人我陌生感']
    technique['adjudication']={'reviewer_kind':'assistant','raw_report':str(REV.relative_to(ROOT)/'technique-review.json'),
        'finding':'删除对面落笔标签：正文由我辨认书与友人，没有通过对方的感知回照我。不强求兑现写前选中的手法，按实际正文认定。'}
    result=submission_gate(poem,content_review=content,technique_review=technique,
        reading_review=ledger,meter_review=meter)
    assert result['status']=='ready_to_submit'
    for name,value in [('reading-review.json',ledger),('meter-review.json',meter),
        ('content-review-bound.json',content),('technique-review-resolved.json',technique),('submission-review.json',result)]:save(name,value)
    save('provenance.json',{'origin':'Unchanged DeepSeek API poem-only output probe',
        'source_run':'runs/poem-only-output-probe-01','assistant_text_edits':False,
        'reviewer_kind':'Independent API text reviews plus explicit assistant reading, form and method-label audit',
        'limits':'One reviewed work, not automatic pipeline stability or proof the output-contract change improves poetry in general'})
    (OUT/'reviewed-poem.txt').write_text('《'+poem['title']+'》\n'+'\n'.join(poem['lines'])+
        '\n\n正文未改字。仄起首句入韵，采用已核常规可平仄位；真、人、身同属上平十一真。\n少年读shào nián，分明读fēn míng，似读sì；题目还书的还读huán。\n',encoding='utf-8')
    print(result['status'],len(rows),'readings',form['matches'],flush=True)
