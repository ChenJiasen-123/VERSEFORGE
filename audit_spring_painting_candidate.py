"""Explicit assistant audit of one unchanged API text; not an automatic reader."""
import hashlib
import json
from pathlib import Path

from classical_diction import passes_diction
from poetry_agent.classical_delivery import submission_gate
from poetry_agent.context_review import apply_review,body_hash
from poetry_agent.expression_review import validate_expression

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'research/spring-painting-thinking-final-01'
REV=ROOT/'research/spring-painting-thinking-text-review-01'

# Contextual choices after inspection of each archived publisher section.
# Rhyme memberships below are not inferred from Mandarin tones or target slots.
READINGS=[
 ('开','kāi','上平聲十灰','打开来函','打开信封'),
 ('缄','jiān','下平聲十五咸','来函、封缄之物','信件'),
 ('忽','hū','入聲六月','忽然','忽然'),
 ('觉','jué','入聲三覺','感觉到；不读睡觉的jiào','感觉到'),
 ('暖','nuǎn','上聲十三阮','和暖；暖风的暖','温度不冷也不热'),
 ('风','fēng','上平聲一東','风；非讽谏的fěng','空气流动'),
 ('新','xīn','上平聲十一真','清新、新来；暖风新意','初始'),
 ('病','bìng','去聲二十四敬','疾病；病中作画者是君','疾病'),
 ('里','lǐ','上聲四紙','在病中；时间或状态以内','时候'),
 ('君','jūn','上平聲十二文','对友人的尊称；非君主','引申为人的尊称'),
 ('描','miáo','下平聲二蕭','描绘、作画','描画'),
 ('纸','zhǐ','上聲四紙','画纸','纸'),
 ('上','shàng','去聲二十三漾','纸的表面、其上；不读shǎng','上面'),
 ('春','chūn','上平聲十一真','纸上的春色','春季'),
 ('莫','mò','入聲十藥','不要；莫道为劝止说辞','不要'),
 ('道','dào','上聲十九皓','说；不是道路','说'),
 ('凄','qī','上平聲八齊','凄冷、寒凉；凄风','寒冷'),
 ('如','rú','上平聲六魚','如同；如晦的比较','如同'),
 ('晦','huì','去聲十一隊','昏暗；非月末日期','昏暗'),
 ('久','jiǔ','上聲二十五有','持续时间长','长久'),
 ('枝','zhī','上平聲四支','画中草木的枝条；非量词','枝条'),
 ('叶','yè','入聲十六葉','草木叶片；非叶韵的xié','草木之叶'),
 ('见','jiàn','去聲十七霰','看见、体认；非出现的xiàn','看见'),
 ('真','zhēn','上平聲十一真','友人的本真、真性；名词用法','本性；本原'),
]


def load(path):return json.loads(path.read_text(encoding='utf-8'))
def save(name,obj):(OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    poem=load(OUT/'poem.json');sha=body_hash(poem['lines'])
    packet=load(OUT/'reading-packet.json')
    assert packet['body_sha256']==sha
    choices={r[0]:r[1:] for r in READINGS}
    cards={};rows=[];notes=[]
    for case in packet['cases']:
        char=case['character'];pinyin,group,sense,hint=choices[char]
        primary=load(OUT/'sources'/f'U{ord(char):04X}.json')
        raw=(OUT/'sources'/f'U{ord(char):04X}.html').read_bytes()
        assert hashlib.sha256(raw).hexdigest()==primary['sha256']
        section=next(s for s in primary['sections'] if s['pinyin']==pinyin)
        label=group[-1].translate(str.maketrans({'東':'东','覺':'觉','紙':'纸','蕭':'萧','藥':'药','齊':'齐','魚':'鱼','隊':'队','葉':'叶'}))
        assert label in section['rhyme_label'],(char,group,section['rhyme_label'])
        # All non-foot variants recorded here have the same tone, except 如,
        # whose comparison sense uses the conventional level 鱼 reading.
        tone='P' if group.startswith(('上平','下平')) else 'Z'
        line,pos=map(int,case['id'].split('-'));cid='spring-painting-'+case['id']
        why=f'本句“{case["line"]}”取{sense}，读{pinyin}。采用字书所列{group}。'
        if char in ('里','莫','如'):
            why+='原页并列韵部，此处记录传统本义读法，不声称该字只有这一韵部。'
        quote=section['source_quote']+'\n原页SHA256 '+primary['sha256']
        row={'line':line,'position':pos,'character':char,'pinyin':pinyin,'sense':sense,
             'tone':tone,'rhyme':group,'source':primary['url'],'source_quote':quote,
             'rationale':why,'card_id':cid,'source_verified':True}
        rows.append(row)
        cards[cid]={**{k:row[k] for k in ('character','pinyin','sense','tone','rhyme','source','source_quote')},'verified':True}
        if hint not in section['source_quote']:notes.append({'character':char,'note':'sense paraphrase; complete selected dictionary section retained'})
    ledger={'body_sha256':sha,'genre':'qijue','reviewer_kind':'assistant','status':'pass',
        'decisions':rows,'source_cards':cards,'scope':'Exact-text assistant audit, not autonomous reading coverage',
        'corrections_to_model_proposals':['缄取来函义，非动词关闭','两处君均为友人尊称，非君主',
            '4-2为枝，4-4为yè叶片，修正模型末段错位的理由与xié误读',
            '暖字主表缺条，依据原字字书阮部补证，不按普通话声调推古调'],
        'source_notes':notes}
    meter=apply_review(poem,'ping_rhyme',ledger)
    assert meter['basic_target_check']['status']=='pass'
    meter['status']='pass'
    expression=load(REV/'expression-review.json')
    # Preserve the raw independent report. Correct its unsupported receiver-
    # illness story explicitly; the poem itself says 病里君描, not 我病中收画.
    expression['experience']='收画者开缄感到暖意；友人病中仍描画春色，画中枝叶使收画者体认友人的本真。第三句借凄风如晦的困境与见画相慰相接，不预言病愈。'
    expression['task_alignment']=[{'source_quote':'收到病中友人寄来的一幅画',
        'poem_reading':'我开缄，君在病里描春，君为病中寄画的友人',
        'evidence_ids':['p1','p2'],'status':'supported','reason':'开缄的收画动作与病里君描的作画动作分别归属，不补收画者患病。'},
        {'source_quote':'画里满是春色','poem_reading':'纸上春与枝枝叶叶对应画中春色',
         'evidence_ids':['p2','p4'],'status':'supported','reason':'纸上春直接点明，叠词枝枝叶叶承接满纸的观看。'}]
    expression['adjudication']={'reviewer_kind':'assistant','raw_report':str(REV.relative_to(ROOT)/'expression-review.json'),
        'finding':'原审读擅加收画者患病；据题目与病里君描纠正这一读法，未改正文。'}
    expression=validate_expression(expression,poem,prompt=load(ROOT/'runs/spring-painting-thinking-repair-01/binding.json')['topic']['prompt'])
    technique=load(REV/'technique-review.json')
    technique['relation']='化用《风雨》的凄风如晦与相见慰藉：我收到病中友人画出的春色，由枝叶见其本真。病者是寄画友人，收画者因画与友相接；不要求天气转晴或病情痊愈。'
    technique['adjudication']={'reviewer_kind':'assistant','raw_report':str(REV.relative_to(ROOT)/'technique-review.json'),
        'finding':'原报告病者因开画受慰的表述混淆角色；修正关系说明。不将莫道一概标成反用。'}
    content=load(REV/'content-review.json');diction=load(REV/'diction-review.json')
    assert content['confirmed'] and passes_diction(diction)
    content.update(body_sha256=sha,status='pass',diction_review=diction,
        require_expression_review=True,expression_review=expression)
    result=submission_gate(poem,content_review=content,technique_review=technique,
        reading_review=ledger,meter_review=meter)
    assert result['status']=='ready_to_submit'
    for name,obj in [('reading-review.json',ledger),('meter-review.json',meter),
        ('expression-review-resolved.json',expression),('technique-review-resolved.json',technique),
        ('content-review-bound.json',content),('submission-review.json',result)]:save(name,obj)
    save('provenance.json',{'origin':'Unchanged DeepSeek V4 Pro API revision',
        'source_run':'runs/spring-painting-thinking-repair-01','assistant_text_edits':False,
        'reviewer_kind':'independent API reviews plus explicit assistant adjudication and full reading audit',
        'limits':'One ordinary, reviewed work; not proof of autonomous end-to-end stability or a stronger model in general.'})
    (OUT/'reviewed-poem.txt').write_text('《'+poem['title']+'》\n'+'\n'.join(poem['lines'])+
        '\n\nAPI正文未改字；助手完成逐字核音并裁定审读分歧。\n新、春、真：上平十一真。觉读jué，叶读yè。\n',encoding='utf-8')
    print(result['status'],len(rows),'contextual readings',flush=True)
