"""Classical workshop: three distinct panel-accepted works, with every draft saved."""
import hashlib,json,re,time,threading
from itertools import count
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4
from .client import DeepSeekClient
from .core import Poem,Task,SYSTEM,CLASSICAL_AESTHETIC
from .studio import BRIEF_SYSTEM
from .classical_learning import references,manifest,overlap,POLICY
from .rhyme_teaching import guide
from .rhythm_gate import audit
from experiments.vfse_v2_ga.calibrated_panel import judge_calibrated
from experiments.vfse_v2_ga.discovery_judge import quote_in_source
ROOT=Path(__file__).resolve().parents[1]
PROMPT_PATH=Path(__file__).parent/'data/classical-panel-prompts.json'
FORMS={'gushi','wujue','qijue','wulv','qilv','ci','qu'}
REGULATED_FORMS={'wujue','qijue','wulv','qilv'}
SCENE_POLICY='''
你是最终裁决者。根据原题、实际作品、诗体与题材自主判断适用场景，以及表达是否适合该场景。
构思给出的usage_scene只是待评方案，你可以认可或纠正；不要把某诗体固定绑定一种用途，不把所有诗都设为面向观众的展演。
用户举例七绝适合咏唱展演：把这种可能性纳入判断，具体是否适用及影响由你依据本题与诗句裁决。
当你判断用途确为咏唱展演时，应考虑聆听理解、声情节奏、过度雕琢与晦涩是否妨碍表达；
其他用途按其实际需要判断，不统一要求一次听懂。辨别有收益的含蓄复杂性与无效雕琢，不机械以生僻字、典故数量或通俗程度评高低。
自然易懂与典雅含蓄的取舍、用典是否贴切、是否需要改写，均由你结合具体诗句给出有证据的判断，而非套固定审美清单。
工具的格式、重合、韵律与改稿字位变化报告是审查证据，不替你作文学裁决；须阅读并说明实际影响、核验范围与不确定性。
发现确需修改的问题时给出具体意见；确认可以接受时明确keep，不为履职强找问题。
tool_observations.existing_accepted_works列出本批次已有的通过作品。判断本稿是否构成另一首独立作品；
若只是换题、换字或轻微改写同一首而凑数，必须revise并给出重构意见。差异是否充分由你裁决，不套程序相似度阈值。
'''
SCENE_CONTEXT=SCENE_POLICY.replace('你','评审团')
SCENE_REVIEW_PROTOCOL='''
另在同一JSON对象内返回scene_review:{status:"fit|revise",scene:"本次具体使用场景",audience:"读者或听众",
quote:"正文连续原文",rationale:"结合题材、诗体和实际用途的具体判断；仅适用咏唱展演时检查可听懂程度与展演效果"}。
scene_review.status为revise时decision必须为revise，并在suggestions给出对应修改意见。
对tool_observations.required_feedback中的每条意见返回feedback_resolution:[{id:"意见id",resolved:true或false,
quote:"本版正文连续原文",rationale:"据本版说明是否解决"}]；无历史意见时返回空数组。
有任何未解决意见时必须decision=revise，并给后续修改意见。严格复核实际诗句，不接受作者自称已完成。
历史意见仅在两席均明确确认解决后归档；无需每版重复填写已解决编号，但仍须检查前版已解决问题是否回退，发现回退须重新提出修改意见。
'''
ACCEPTANCE_POLICY='''
本规则优先于其他提示中的一般审美优化要求。验收最高优先级是平仄、扣题、表意清晰、自然不晦涩不过度雕琢；原题明示的体式、禁词及内容要求仍须满足。
返回acceptance_review:{meter:{status:"pass|revise|pending",quote:"正文原文",rationale:"具体依据与范围"},clarity:{status,quote,rationale},naturalness:{status,quote,rationale},requirements:{status,quote,rationale}}。
meter须以工具报告为准：提供meter时，rhythm.status为failed则meter必须revise，不得pass或pending；仅有待核字位（pending）时可结合语境判pass或pending，不强制revise，但不得假称已核；缺谱无meter时可pending。七绝须核对meter.report.couplet_check：粘对或押韵failed必须revise，unknown按待核说明，不得宣称通过。不把基本谱之外或读音未定的合法形式机械判错，但不得凭口感撤销明确冲突。
requirements须逐项对照原题，覆盖扣题（题意、原题明示内容、体式、必用/禁用词、句数），quote引正文中落实要求的具体句子；shape_issues含扣题存疑、必用/禁用词或体式不符时requirements必须revise，并在suggestions给出回到题意、保留原题关键词的修改意见。
平仄修订不得删换主题关键词、必用词或核心场景；谱式与题意冲突时重构整句，不得为合谱改题。禁止为合平仄、押韵或粘对改用生僻字、异体字、冷僻词或生造搭配；只能通过调整语序、换常用同义表达或重写整句解决，并保持原意。改稿若因合谱变得难懂或雕琢，clarity/naturalness必须revise，不得以“合律”为由放行。
仅这些验收项不通过、尚有必改意见未解决时decision=revise，并把必须修改的意见写suggestions。
全部验收项通过就decision=keep、suggestions=[]。更精巧的收束、更新奇的意象、用典、情味增强等只作为可选提升，不得因仍有提升空间拒绝通过。
可选意见另返improvement_suggestions:[{quote,problem,suggestion,preserve}]，允许keep同时附可选意见；未选中的可选意见不得自行执行。
场景判断仍由你裁决，只有妨碍本题清晰自然表达或违反用户明示场景时才构成必改；一般展演效果优化写入可选意见。
用户明确勾选的提升会变成本轮修改任务，检查其落实情况，同时重新验收平仄、清晰自然与原题要求；不要擅自加入其他提升。
'''


def allows_non_regulated(prompt):
    """Only explicit user form requests may override the regulated-verse default."""
    prompt=re.sub(r'(?:不要|不写|不用|不作|避免|勿|不是|不得|禁止)(?:写|用|采用|创作)?\s*(?:古风|古体诗?|乐府|散曲|小令|词|曲)','',prompt)
    return bool(re.search(r'古体|古风|乐府|(?:五言|七言|杂言)?古诗体|散曲|小令|词牌|曲牌|天净沙|水调歌头|沁园春|念奴娇|蝶恋花|浣溪沙|鹧鸪天|如梦令|声声慢|虞美人|清平乐|西江月|菩萨蛮|卜算子|满江红|临江仙|[写作填一首阕支].{0,6}[词曲](?:[，。！：\s]|$)|[词曲][，。！：\s]',prompt))


def validate_scene(value):
    if not isinstance(value,dict) or not all(isinstance(value.get(k),str) and value[k].strip() for k in ('scene','audience','goal')):
        return ['usage_scene须有非空scene、audience、goal']
    return []

def decode_panel_json(text):
    """Repair only misplaced known extension fields; never discard trailing data."""
    def unique(pairs):
        obj={}
        for key,value in pairs:
            if key in obj:raise ValueError('重复JSON字段：'+key)
            obj[key]=value
        return obj
    try:return json.loads(text,object_pairs_hook=unique),None
    except json.JSONDecodeError as original:
        if original.msg!='Extra data':raise
        head,end=json.JSONDecoder(object_pairs_hook=unique).raw_decode(text)
        tail=text[end:].lstrip()
        if not isinstance(head,dict) or not tail.startswith(','):raise original
        # The exact provider defect is {...},"rhythm_review":{...},...}.
        fixed=json.loads(text[:end-1]+text[end:],object_pairs_hook=unique)
        added=set(fixed)-set(head)
        if not added or not added<={'rhythm_review','technique_review'} or any(fixed[k]!=v for k,v in head.items()):raise original
        return fixed,'moved_premature_root_closure_before_known_extension_fields'

def restore_quote_breaks(value,source):
    """Restore only omitted line breaks in an otherwise exact adjacent quote."""
    compact=source.replace('\n','');positions=[i for i,c in enumerate(source) if c!='\n']
    changes=[]
    def quote(text):
        if not isinstance(text,str) or text in source:return text
        start=compact.find(text)
        if start<0 or not text:return text
        restored=source[positions[start]:positions[start+len(text)-1]+1]
        changes.append({'before':text,'after':restored});return restored
    def walk(node):
        if isinstance(node,dict):
            for k,v in node.items():
                if k=='quote':node[k]=quote(v)
                elif k=='evidence' and isinstance(v,list):node[k]=[quote(x) for x in v]
                else:walk(v)
        elif isinstance(node,list):
            for v in node:walk(v)
    walk(value);return changes


class Calls:
    def __init__(self,client,directory,feedback=(),max_calls=None,seconds=None):
        self.client=client;self.model=client.model;self.mock=getattr(client,'mock',False)
        self.directory=directory;self.feedback=list(feedback)[-8:];self.limit=max_calls
        self.meter_context={};self.seconds=seconds;self.started=time.monotonic();self.count=0;self.lock=threading.Lock()
        self.on_review=lambda purpose,value:None
        self.on_retry=lambda reason:None
    def call_json(self,*,purpose,system,user,max_tokens=3000,temperature=.2,thinking='disabled',validator=lambda x:[],**kwargs):
        payload=json.loads(user) if isinstance(user,str) else dict(user)
        if purpose=='vfse_v2_pairwise_poem' and self.meter_context:
            payload={**payload,'candidate_tool_observations':{str(n):self.meter_context.get(payload.get('poem_'+str(n),{}).get('text',''),{}) for n in (1,2)}}
        if self.feedback:payload={**payload,'human_review_examples':self.feedback}
        previous=None;previous_output=None
        for attempt in count():
            if self.mock and attempt>=2:break
            with self.lock:
                remaining=float('inf') if self.seconds is None else self.seconds-(time.monotonic()-self.started)
                if (self.limit is not None and self.count>=self.limit) or remaining<=0:raise RuntimeError('本轮评审预算已用尽')
                self.count+=1;identity=self.count
            request=payload if previous is None else {**payload,'protocol_repair':{'errors':previous,'previous_output':previous_output,'instruction':'修复上一份JSON中的失败字段。所有evidence和quote必须逐字复制poem.text中的一个连续片段；优先只引用单个完整诗句的文字，去掉句末标点即可，不拼接跨行诗句，不改任何字或标点。其余正确分析保留。只输出修复后的完整JSON。'}}
            row={'id':identity,'purpose':purpose,'attempt':attempt+1,'system':system,'input':request,'model':self.model}
            try:
                response=self.client.complete(system,json.dumps(request,ensure_ascii=False),timeout=min(90,remaining),max_tokens=max_tokens,temperature=temperature,thinking=thinking)
                row['response']=response;text=response['content'].strip()
                if text.startswith('```'):text='\n'.join(text.splitlines()[1:]).removesuffix('```').strip()
                value,normalization=decode_panel_json(text)
                if normalization:row['json_normalization']=normalization
                if purpose in ('calibrated_panel_substance','calibrated_panel_craft'):
                    poem=payload.get('generated_poem',{})
                    restored=restore_quote_breaks(value,(poem.get('title') or '')+'\n'+poem.get('text',''))
                    if restored:row['quote_line_break_restorations']=restored
                source_check=(payload.get('tool_observations') or {}).get('allusion_source_verification')
                if purpose in ('calibrated_panel_substance','calibrated_panel_craft') and source_check=='not_provided' and isinstance(value,dict):
                    techniques=value.get('technique_review')
                    adjusted=[]
                    if isinstance(techniques,list):
                        for index,technique in enumerate(techniques):
                            if isinstance(technique,dict) and technique.get('source_status')=='verified':
                                technique['source_status']='pending'
                                technique['source_basis']='本轮未提供已核典源证据；原说法仅作线索，出处待核。'
                                adjusted.append(index)
                    if adjusted:row['allusion_status_normalization']={'indices':adjusted,'from':'verified','to':'pending'}
                errors=validator(value)
                if purpose=='vfse_v2_pairwise_poem' and isinstance(value,dict):
                    for number in (1,2):
                        p=payload.get('poem_'+str(number),{})
                        if not quote_in_source(value.get('evidence_'+str(number)),(p.get('title') or '')+'\n'+p.get('text','')):
                            errors.append('成对比较引文不在作品'+str(number)+'中')
                row['validation_errors']=errors
            except (ValueError,TypeError,KeyError) as exc:
                value=None;errors=[type(exc).__name__+': '+str(exc)[:250]];row['validation_errors']=errors
            except Exception as exc:
                row['error']=str(exc)[:300]
                with self.lock:
                    with (self.directory/'api-calls.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
                if self.mock or not isinstance(exc,(RuntimeError,OSError)):raise
                if 'length' in str(exc):max_tokens=min(16384,max_tokens*2)
                previous=['临时调用失败：'+str(exc)[:150]];previous_output=None
                self.on_retry(previous[0])
                time.sleep(min(2,remaining))
                continue
            with self.lock:
                with (self.directory/'api-calls.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
            if not errors:
                if purpose in ('calibrated_panel_substance','calibrated_panel_craft'):self.on_review(purpose,value)
                return value,{'call_id':identity,'model':self.model}
            previous=errors;previous_output=value if value is not None else row.get('response',{}).get('content','')
            self.on_retry('；'.join(errors))
        raise ValueError('评审协议未通过：'+'；'.join(previous))

def normalize_plan(plan,prompt):
    """未明说起式时，七绝默认按「平起首句入韵式」核验。"""
    if isinstance(plan,dict) and plan.get('genre')=='qijue' and not re.search(r'平起|仄起|首句入韵|首句不入韵|入韵式|不入韵',prompt):
        plan['pattern']='ping_rhyme'
    return plan

def validate_plan(value):
    if not isinstance(value,dict):return ['构思须为对象']
    errors=[]
    if value.get('genre') not in FORMS:errors.append('genre须为本轮支持的古典体式，不因词曲尚无谱库而unsupported')
    if not isinstance(value.get('topic'),str) or not value['topic'].strip():errors.append('缺少topic')
    if not isinstance(value.get('directions'),list) or len(value['directions'])!=3 or not all(isinstance(x,str) and x.strip() for x in value['directions']):errors.append('须有三个不同构思方向')
    if type(value.get('selected_direction')) is not int or value['selected_direction'] not in (0,1,2):errors.append('selected_direction须为0、1或2')
    if value.get('genre') in ('wujue','qijue','wulv','qilv') and value.get('pattern') not in ('ping_rhyme','ping_no_rhyme','ze_rhyme','ze_no_rhyme'):errors.append('近体须选基本谱pattern')
    for key in ('requirements','required_words','forbidden_words'):
        if not isinstance(value.get(key),list) or not all(isinstance(x,str) for x in value[key]):errors.append(key+'须为字符串数组')
    errors+=validate_scene(value.get('usage_scene'))
    return errors

def task_data(plan):
    genre=plan['genre'];base={'topic':plan['topic'],'genre':genre,'max_lines':plan.get('max_lines',24),'required_words':plan['required_words'],'forbidden_words':plan['forbidden_words']}
    if type(base['max_lines']) is not int or not 1<=base['max_lines']<=100:base['max_lines']=24
    if genre=='gushi' or genre=='qu':return base
    if genre=='ci':base.update(ci_open=True)
    if genre in ('wujue','qijue'):base[genre+'_pattern']=plan['pattern']
    if genre in ('wulv','qilv'):base['lushi_pattern']=plan['pattern']
    return asdict(Task(**base))

def canonical_poem(value):
    p=Poem.parse(json.dumps(value,ensure_ascii=False),allow_stanza_breaks=True)
    lines=[]
    for line in p.lines:
        if not line:lines.append('');continue
        # Preserve every character and punctuation mark; only expose explicit clause breaks.
        clauses=re.findall(r'[^，。！？；,;.!?]+[，。！？；,;.!?]?',line)
        lines.extend(x.strip() for x in clauses if x.strip())
    return {'title':p.title,'lines':lines}

def number(text):
    if text.isdigit():return int(text)
    digits={'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}
    if text in digits:return digits[text]
    if '十' in text:
        a,b=text.split('十',1);return (digits.get(a,1)*10)+digits.get(b,0)
    return None

def validate_poem(value):
    try:Poem.parse(json.dumps(value,ensure_ascii=False),allow_stanza_breaks=True);return []
    except (ValueError,TypeError):return ['须返回非空标题和逐句字符串数组lines']

def editorial_evidence(value,poem):
    errors=[];source=(poem.get('title') or '')+'\n'+poem.get('text','')
    if value.get('decision') not in ('keep','revise'):errors.append('decision须为keep或revise')
    rows=value.get('suggestions')
    if not isinstance(rows,list):return errors+['suggestions须为数组']
    if value.get('decision')=='revise' and not rows:errors.append('revise须给具体建议')
    if value.get('decision')=='keep' and rows:errors.append('keep不得强塞修改建议')
    for row in rows:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ('quote','problem','suggestion','preserve')):errors.append('建议须有引文、问题、改法和保留项');continue
        if not quote_in_source(row['quote'],source):errors.append('建议引文不在待评作品中')
    return errors

def optional_improvements(version):
    return [{**row,'id':seat+'-improve-'+str(i),'reviewer':seat}
        for seat,review in (version.get('panel',{}).get('review',{}).get('split_raw',{})).items()
        for i,row in enumerate(review.get('improvement_suggestions',[]))]

def assess(poem,plan,prompt,transport,config,selection,required_feedback=(),revision_context=None,existing_accepted=()):
    context={**checks(poem,task_data(plan),prompt),'allusion_source_verification':'not_provided',
             'usage_scene':plan['usage_scene'],'genre':plan['genre'],'required_feedback':list(required_feedback),
             'revision_context':revision_context,'existing_accepted_works':list(existing_accepted)}
    def validate_review(value,source):
        errors=editorial_evidence(value,source)
        acceptance=value.get('acceptance_review')
        if not isinstance(acceptance,dict):errors.append('缺少优先验收acceptance_review')
        else:
            for key in ('meter','clarity','naturalness','requirements'):
                item=acceptance.get(key)
                if not isinstance(item,dict) or item.get('status') not in ('pass','revise','pending') or not all(isinstance(item.get(k),str) and item[k].strip() for k in ('quote','rationale')):
                    errors.append('验收项不完整：'+key);continue
                if not quote_in_source(item['quote'],source['text']):errors.append('验收引文不在正文中：'+key)
                if item['status']!='pass' and value.get('decision')=='keep':errors.append('优先验收未通过，不能接受：'+key)
            meter=acceptance.get('meter');requirements=acceptance.get('requirements')
            if context['rhythm']['status']=='failed' and (not isinstance(meter,dict) or meter.get('status')!='revise'):
                errors.append('工具基本谱检出明确平仄/韵部冲突，meter须判revise，不得pass或pending')
            if context.get('shape_issues') and (not isinstance(requirements,dict) or requirements.get('status')!='revise'):
                errors.append('工具检出原题硬性要求未落实（扣题/体式/必用禁用词），requirements须判revise并给出修改意见')
        optional=value.get('improvement_suggestions')
        if not isinstance(optional,list):errors.append('improvement_suggestions须为数组')
        else:
            for row in optional:
                if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ('quote','problem','suggestion','preserve')):errors.append('可选提升须有引文、问题、方向和保留项')
                elif not quote_in_source(row['quote'],source['text']):errors.append('可选提升引文不在正文中')
        rhythm=value.get('rhythm_review',{})
        if not isinstance(rhythm,dict) or rhythm.get('status')!=context['rhythm']['status']:errors.append('rhythm_review.status须忠实反映工具报告，不得自行认证')
        for key in ('basis','revision_constraints'):
            rows=rhythm.get(key) if isinstance(rhythm,dict) else None
            if not isinstance(rows,list) or not rows or not all(isinstance(x,str) and x.strip() for x in rows):errors.append('rhythm_review.'+key+'须为非空说明数组')
        techniques=value.get('technique_review')
        if not isinstance(techniques,list):errors.append('technique_review须为数组')
        else:
            text=(source.get('title') or '')+'\n'+source.get('text','')
            for t in techniques:
                if not isinstance(t,dict) or not all(isinstance(t.get(k),str) and t[k].strip() for k in ('name','quote','mechanism','effect','source_status','source_basis')):errors.append('手法须有原句、机制、作用及典源状态');continue
                if not quote_in_source(t['quote'],text):errors.append('手法引文不在原诗中')
                if t['source_status'] not in ('not_applicable','verified','pending'):errors.append('典源状态无效')
                if t['source_status']=='verified':errors.append('本轮未提供已核典源证据，典源必须保留pending')
        scene=value.get('scene_review')
        if not isinstance(scene,dict) or scene.get('status') not in ('fit','revise') or not all(isinstance(scene.get(k),str) and scene[k].strip() for k in ('scene','audience','quote','rationale')):
            errors.append('缺少完整的场景适配与易懂性评审scene_review')
        elif not quote_in_source(scene['quote'],source['text']):errors.append('场景评审引文不在正文中')
        elif scene['status']=='revise' and value.get('decision')!='revise':errors.append('场景不适配时必须要求修订')
        resolutions=value.get('feedback_resolution')
        required={r['id'] for r in required_feedback}
        if not isinstance(resolutions,list):errors.append('feedback_resolution须为数组')
        else:
            ids=[]
            for row in resolutions:
                if not isinstance(row,dict) or type(row.get('resolved')) is not bool or not all(isinstance(row.get(k),str) and row[k].strip() for k in ('id','quote','rationale')):
                    errors.append('意见复核须有id、resolved、quote和rationale');continue
                ids.append(row['id'])
                if not quote_in_source(row['quote'],source['text']):errors.append('意见复核引文不在本版正文中')
                if not row['resolved'] and value.get('decision')!='revise':errors.append('尚有意见未解决，不能接受')
            if len(ids)!=len(set(ids)) or set(ids)!=required:
                errors.append('须逐项复核全部历史意见，不能遗漏或增加id；缺少：'+','.join(sorted(required-set(ids)))+'；多余：'+','.join(sorted(set(ids)-required)))
            if isinstance(acceptance,dict) and all(isinstance(acceptance.get(k),dict) and acceptance[k].get('status')=='pass' for k in ('meter','clarity','naturalness','requirements')) and all(isinstance(r,dict) and r.get('resolved') is True for r in resolutions) and value.get('decision')=='revise':
                errors.append('优先指标及必改意见已全部通过，应keep；其他提升只能放入improvement_suggestions，不能阻塞验收')
        return errors
    source_policy='本轮未提供已核典源证据。涉及典源一律写 source_status=pending（待核）；普通手法用 not_applicable。不要写 verified，也不要在评语中宣称出处已核实。指出可观察的表达作用，典源等待核不影响其余文学评审。'
    panel_prompts=dict(config['classical_panel_prompts'])
    for key in ('PANEL_V2_SUBSTANCE_SYSTEM','PANEL_V2_CRAFT_SYSTEM'):
        panel_prompts[key]+='\n'+source_policy+'\n'+SCENE_POLICY+'\n'+SCENE_REVIEW_PROTOCOL+'\n'+ACCEPTANCE_POLICY
    evaluation={**config['evaluation'],'judge_max_tokens':min(16384,3200+200*len(required_feedback))}
    review,meta=judge_calibrated(transport,{**config,'evaluation':evaluation,'classical_panel_prompts':panel_prompts,'classical_context':context},selection,{'topic':prompt,'requirements':plan['requirements']},{'title':poem['title'],'text':'\n'.join(poem['lines'])},cache_variant=hashlib.sha256(json.dumps(poem,ensure_ascii=False).encode()).hexdigest(),extra_validator=validate_review)
    return {'review':review,'meta':meta}

def rhythm_transition(before_version,after_checks,after_poem):
    """Never let a literary win conceal newly broken or newly unverified rules."""
    from .meter_changes import compare_meter
    old=before_version['checks']['rhythm'];new=after_checks['rhythm']
    result={'allow_recommendation':False,'overall_meter_certified':False,'before_body_sha256':old['body_sha256'],'after_body_sha256':new['body_sha256']}
    a,b=old.get('meter'),new.get('meter')
    if not a or not b:
        return {**result,'status':'pending','reason':'缺少可逐项比较的谱式核验；候选待核，不自动替换。'}
    if a['target']!=b['target']:
        return {**result,'status':'blocked','reason':'改稿改变了谱体或核验目标。'}
    transition=compare_meter(before_version['poem']['lines'],after_poem['lines'],a['report'],b['report'])
    result['transition']=transition
    if not transition['applicable']:
        return {**result,'status':'pending','reason':'字位、规则或资料版本不可直接比较，须重新核验。'}
    if transition['new_failures']:
        return {**result,'status':'blocked','reason':'新增基本谱冲突或损失已通过检查，不能因文学胜出而推荐。'}
    if transition['passed_checks_lost']:
        return {**result,'status':'pending','reason':'已通过字位变成待核，不能认作韵律保持。'}
    if transition['failures_now_unknown']:
        return {**result,'status':'pending','reason':'原冲突变成待核，不算修好。'}
    def unresolved(report):
        return {(f.get('line'),f.get('character'),f.get('text')) for f in report['findings'] if f.get('status')=='unknown' and 'line' in f}
    if unresolved(b['report'])-unresolved(a['report']):
        return {**result,'status':'pending','reason':'改动引入新的待定读音或字形，须核清后再推荐。'}
    return {**result,'status':'no_regression_in_checked_scope','allow_recommendation':True,'reason':'相同规则覆盖范围内未新增冲突或丢失已通过项；不等于全诗合律。'}

def checks(poem,data,prompt,search=False):
    rhythm=audit(poem,data,prompt,search_sources=search)
    shape=[];genre=data['genre'];nonempty=[re.sub(r'[^\u4e00-\u9fff]','',x) for x in poem['lines'] if x.strip()]
    expected={'wujue':(4,5),'qijue':(4,7),'wulv':(8,5),'qilv':(8,7)}.get(genre)
    if expected and (len(nonempty)!=expected[0] or any(len(x)!=expected[1] for x in nonempty)):shape.append('近体句数或字数不符')
    limits=re.search(r'([一二三四五六七八九十0-9]+)(?:至|到|—|-)([一二三四五六七八九十0-9]+)句',prompt)
    if limits:
        lower,upper=number(limits[1]),number(limits[2])
        if lower is not None and upper is not None and not lower<=len(nonempty)<=upper:shape.append('原题要求'+str(lower)+'—'+str(upper)+'句，实际'+str(len(nonempty))+'句')
    if genre=='gushi' and '五言' in prompt and any(len(x)!=5 for x in nonempty):shape.append('五言古诗存在非五字句')
    body=''.join(poem['lines'])
    for word in data.get('required_words',[]):
        if word not in body:shape.append('未落实必用词：'+word)
    for word in data.get('forbidden_words',[]):
        if word in poem.get('title','')+'\n'+body:shape.append('标题或正文出现禁用词：'+word)
    topic=data.get('topic','');plain=re.sub(r'[^一-鿿]','',poem.get('title','')+body)
    segments=[x for x in re.split(r'[^一-鿿]+',topic) if len(x)>=2]
    bigrams={x[i:i+2] for x in segments for i in range(len(x)-1)}
    if bigrams and not any(term in plain for term in bigrams):
        shape.append('标题与正文均未落到原题“'+topic+'”的关键词，扣题存疑，须回到题意')
    return {'rhythm':rhythm,'shape_issues':shape,'reference_overlap':overlap(poem)}

def run_workshop(prompt,preference='',*,client=None,max_rounds=None,directory=None,progress=lambda *x:None,human_feedback=(),previous_round=None,expansion_enabled=False,max_calls=None,seconds=None,resume_record=None):
    if max_rounds is not None and (type(max_rounds) is not int or max_rounds<0):raise ValueError('max_rounds须为非负整数或None')
    refinement=bool(previous_round) or bool((resume_record or {}).get('refinement'));target_count=1 if refinement else 3
    directory=Path(directory or (resume_record or {}).get('audit_directory') or ROOT/'var/classical-workshop'/uuid4().hex);directory.mkdir(parents=True,exist_ok=True)
    client=client or DeepSeekClient();transport=Calls(client,directory,human_feedback,max_calls=max_calls,seconds=seconds)
    prompts=json.loads(PROMPT_PATH.read_text(encoding='utf-8'))
    config={'classical_panel_prompts':prompts,'evaluation':{'judge_mode':'calibrated_v2','judge_max_tokens':3200,'judge_temperature':.15,'judge_thinking':'disabled','evidence_format':'quotes','rubric_version':prompts['version'],'use_preference_examples':False,'pairwise_max_pairs':1}}
    refs=references(prompt+' '+preference,3);selection={'references':refs['works']}
    record={'mode':'workshop','status':'running','model':client.model,'prompt':prompt,'versions':[],'rounds':[],
       'human_review':None,'human_review_history':[],'quality_verified':False,'rubric_version':prompts['version'],
       'rubric_sha256':hashlib.sha256(PROMPT_PATH.read_bytes()+SCENE_POLICY.encode()+SCENE_REVIEW_PROTOCOL.encode()+ACCEPTANCE_POLICY.encode()).hexdigest(),'reference_learning':manifest(refs),
       'audit_directory':str(directory),'reused_components':['Gen8 BRIEF_SYSTEM场景扩写协议（古典扩展）','Gen8 judge_calibrated双席及连续原文引文校验'],'human_feedback_count':len(list(human_feedback)[-8:]),'iteration_number':(previous_round or {}).get('iteration_number',1),'parent_job_id':(previous_round or {}).get('parent_job_id'),'incoming_user_review':(previous_round or {}).get('feedback'),'await_user_before_next_round':False,
       'target_accepted_count':target_count,'accepted_count':0,'accepted_indices':[],'works':[],'acceptance_policy':ACCEPTANCE_POLICY,'refinement':refinement,
       'iteration_policy':'未通过平仄、清晰自然和原题要求时自动执行必改意见；通过后由用户决定是否采纳可选提升，再自动修订至复审通过。',
       'budget':{'max_calls':max_calls,'seconds':seconds},'scene_policy':SCENE_POLICY,
       'default_genres':sorted(REGULATED_FORMS)}
    if resume_record:
        fresh=record;record={**fresh,**deepcopy(resume_record)}
        record.update({k:fresh[k] for k in ('status','model','rubric_version','rubric_sha256','acceptance_policy','budget','iteration_policy','target_accepted_count')})
        for key in ('panel_error','stop_reason','message'):record.pop(key,None)
        transport.count=record.get('calls') or 0
        record.setdefault('recommended_index',None);record.setdefault('poem',None)
        if not record['accepted_indices']:record['recommended_index']=None;record['poem']=None
    def retry_checkpoint(reason):
        record['retry_count']=record.get('retry_count',0)+1
        record['last_retry_error']=reason[:600]
        checkpoint('panel_retrying')
    transport.on_retry=retry_checkpoint
    def checkpoint(phase):
        record['calls']=transport.count
        (directory/'record.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        progress(phase,record)
    def review_checkpoint(purpose,value):
        if not record['versions']:return
        seat=purpose.removeprefix('calibrated_panel_')
        review=record['versions'][record.get('active_version_index',len(record['versions'])-1)].setdefault('panel',{}).setdefault('review',{'split_raw':{}})
        review['split_raw'][seat]=value
        checkpoint('panel_reviewing')
    transport.on_review=review_checkpoint
    if resume_record and record.get('brief'):
        plan=record['brief'];data=record['task'];expansion=record.get('expansion',{})
    else:
        from .g08_expansion import expand_scene
        if expansion_enabled:checkpoint('expanding')
        expansion=expand_scene(transport,prompt,preference,expansion_enabled)
        record['expansion']=expansion
        record['expansion_enabled']=expansion_enabled
        scene='\n'.join(line for line in BRIEF_SYSTEM.splitlines() if not line.startswith(('当前支持现代诗','五律／七律','genre_hint')))
        scene='\n'.join('为整首诗提出三个简短而不同的构思方向，分别寻找具体情境、情味或关系支点，能落实原题。' if line.startswith('为整首诗提出三个') else line for line in scene.splitlines())
        scene=scene.replace('modern|wujue|qijue|wulv|qilv|ci|unsupported','gushi|wujue|qijue|wulv|qilv|ci|qu|unsupported')
        scene+='\n'+prompts['ITERATION_POLICY']+'\n按本题需要决定是否用典；使用时给出可核线索，不强制典故数量。\n'+prompts['TECHNIQUE_POLICY']+'\n古典适配：本轮支持gushi古体诗、wujue五绝、qijue七绝、wulv五律、qilv七律、ci词、qu散曲。原题若给定体裁须保持；曲词未收录自动谱库不等于不能创作。古体允许换韵，不套律体；词曲须自行明确牌名与题目。三方向以情境、情味和表达手法区分，情绪与表达按原题和具体构思决定，不预设固定情味，不强求宏大悖论、反转或升华。高阶手法依题选择，未指定则自主。\n'+POLICY
        scene+='\n'+SCENE_CONTEXT+'\n返回usage_scene:{scene:"具体使用场景",audience:"读者或听众",goal:"本场景的表达目标"}。默认必须创作近体诗，仅在五绝wujue、七绝qijue、五律wulv、七律qilv中选择；只有用户明确指定古体、词或曲等其他体裁才可切换。泛称古诗、古代诗歌不构成例外。明确指定其他体裁时另给explicit_form_request:{genre:"体裁",form_name:"具体体裁或词曲牌名",quote:"用户要求该形式的连续原文"}作为依据，否则为null。'
        checkpoint('planning')
        def plan_validator(value):
            errors=validate_plan(value)
            if isinstance(value,dict) and value.get('genre') not in REGULATED_FORMS:
                explicit=value.get('explicit_form_request') or {}
                quote=explicit.get('quote') if isinstance(explicit,dict) else None
                name=explicit.get('form_name') if isinstance(explicit,dict) else None
                supported_quote=(isinstance(quote,str) and quote.strip() and quote in prompt+' '+preference
                    and isinstance(name,str) and len(name)>=2 and name in quote
                    and name not in ('古诗','古代诗歌','古典诗歌','诗歌','诗词')
                    and explicit.get('genre')==value.get('genre'))
                if not allows_non_regulated(prompt+' '+preference) and not supported_quote:errors.append('用户未明确指定其他体裁，必须选择近体诗wujue/qijue/wulv/qilv')
            return errors
        plan,_=transport.call_json(purpose='classical_scene_expansion',system=scene,user=json.dumps({'prompt':prompt,'preference':preference,'previous_poem':(previous_round or {}).get('poem'),'user_review':(previous_round or {}).get('feedback'),'learning_references':refs,'gen08_expansion':expansion,'expansion_scope':'扩写仅供构思；原题体式、韵律和古典表达优先，不强加现代诗反转升华。'},ensure_ascii=False),max_tokens=4200,validator=plan_validator)
        plan=normalize_plan(plan,prompt+' '+preference)
        record['brief']=plan;data=task_data(plan);record['task']=data
    style=(Path(__file__).parent/'data/g08-classical-style-prompt.txt').read_text(encoding='utf-8')
    writer=prompts['ITERATION_POLICY']+'\n'+SYSTEM+CLASSICAL_AESTHETIC+'\n'+style+'\n'+POLICY+'\n'+prompts['TECHNIQUE_POLICY']+'\n'+prompts['RHYTHM_POLICY']+'\n古体不套近体定式。词曲标题须含牌名，每个分句独立一个lines元素。只给作品JSON。'
    writer+='\n'+SCENE_CONTEXT+'\n必须保持task.genre指定的体裁；无明确例外时只写近体诗。严格落实每项评审意见，不得自行拒绝；冲突需重构表达后交评审团复核。用典与炼字须服务具体场景，不为炫技写得晦涩，不把所有作品都写成面向观众的展演。交付前逐句对照metrical_target自检平仄与韵脚；多音、缺读或字形未定只记为待核，不必为清零而机械换字，优先用读音有定论的常用字即可。保持task.topic、必用词和原题场景，不得为合谱改题或删换扣题关键词。不得为合谱使用生僻字、异体字、冷僻词或生造搭配；宁可调整语序或换常用同义表达。'
    payload={'prompt':prompt,'preference':preference,'task':data,'scene_expansion':plan,'learning_references':refs['works'],'rhyme_teaching_reference':guide(),'previous_user_round':previous_round,'gen08_expansion':expansion}
    try:
        if data['genre'] not in ('gushi','qu'):
            from .core import _metrical_target_and_report
            probe=_metrical_target_and_report({'title':'谱体查询','lines':[]},Task(**data))
            if probe:payload['metrical_target']=probe[0]
    except (ValueError,KeyError,IndexError):pass
    if not resume_record:record['recommended_index']=None;record['poem']=None
    def body_key(poem):
        return ''.join(re.findall(r'[\u4e00-\u9fff]', ''.join(poem['lines'])))
    try:
        for work_number in range(1,target_count+1):
            work=next((w for w in record['works'] if w['id']==work_number),None)
            if work and work.get('accepted_index') in record['accepted_indices']:continue
            if work is None:
                work={'id':work_number,'version_indices':[],'status':'writing'};record['works'].append(work)
            pending_index=work['version_indices'][-1] if work['version_indices'] else None
            if pending_index is not None:
                saved=record['versions'][pending_index];poem=deepcopy(saved['poem']);required=deepcopy(saved.get('required_feedback',[]))
                revision=saved.get('revision',0);parent=saved.get('parent_index')
                saved_row=next((r for r in record['rounds'] if r['version_index']==pending_index),None)
                edit=saved_row['edit'] if saved_row else None
            else:
                checkpoint('writing')
                if previous_round and work_number==1:
                    poem=canonical_poem(previous_round['poem'])
                else:
                    draft_payload={**payload,'work_number':work_number,
                        'direction':plan['directions'][work_number-1],
                        'existing_works':[v['poem'] for v in record['versions']],
                        'instruction':'围绕同题写一首独立作品，采用本次direction；与已有作品的情境、意象组织和表达有实质区别，不以换标题或改标点凑数。'}
                    poem,_=transport.call_json(purpose='classical_original',system=writer,user=draft_payload,
                        max_tokens=2400,temperature=.7,validator=validate_poem)
                    poem=canonical_poem(poem)
                required=[]
                if previous_round and work_number==1:
                    selected=previous_round.get('selected_improvements')
                    required.extend(selected or [{'id':'user-feedback','reviewer':'user','suggestion':json.dumps(previous_round.get('feedback'),ensure_ascii=False)}])
                revision=0;parent=None;edit=None
            while True:
                if pending_index is not None:
                    index=pending_index;version=record['versions'][index];pending_index=None
                else:
                    index=len(record['versions'])
                    version={'id':'work-'+str(work_number)+'-v'+str(revision),'work_id':work_number,
                        'revision':revision,'parent_index':parent,'poem':poem,'source':'initial' if revision==0 else 'revision',
                        'panel_accepted':False,'required_feedback':list(required)}
                    record['versions'].append(version);work['version_indices'].append(index)
                record['active_version_index']=index
                if 'original' not in record:record['original']=poem
                # Persist the poem before review so even failed calls keep this version.
                checkpoint('checking')
                version['checks']=checks(poem,data,prompt)
                if edit is not None:
                    row={'work_id':work_number,'round':revision,'parent_index':parent,'version_index':index,
                         'edit':edit,'poem':poem,'recommended':False}
                    row['rhythm_guard']=rhythm_transition(record['versions'][parent],version['checks'],poem)
                    old_row=next((r for r in record['rounds'] if r['version_index']==index),None)
                    if old_row is not None:old_row.update(row);row=old_row
                    else:record['rounds'].append(row)
                work['status']='reviewing';checkpoint('panel_reviewing')
                review=assess(poem,plan,prompt,transport,config,selection,required,
                    {'previous_poem':record['versions'][parent]['poem'],'rhythm_transition':row['rhythm_guard'],'resolved_feedback':work.get('resolved_feedback',[])} if edit is not None else None,
                    [record['versions'][i]['poem'] for i in record['accepted_indices']])
                version['panel']=review
                split=review['review']['split_raw']
                resolved_ids=set.intersection(*[{f['id'] for f in split[k].get('feedback_resolution',[]) if f['resolved']} for k in ('substance','craft')])
                if refinement and revision==0:resolved_ids=set()
                version['resolved_feedback_ids']=sorted(resolved_ids)
                work.setdefault('resolved_feedback',[]).extend(r for r in required if r['id'] in resolved_ids and r['id'] not in {x['id'] for x in work.get('resolved_feedback',[])})
                problems=[]
                if any(body_key(poem)==body_key(record['versions'][i]['poem']) for i in record['accepted_indices']):problems.append('正文与已接受作品重复，须另写独立作品，不能只改题目或标点。')
                accepted=all(split[k]['decision']=='keep' for k in ('substance','craft')) and not problems and not (refinement and revision==0)
                version['panel_accepted']=accepted
                if accepted:
                    record['accepted_indices'].append(index);record['accepted_count']=len(record['accepted_indices'])
                    work.update(status='panel_accepted',accepted_index=index)
                    if record['recommended_index'] is None:record['recommended_index']=index;record['poem']=poem
                    if edit is not None:row['recommended']=True
                    checkpoint('panel_accepted')
                    break
                checkpoint('panel_reviewed')
                if max_rounds is not None and revision>=max_rounds:
                    work['status']='incomplete';record['stop_reason']='round_limit';break
                suggestions=[{**r,'reviewer':label,'id':f'w{work_number}-v{revision}-{label}-{n}'}
                    for label,r in split.items() for n,r in enumerate(r['suggestions'])]
                suggestions.extend({'id':f'w{work_number}-v{revision}-distinct-{n}','reviewer':'user_requirement','suggestion':problem} for n,problem in enumerate(problems))
                # Keep all earlier obligations visible to both independent reviewers;
                # an edit may not quietly undo a previously resolved instruction.
                required=[r for r in required if r['id'] not in resolved_ids]+suggestions
                edit_payload={**payload,'work_number':work_number,'original_poem':poem,
                    'editor_suggestions':required,'tool_checks':version['checks'],
                    'existing_accepted_works':[record['versions'][i]['poem'] for i in record['accepted_indices']],
                    'instruction':'严格落实editor_suggestions每项意见（含历史意见），兼顾原题、实际使用场景和格律；不得拒绝或遗漏。有冲突时重构诗句后交双席复评。返回{poem:{title,lines},accepted_suggestions:[{id:意见id,action:本次具体落实或保留已完成的处理}],declined_suggestions:[],change_notes:修改说明}。正文必须实质改变，不以换题或标点冒充修改。'}
                meter=version['checks']['rhythm'].get('meter') or {}
                target=meter.get('target') or {}
                edit_payload['metrical_revision_grid']=[{'line':n+1,'current_text':line,
                    'target_tones':tones,'positions':[f for f in meter.get('report',{}).get('findings',[]) if f.get('line')==n+1]}
                    for n,(line,tones) in enumerate(zip(poem['lines'],target.get('tones',[])))]
                edit_payload['revision_execution']='先逐句对照metrical_revision_grid的目标字位与实际读音：findings.status=failed的平仄与韵部冲突是硬门槛，即使评审建议未点名也必须逐位修复；unknown字位不必机械换字，可保留并按语境说明，若换字须用读音有定论的常用字，不得自行选音凑谱冒充核验。目标是消除failed并保住题意，不追求把未知读音清零。禁止为凑平仄/押韵改用生僻字、异体字、冷僻词或生造搭配；只能换常用同义表达或调整语序，保持原意、清晰和不雕琢，否则改稿不算通过。修复必须保住主题、必用词与核心场景，不得为合谱改题或删换扣题关键词；风格与谱式冲突时重构整句后交评委复评。保留评委认可且不涉及本轮问题的写法，避免无目的换字导致已解决的问题回退。此表只解释既有工具报告，是否接受仍由评审团决定。'
                def validate_edit(v):
                    if not isinstance(v,dict):return ['编辑结果须为对象']
                    errors=validate_poem(v.get('poem'))
                    actions=v.get('accepted_suggestions')
                    if not isinstance(actions,list):errors.append('accepted_suggestions须逐项说明')
                    else:
                        ids=[r.get('id') for r in actions if isinstance(r,dict) and isinstance(r.get('action'),str) and r['action'].strip()]
                        if len(ids)!=len(actions) or len(set(ids))!=len(ids) or set(ids)!={r['id'] for r in required}:errors.append('须逐项落实全部意见id，不得遗漏')
                    if v.get('declined_suggestions')!=[]:errors.append('必须严格执行评审意见，不得自行拒绝')
                    if not isinstance(v.get('change_notes'),str) or not v['change_notes'].strip():errors.append('缺少修改说明')
                    if not errors and body_key(canonical_poem(v['poem']))==body_key(poem):errors.append('正文未实质修改，不能换题或标点冒充落实意见')
                    return errors
                work['status']='revising';checkpoint('panel_revising')
                edit,_=transport.call_json(purpose='classical_revision',system=writer+'\n本次按输入要求返回编辑结果对象，作品放在poem字段。',
                    user=edit_payload,max_tokens=4200,temperature=.5,validator=validate_edit)
                poem=canonical_poem(edit['poem']);parent=index;revision+=1
        record['status']='completed' if record['accepted_count']>=target_count else 'incomplete'
        record['stop_reason']='priority_acceptance_completed' if record['status']=='completed' else record.get('stop_reason','insufficient_accepted_works')
    except Exception as exc:
        record['status']='incomplete';record['panel_error']=str(exc)[:350]
        record['stop_reason']='budget_exhausted' if (transport.limit is not None and transport.count>=transport.limit) or (seconds is not None and time.monotonic()-transport.started>=seconds) else 'generation_or_review_incomplete'
        if record['works']:record['works'][-1]['status']='incomplete'
    if record['recommended_index'] is None:
        reviewed=[(i,v) for i,v in enumerate(record['versions']) if v.get('panel') and v.get('checks')]
        def hardness(v):
            hard=v['checks'].get('rhythm',{}).get('hard_requirements') or []
            return (sum(1 for h in hard if h.get('status')=='failed'),
                    sum(len(h.get('failed') or []) for h in hard),
                    sum(h.get('unknown_count') or 0 for h in hard))
        if reviewed:
            record['recommended_index']=min(reviewed,key=lambda item:hardness(item[1]))[0]
            record['poem']=record['versions'][record['recommended_index']]['poem']
    selected=record['recommended_index']
    if selected is not None:
        record['rhythm_verification']=record['versions'][selected]['checks']['rhythm']
    record['delivery_status']='panel_accepted' if record['status']=='completed' else 'insufficient_panel_accepted_works'
    record['message']=f"优先指标已通过 {record['accepted_count']} / {target_count} 首；"+('可选择本代继续后续工作，或勾选提升建议进入下一代。' if record['status']=='completed' else '尚未通过优先验收，继续按必改意见自动迭代；所有版本均保留。' if record['status']=='running' else '本次未完成优先验收，所有版本均已保留。')
    if record['status']!='completed' and record['recommended_index'] is not None:
        record['message']+=' 已选出硬性未过最少的一版供先采用，可在全部版本中比较。'
    record['calls']=transport.count;record['elapsed_seconds']=round(time.monotonic()-transport.started,2)
    checkpoint('completed' if record['status']=='completed' else 'incomplete')
    return record
