"""Explicit assistant audit of an assistant-authored teaching poem, all 56 slots."""
import hashlib,json,re
from pathlib import Path
from review_fuzhou_teaching import ROOT,OUT,POEM,PROMPT
from poetry_agent.historical_sources import TextExtractor
from poetry_agent.context_review import body_hash
from poetry_agent.qijue_forms import review_forms
from poetry_agent.classical_delivery import submission_gate
from poetry_agent.parallelism_review import validate_parallelism
from classical_diction import passes_diction

# Reading and sense choices are made from context, not selected by target tone.
# Labels refer to the archived dictionary, including historically level 閩.
READINGS={
 '榕':('róng','冬','榕树，榕阴的树种','常绿乔木'),
 '阴':('yīn','侵','榕树的荫影','阴影'),
 '送':('sòng','送','送别友人','送行；送别'),
 '客':('kè','陌','远行的友人','客人'),
 '海':('hǎi','贿','大海；海上云层的处所','大海'),
 '云':('yún','文','海上的云','云'),
 '平':('píng','庚','海云平展的状态','平坦'),
 '负':('fù','有','背负书箱；不是辜负','背负'),
 '笈':('jí','缉','书箱；负笈指携书求学','竹书箱'),
 '东':('dōng','东','东面，东溟指东方海域','东方'),
 '溟':('míng','青','海；东溟非小雨、瀴溟另一读','海'),
 '趁':('chèn','震','利用、赶上晓晴的条件','利用'),
 '晓':('xiǎo','筱','清晨','天刚亮'),
 '晴':('qíng','庚','晴朗天气','晴朗'),
 '鲲':('kūn','元','鲲岛别称中的构词字，不实写大鱼','大鱼'),
 '岛':('dǎo','皓','鲲岛别称的岛字，指海岛','岛'),
 '青':('qīng','青','青灯复词，青荧灯火借指读书生活','青焰焰'),
 '灯':('dēng','蒸','青灯中的灯火','灯'),
 '参':('cān','覃','参究、琢磨学说；非参差、人参','领悟；琢磨'),
 '旧':('jiù','宥','旧有、从前的','从前的；原先的'),
 '说':('shuō','屑','学说、言论；不是劝说的shuì','学说'),
 '闽':('mǐn','真','闽江专名的构词字；今上声而旧韵真为平','闽江'),
 '江':('jiāng','江','闽江的江字，河流','江'),
 '短':('duǎn','旱','蜡烛长度短','两端距离小'),
 '烛':('zhú','沃','蜡烛','蜡烛'),
 '候':('hòu','宥','等候对方新的声音或见解','等候'),
 '新':('xīn','真','与旧相对的新','与“旧”相对'),
 '声':('shēng','庚','声音、发言；新声可兼消息新作新见','声音'),
 '嘤':('yīng','庚','嘤鸣复词，鸟声喻求友','志趣相投的朋友'),
 '鸣':('míng','庚','鸟鸣、发声，借喻友声','鸟叫'),
 '不':('bù','物','否定词，不必；非fǒu','不'),
 '必':('bì','质','必要、一定','一定'),
 '同':('tóng','东','一同、共同','共同'),
 '栖':('qī','齐','栖息；非xī栖遑','栖息'),
 '树':('shù','遇','树木名词；非种植动词','树木\n'),
 '丽':('lì','霁','丽泽复词，两泽相连、朋友讲习的典语','丽泽'),
 '泽':('zé','陌','丽泽复词的沼泽，比喻学友相益','水'),
 '何':('hé','歌','何曾反问，怎曾','什么'),
 '曾':('céng','蒸','何曾复词，反问是否曾经；不是姓zēng','过去发生过'),
 '限':('xiàn','潸','限制在某处','限制'),
 '一':('yī','质','数量一，非历史平声','数词'),
 '城':('chéng','庚','城市','城市'),
 '异':('yì','寘','异日指将来某日','其他'),
 '日':('rì','质','日子；异日复词','日子'),
 '归':('guī','微','归来，返回；非赠送的kuì','返回'),
 '来':('lái','灰','回来，朝说话者方向；非lài','来'),
 '休':('xiū','尤','不要、别；非休息','勿；不要；别'),
 '笑':('xiào','啸','笑话、取笑，亲昵嘱语','嘲笑'),
 '我':('wǒ','哿','送友者自称','自己'),
 '重':('chóng','冬','重新、再次打开；非zhòng重量','再次，另一次，重新，又'),
 '开':('kāi','灰','打开旧书卷','开卷有益'),
 '卷':('juàn','霰','书卷；非juǎn卷起','书籍的通称'),
 '待':('dài','贿','等待、等候友人评说','等待'),
 '君':('jūn','文','尊称友人你；非君主','尊称'),
 '评':('píng','庚','评说、评论旧卷内容','议论是非高下'),
}

def load(path):return json.loads(path.read_text(encoding='utf-8'))
def save(name,value):(OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def run():
    poem=load(OUT/'poem.json');assert poem==POEM
    normal=str.maketrans({'東':'东','賄':'贿','緝':'缉','葉':'叶','銑':'铣','篠':'筱','霽':'霁','嘯':'啸','齊':'齐','質':'质'})
    groups={g['name'][-1].translate(normal):g for g in load(ROOT/'poetry_agent/data/pingshui-excerpts.json')['groups']}
    missing=[];chosen={}
    for char,(pinyin,label,sense,hint) in READINGS.items():
        material=load(OUT/'sources'/f'U{ord(char):04X}.json')
        raw=(OUT/'sources'/f'U{ord(char):04X}.html').read_bytes()
        assert hashlib.sha256(raw).hexdigest()==material['sha256']
        section=next(s for s in material['sections'] if s['pinyin']==pinyin)
        if hint not in section['source_quote']:missing.append((char,hint))
        assert label in section['rhyme_label'],(char,label,section['rhyme_label'])
        chosen[char]=(material,section,groups[label])
    if missing:
        print(json.dumps({'missing_literal_sense_hints':missing},ensure_ascii=False));return
    rows=[];cards={}
    for i,line in enumerate(poem['lines'],1):
        for j,char in enumerate(line,1):
            pinyin,label,sense,hint=READINGS[char];material,section,group=chosen[char]
            text=section['source_quote'];pos=text.index(hint)
            excerpt=text[max(0,pos-12):min(len(text),pos+len(hint)+70)]
            quote=f'字书标音：{section["pinyin"]}；韵部：{section["rhyme_label"]}\n词义区段摘录：{excerpt}'
            reason=f'本句“{line}”中取{sense}，据实际音义区段读{pinyin}，记录{group["name"]}，不由现代声调推旧韵。'
            if char in ('笈','趁'):
                reason+='原页并列两个历史韵部，本录采用常用归部；两者均仄且此字不作韵脚，不声称唯一归部。'
            if char=='溟':
                parser=TextExtractor();parser.feed((OUT/'sources/U6E9F.html').read_text(encoding='utf-8-sig'))
                full=''.join(parser.parts);start=full.index('康熙字典溟');end=full.index('又《廣韻》',start)
                quote+='\n同页康熙区段：'+full[start:end].strip()
                reason+='原页青、迥并列，同页康熙区段把莫经切、音冥、海义与后列莫迥切、音茗分开；此处取海义青韵，不为配谱从二部中任选。'
            if char=='闽':reason+='闽江专名按今音读mǐn；古韵明列真部为平，不能见普通话第三声便判仄。'
            source=material['url']
            if char in ('鲲','岛'):
                quote+='\n复词辞条另证：鯤島，Kūndǎo；Proper noun: Taiwan。'
                source+=' ; https://en.wiktionary.org/w/index.php?title=鯤島&oldid=74112797'
                reason+='另据复词辞条确认鲲岛为专名及Kūndǎo读法，不要求此处实写传说大鱼。'
            if char in ('青','灯'):
                quote+='\n复词辞条另证：青燈，青熒的燈光。青燈黃卷比喻讀書的生活。'
                source+=' ; https://dict.revised.moe.edu.tw/dictView.jsp?ID=101960&la=0&powerMode=0'
            if char=='旧':sense='原有的学说' if i==3 else '原有的书卷'
            key=f'fuzhou-teaching-{i}-{j}'
            row={'line':i,'position':j,'character':char,'pinyin':pinyin,'sense':sense,'tone':group['tone'],
                'rhyme':group['name'],'source':source,'source_quote':quote,'rationale':reason,
                'card_id':key,'source_verified':True}
            rows.append(row);cards[key]={**{k:row[k] for k in ('character','pinyin','sense','tone','rhyme','source','source_quote')},'verified':True}
    ledger={'body_sha256':body_hash(poem['lines']),'status':'pass','genre':'qilv','reviewer_kind':'assistant',
      'decisions':rows,'source_cards':cards,'scope':'Explicit assistant contextual audit of all 56 positions; not autonomous review proof',
      'pronunciation_notes':['参cān；旧说shuō；栖qī；丽lì；何曾céng；重开chóng；书卷juàn。',
        '不必的字典本调为bù bì，普通话连读常读bú bì；一城的字典本调为yī chéng，连读常读yì chéng。变调不改变入声归属。']}
    save('reading-review.json',ledger)
    form=review_forms(poem,ledger,genre='qilv')
    save('covered-form-review.json',form)
    assert form['status']=='pass' and form['matches']==['ping_rhyme']
    text=load(OUT/'text-reviews.json')
    assert text['expression']['status']=='pass' and passes_diction(text['diction'])
    parallelism=validate_parallelism(text['parallelism'],poem)
    assert parallelism['status']=='pass'
    # Preserve the raw model report. These are explicit source/label corrections,
    # not another model sample solicited until it agrees.
    technique=load(OUT/'source-quote-repair/result.json')
    assert technique['status']=='pass' and len(technique['allusion_uses'])==2
    technique['methods']=['嘤鸣求友的化用','丽泽讲习的化用','两地灯下的虚实对照','末联求教位置的变化','中二联对仗相映']
    technique['relation']='《伐木》鸟鸣求友，本诗借嘤鸣承载相知相应，把眼前分隔转为不必同栖一树亦可相应。原典没有规定友人须同树，此处是顺承并拓展，不冒称反用原典。'
    technique['allusion_uses'][0]['relation']=technique['relation']
    technique['allusion_uses'][1]['relation']='《兑》以两泽相丽比朋友讲习。本诗用丽泽压缩相益之义，以何曾限一城拓展到两地学习；前有参旧说、候新声，后有待君评。原典没有同城限制，不冒称反用一条原典禁令。'
    technique['adjudication']={'reviewer_kind':'assistant','raw_report':'source-quote-repair/result.json',
      'corrections':['不把设想对方归来评卷单独认作对面落笔：未从对方的感知回照我。',
                     '两典是顺承与当前空间拓展，不因使用不必、何曾就称反用。'],
      'verse_changed':False}
    from poetry_agent.technique_review import validate_technique
    sources=load(OUT/'binding.json')['sources']
    technique=validate_technique(technique,poem,sources)
    sha=body_hash(poem['lines']);body=''.join(poem['lines'])
    assert len(poem['lines'])==8 and all(len(s)==7 for s in poem['lines'])
    assert not any(word in body for word in ('福州','台湾','臺灣'))
    content={'status':'pass','body_sha256':sha,'reviewer_kind':'assistant',
      'checks':[
        {'requirement':'福州送友人','status':'satisfied','evidence':'榕阴送客；闽江短烛','reason':'榕阴与闽江关联送行之地，送客明确送友。'},
        {'requirement':'远赴台湾留学','status':'satisfied','evidence':'负笈；鲲岛青灯参旧说','reason':'负笈求学、鲲岛别称与参究学说相接，未写成赴任讲学。'},
        {'requirement':'正文不得出现福州、台湾两个词语','status':'satisfied','evidence':'','reason':'已逐字搜索全部56字正文，亦检查臺灣。'},
        {'requirement':'七律','status':'satisfied','evidence':'八句各七字','reason':'指定范围的常规声律、同韵及中二联对仗分别有本稿复核；不冒称穷尽律诗所有格例。'}],
      'diction_review':text['diction'],'require_expression_review':True,'expression_review':text['expression'],
      'scope':'Assistant requirement adjudication plus independent API diction and expression readings'}
    meter={**form,'profile':'ping_rhyme','covered_form_check':form,
           'parallelism_status':'pass','parallelism_review':parallelism,
           'overall_literary_quality_verified':False}
    gate=submission_gate(poem,content_review=content,technique_review=technique,reading_review=ledger,meter_review=meter)
    assert gate['status']=='ready_to_submit',gate['issues']
    for name,value in [('content-review.json',content),('technique-review-resolved.json',technique),
                       ('meter-review.json',meter),('submission-review.json',gate)]:save(name,value)
    save('provenance.json',{'origin':'Assistant original poem, unchanged through review; not API verse',
      'review':'Independent API expression/diction/parallelism/technique reports plus explicit assistant source, reading and method-label adjudication',
      'positions_reviewed':56,'historical_publisher_pages_archived':55,'body_sha256':sha,
      'form':'平起首句入韵，已覆盖的常规可平仄位；第三句首字鲲用平声。',
      'rhyme_feet':['平','晴','声','城','评'],'rhyme_group':'下平聲八庚',
      'not_proven':['Autonomous end-to-end production stability','User aesthetic approval','Improvement of model parameters'],
      'teaching_status':'Explicitly labeled assistant teaching comparison in writer materials, not user-approved; excluded from blind-reader prompts'})
    (OUT/'reviewed-poem.txt').write_text('《'+poem['title']+'》\n'+'\n'.join(poem['lines'])+
      '\n\n来源：助手原创教学对照，正文不是API生成。\n已作独立文本审读及56字音义、旧韵核查；平、晴、声、城、评同属下平八庚。\n参读cān，旧说读shuō，丽读lì，何曾读céng，重开读chóng，书卷读juàn。\n',encoding='utf-8')
    print(json.dumps({'reading_positions':len(rows),'form_status':form['status'],'matches':form['matches']},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
