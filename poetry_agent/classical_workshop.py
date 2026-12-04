"""Gen8-derived classical panel workshop; humans decide literary acceptance."""
import hashlib,json,re,time,threading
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
from experiments.vfse_v2_ga.evaluator import pairwise_compare_candidates
ROOT=Path(__file__).resolve().parents[1]
PROMPT_PATH=Path(__file__).parent/'data/classical-panel-prompts.json'
FORMS={'gushi','wujue','qijue','wulv','qilv','ci','qu'}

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

class Calls:
    def __init__(self,client,directory,feedback=(),max_calls=24,seconds=900):
        self.client=client;self.model=client.model;self.mock=getattr(client,'mock',False)
        self.directory=directory;self.feedback=list(feedback)[-8:];self.limit=max_calls
        self.meter_context={};self.seconds=seconds;self.started=time.monotonic();self.count=0;self.lock=threading.Lock()
    def call_json(self,*,purpose,system,user,max_tokens=3000,temperature=.2,thinking='disabled',validator=lambda x:[],**kwargs):
        payload=json.loads(user) if isinstance(user,str) else dict(user)
        if purpose=='vfse_v2_pairwise_poem' and self.meter_context:
            payload={**payload,'candidate_tool_observations':{str(n):self.meter_context.get(payload.get('poem_'+str(n),{}).get('text',''),{}) for n in (1,2)}}
        if self.feedback:payload={**payload,'human_review_examples':self.feedback}
        previous=None;previous_output=None
        for attempt in range(2):
            with self.lock:
                remaining=self.seconds-(time.monotonic()-self.started)
                if self.count>=self.limit or remaining<=0:raise RuntimeError('本轮评审预算已用尽')
                self.count+=1;identity=self.count
            request=payload if previous is None else {**payload,'protocol_repair':{'errors':previous,'previous_output':previous_output,'instruction':'修复上一份JSON中的失败字段。所有evidence和quote必须逐字复制poem.text中的一个连续片段；优先只引用单个完整诗句的文字，去掉句末标点即可，不拼接跨行诗句，不改任何字或标点。其余正确分析保留。只输出修复后的完整JSON。'}}
            row={'id':identity,'purpose':purpose,'attempt':attempt+1,'system':system,'input':request,'model':self.model}
            try:
                response=self.client.complete(system,json.dumps(request,ensure_ascii=False),timeout=min(90,remaining),max_tokens=max_tokens,temperature=temperature,thinking=thinking)
                row['response']=response;text=response['content'].strip()
                if text.startswith('```'):text='\n'.join(text.splitlines()[1:]).removesuffix('```').strip()
                value,normalization=decode_panel_json(text)
                if normalization:row['json_normalization']=normalization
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
                raise
            with self.lock:
                with (self.directory/'api-calls.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
            if not errors:return value,{'call_id':identity,'model':self.model}
            previous=errors;previous_output=value if value is not None else row.get('response',{}).get('content','')
        raise ValueError('评审协议未通过：'+'；'.join(previous))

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

def assess(poem,plan,prompt,transport,config,selection):
    context={**checks(poem,task_data(plan),prompt),'allusion_source_verification':'not_provided'}
    def validate_review(value,source):
        errors=editorial_evidence(value,source)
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
        return errors
    source_policy='本轮未提供已核典源证据。涉及典源一律写 source_status=pending（待核）；普通手法用 not_applicable。不要写 verified，也不要在评语中宣称出处已核实。指出可观察的表达作用，典源等待核不影响其余文学评审。'
    panel_prompts=dict(config['classical_panel_prompts'])
    for key in ('PANEL_V2_SUBSTANCE_SYSTEM','PANEL_V2_CRAFT_SYSTEM'):
        panel_prompts[key]+='\n'+source_policy
    review,meta=judge_calibrated(transport,{**config,'classical_panel_prompts':panel_prompts,'classical_context':context},selection,{'topic':prompt,'requirements':plan['requirements']},{'title':poem['title'],'text':'\n'.join(poem['lines'])},cache_variant=hashlib.sha256(json.dumps(poem,ensure_ascii=False).encode()).hexdigest(),extra_validator=validate_review)
    return {'review':review,'meta':meta}

def candidate(poem,identity,prompt):
    return {'id':identity,'evaluation':{'evaluations':[{'topic_id':'workshop','repetition':0,'ok':True,'components':{'eligible':True},'topic':prompt,'generation':{'title':poem['title'],'text':'\n'.join(poem['lines'])}}]}}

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
        if word in body:shape.append('出现禁用词：'+word)
    return {'rhythm':rhythm,'shape_issues':shape,'reference_overlap':overlap(poem)}

def run_workshop(prompt,preference='',*,client=None,max_rounds=1,directory=None,progress=lambda *x:None,human_feedback=(),previous_round=None,expansion_enabled=False):
    if max_rounds not in (0,1):raise ValueError('每次只交付一轮，收到用户意见后再继续')
    directory=Path(directory or ROOT/'var/classical-workshop'/uuid4().hex);directory.mkdir(parents=True,exist_ok=True)
    client=client or DeepSeekClient();transport=Calls(client,directory,human_feedback)
    prompts=json.loads(PROMPT_PATH.read_text(encoding='utf-8'))
    config={'classical_panel_prompts':prompts,'evaluation':{'judge_mode':'calibrated_v2','judge_max_tokens':3200,'judge_temperature':.15,'judge_thinking':'disabled','evidence_format':'quotes','rubric_version':prompts['version'],'use_preference_examples':False,'pairwise_max_pairs':1}}
    refs=references(prompt+' '+preference,3);selection={'references':refs['works']}
    record={'mode':'workshop','status':'running','model':client.model,'prompt':prompt,'versions':[],'rounds':[],
       'human_review':None,'human_review_history':[],'quality_verified':False,'rubric_version':prompts['version'],
       'rubric_sha256':hashlib.sha256(PROMPT_PATH.read_bytes()).hexdigest(),'reference_learning':manifest(refs),
       'audit_directory':str(directory),'reused_components':['Gen8 BRIEF_SYSTEM场景扩写协议（古典扩展）','Gen8 judge_calibrated双席及连续原文引文校验','Gen8 pairwise_compare_candidates交换顺序比较'],'human_feedback_count':len(list(human_feedback)[-8:]),'iteration_number':(previous_round or {}).get('iteration_number',1),'parent_job_id':(previous_round or {}).get('parent_job_id'),'incoming_user_review':(previous_round or {}).get('feedback'),'await_user_before_next_round':True}
    def checkpoint(phase):
        (directory/'record.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        progress(phase,record)
    from .g08_expansion import expand_scene
    if expansion_enabled:checkpoint('expanding')
    expansion=expand_scene(transport,prompt,preference,expansion_enabled)
    record['expansion']=expansion
    record['expansion_enabled']=expansion_enabled
    scene='\n'.join(line for line in BRIEF_SYSTEM.splitlines() if not line.startswith(('当前支持现代诗','五律／七律','genre_hint')))
    scene='\n'.join('为整首诗提出三个简短而不同的构思方向，分别寻找具体情境、情味或关系支点，能落实原题。' if line.startswith('为整首诗提出三个') else line for line in scene.splitlines())
    scene=scene.replace('modern|wujue|qijue|wulv|qilv|ci|unsupported','gushi|wujue|qijue|wulv|qilv|ci|qu|unsupported')
    scene+='\n'+prompts['ITERATION_POLICY']+'\n主动在三个方向中探索至少两个贴切的用典路径，给出典源线索及与本题关系；最终择其合适者，不为凑数堆典。\n'+prompts['TECHNIQUE_POLICY']+'\n古典适配：本轮支持gushi古体诗、wujue五绝、qijue七绝、wulv五律、qilv七律、ci词、qu散曲。原题若给定体裁须保持；曲词未收录自动谱库不等于不能创作。古体允许换韵，不套律体；词曲须自行明确牌名与题目。三方向以情境、情味和表达手法区分，温暖轻盈浪漫优先、兼容张力；不强求宏大悖论、反转或升华。高阶手法依题选择，未指定则自主。\n'+POLICY
    checkpoint('planning')
    plan,_=transport.call_json(purpose='classical_scene_expansion',system=scene,user=json.dumps({'prompt':prompt,'preference':preference,'previous_poem':(previous_round or {}).get('poem'),'user_review':(previous_round or {}).get('feedback'),'learning_references':refs,'gen08_expansion':expansion,'expansion_scope':'扩写仅供构思；原题体式、韵律和古典表达优先，不强加现代诗反转升华。'},ensure_ascii=False),max_tokens=4200,validator=validate_plan)
    record['brief']=plan;data=task_data(plan);record['task']=data
    style=(Path(__file__).parent/'data/g08-classical-style-prompt.txt').read_text(encoding='utf-8')
    writer=prompts['ITERATION_POLICY']+'\n'+SYSTEM+CLASSICAL_AESTHETIC+'\n'+style+'\n'+POLICY+'\n'+prompts['TECHNIQUE_POLICY']+'\n'+prompts['RHYTHM_POLICY']+'\n古体不套近体定式。词曲标题须含牌名，每个分句独立一个lines元素。只给作品JSON。'
    payload={'prompt':prompt,'preference':preference,'task':data,'scene_expansion':plan,'learning_references':refs['works'],'rhyme_teaching_reference':guide(),'previous_user_round':previous_round,'gen08_expansion':expansion}
    try:
        if data['genre'] not in ('gushi','qu'):
            from .core import _metrical_target_and_report
            probe=_metrical_target_and_report({'title':'谱体查询','lines':[]},Task(**data))
            if probe:payload['metrical_target']=probe[0]
    except (ValueError,KeyError,IndexError):pass
    checkpoint('writing')
    if previous_round:
        poem=canonical_poem(previous_round['poem'])
    else:
        poem,_=transport.call_json(purpose='classical_original',system=writer,user=json.dumps(payload,ensure_ascii=False),max_tokens=2400,temperature=.7,validator=validate_poem)
        poem=canonical_poem(poem)
    original_check=checks(poem,data,prompt)
    record['versions'].append({'id':'original','poem':poem,'checks':original_check,'source':'initial'})
    record['original']=poem;record['poem']=poem;record['recommended_index']=0
    checkpoint('panel_reviewing')
    try:
        current_review=assess(poem,plan,prompt,transport,config,selection)
        record['versions'][0]['panel']=current_review
        for number in range(1,max_rounds+1):
            best=record['versions'][record['recommended_index']];poem=best['poem']
            split=current_review['review']['split_raw']
            suggestions=[{**r,'reviewer':label} for label,review in split.items() for r in review['suggestions']]
            if not previous_round and not suggestions and best['checks']['rhythm']['status']!='failed' and not best['checks']['shape_issues']:
                record['stop_reason']='panel_keep';break
            checkpoint('panel_revising')
            edit_payload={**payload,'original_poem':poem,'editor_suggestions':suggestions,'tool_checks':best['checks'],
                'instruction':'先逐项回应previous_user_round.feedback中的用户建议，在accepted_suggestions或declined_suggestions中具体说明落实到哪句或为何不采纳；若用户全部打回则重构本题，不做无效小修。优先消除同一意象无效重复，主动尝试贴切用典。每次改动先保护韵脚、平仄字位、句式和原有高阶手法的作用，不因添典或炼字新增技术问题。选择采纳有助表达的意见，保护好句和原有情味；可拒绝不当建议，说明理由。格律只修有证据的冲突，不为过谱强选多音。返回{poem:{title,lines},accepted_suggestions:[说明],declined_suggestions:[说明],change_notes:说明}，正文不夹分析。'}
            def validate_edit(v):
                if not isinstance(v,dict):return ['编辑结果须为对象']
                errors=validate_poem(v.get('poem'))
                for key in ('accepted_suggestions','declined_suggestions'):
                    if not isinstance(v.get(key),list):errors.append(key+'须为数组')
                if not isinstance(v.get('change_notes'),str):errors.append('缺少修改说明')
                return errors
            edit,_=transport.call_json(purpose='classical_revision',system=writer+'\n本次按输入要求返回编辑结果对象，作品放在poem字段。',user=json.dumps(edit_payload,ensure_ascii=False),max_tokens=3200,temperature=.5,validator=validate_edit)
            revised=canonical_poem(edit['poem'])
            if revised==poem:record['stop_reason']='writer_retained_with_unresolved_checks' if best['checks']['shape_issues'] or best['checks']['rhythm']['status']=='failed' else 'writer_retained';break
            row={'round':number,'parent_index':record['recommended_index'],'edit':edit,'poem':revised}
            revised_check=checks(revised,data,prompt)
            record['versions'].append({'id':'revision-'+str(number),'poem':revised,'checks':revised_check,'source':'revision'})
            row['version_index']=len(record['versions'])-1;record['rounds'].append(row);checkpoint('panel_comparing')
            review=assess(revised,plan,prompt,transport,config,selection)
            record['versions'][-1]['panel']=review
            row['rhythm_guard']=rhythm_transition(best,revised_check,revised)
            transport.meter_context={'\n'.join(poem['lines']):best['checks'],'\n'.join(revised['lines']):revised_check}
            comparison=pairwise_compare_candidates(transport,config,candidate(poem,'before',prompt),candidate(revised,'after',prompt),selection)
            row['comparison']=comparison
            # Only a consistent AB/BA win may change the machine recommendation.
            no_new_shape=not (set(revised_check['shape_issues'])-set(best['checks']['shape_issues']))
            no_copy=not revised_check['reference_overlap']['matches']
            no_new_meter=row['rhythm_guard']['allow_recommendation']
            row['recommended']=comparison['consistent_wins_b']==1 and no_new_shape and no_copy and no_new_meter
            if row['recommended']:
                record['recommended_index']=row['version_index'];record['poem']=revised;current_review=review
            else:record['stop_reason']='no_clear_improvement';break
        else:record['stop_reason']='round_limit'
        record['status']='awaiting_human_review'
    except Exception as exc:
        record['status']='partial';record['panel_error']=str(exc)[:350];record['stop_reason']='panel_incomplete_original_preserved'
    best=record['versions'][record['recommended_index']]
    # Final report is recomputed on the actually recommended text.
    best['checks']=checks(best['poem'],data,prompt,search=isinstance(client,DeepSeekClient))
    record['rhythm_verification']=best['checks']['rhythm'];record['delivery_status']='literary_review_pending'
    record['calls']=transport.count;record['elapsed_seconds']=round(time.monotonic()-transport.started,2)
    checkpoint('completed')
    return record
