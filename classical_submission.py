"""Final autonomous review/revision adapter; only cleared text is returned."""
import json
import re
from dataclasses import asdict
from pathlib import Path
from poetry_agent.core import Poem
from poetry_agent.requirement_checks import safe_review
from poetry_agent.technique_review import review_technique
from poetry_agent.expression_review import review_expression
from poetry_agent.parallelism_review import review_parallelism
from poetry_agent.reading_sources import select_registered_readings
from poetry_agent.context_review import apply_review,body_hash
from poetry_agent.classical_revision_loop import run_revision_loop,IncompleteReview
from poetry_agent.classical_creation import poem_system
from poetry_agent.structural_repair import duplicated_terminal_proposal
from classical_diction import SYSTEM as DICTION_SYSTEM,validate_diction,passes_diction
from experiments.classical_evolution.engine import make_task,known_checks,task_target
from experiments.classical_evolution.store import RunStore,RecordedClient,digest


def finalize_classical(topic,initial_poem,sources,reading_cards,client,directory,*,max_rounds=4,seconds=360,
                       reading_material_directory=None):
    """Explicit original topic and source registries; no human rewrite callback.

    Registry coverage remains a material dependency. Missing senses fail closed,
    never forcing arbitrary poems into a small fixed vocabulary to gain a pass.
    """
    material_binding=None
    if reading_material_directory is not None:
        material_path=Path(reading_material_directory).resolve()
        material_binding={'directory':str(material_path),'files':{
            p.name:digest(p.read_bytes().hex()) for p in sorted(material_path.glob('U*.*'))
            if p.suffix in ('.json','.html')}}
    store=RunStore(Path(directory),{'topic':topic,'initial_poem':initial_poem,'sources':sources,
        'reading_cards':reading_cards,'model':client.model,'max_rounds':max_rounds,'seconds':seconds,
        'reading_materials':material_binding,
        'source_hash':digest(Path(__file__).read_text(encoding='utf-8'))})
    done=store.load('result.json')
    if done:return done
    api=RecordedClient(client,store,max_calls=max_rounds*12,seconds=seconds)
    task=make_task(topic);counter={'calls':0}
    class Adapter:
        def complete(self,system,user,**kw):
            counter['calls']+=1
            return api.call(f'review-{counter["calls"]:03d}',system,json.loads(user),
                thinking=kw.get('thinking') or 'disabled',max_tokens=kw.get('max_tokens',8192))
    adapter=Adapter()
    def review(poem):
        sha=body_hash(poem['lines'])
        completed={}
        def stage(name,action):
            try:value=action()
            except (ValueError,KeyError,TypeError,RuntimeError):
                store.save('reviews/'+sha+'/partial.json',completed)
                raise IncompleteReview(name,completed) from None
            store.save('reviews/'+sha+'/'+name+'-'+str(counter['calls'])+'.json',value)
            return value
        expected=[len(s) for s in task_target(task)['tones']]
        actual=[len(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
        if expected!=actual:
            pending={'body_sha256':sha,'status':'unknown'}
            return {'content_review':{**pending,'status':'failed','structural_errors':[
                        {'expected_line_lengths':expected,'actual_line_lengths':actual}]},
                    'technique_review':{**pending,'methods':[],'evidence':[],'allusion_used':False},
                    'reading_review':{**pending,'decisions':[],'source_cards':{}},
                    'meter_review':{**pending,'status':'failed'}}
        content=stage('content',lambda:safe_review(topic['prompt'],poem,topic['requirements'],adapter,reference_sources=sources))
        passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
        def read_diction():
            raw=adapter.complete(DICTION_SYSTEM,json.dumps({'title':poem['title'],'passages':passages},ensure_ascii=False),thinking='disabled',max_tokens=8192)
            return validate_diction(json.loads(raw['content']),passages)
        diction=stage('content',read_diction)
        content={**content,'body_sha256':sha,'diction_review':diction,
                 'status':'pass' if content['confirmed'] and passes_diction(diction) else 'failed'}
        expected=[len(s) for s in task_target(task)['tones']]
        actual=[len(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
        content['structural_errors']=[] if expected==actual else [{'expected_line_lengths':expected,'actual_line_lengths':actual}]
        if content['structural_errors']:content['status']='failed'
        completed['content_review']=content
        technique=stage('technique',lambda:review_technique(topic['prompt'],poem,sources,adapter,allusion_required=topic.get('allusion_required',False)))
        completed['technique_review']=technique
        expression=stage('content',lambda:review_expression(topic['prompt'],poem,sources,adapter))
        content.update(require_expression_review=True,expression_review=expression)
        if expression['status']!='pass':content['status']='failed'
        if reading_material_directory is None:
            reading=stage('reading',lambda:select_registered_readings(poem,reading_cards,adapter,verify_context=True))
        else:
            from poetry_agent.snapshot_readings import select_snapshot_readings
            reading=stage('reading',lambda:select_snapshot_readings(poem,reading_material_directory,adapter,registered_cards=reading_cards))
        reading.update(genre=task.genre,reviewer_kind='assistant',
                       review_origin=reading.get('review_origin',
                           'automatic API selection and independent context check of registered source cards'))
        completed['reading_review']=reading
        profile={'qijue':task.qijue_pattern,'wujue':task.wujue_pattern,'wulv':task.lushi_pattern,
                 'qilv':task.lushi_pattern,'ci':task.ci_profile}[task.genre]
        policy=topic.get('meter_policy') or {}
        if task.genre in ('qijue','qilv') and policy.get('mode')=='regular_'+task.genre:
            from poetry_agent.qijue_forms import review_forms
            forms=review_forms(poem,reading,genre=task.genre,allowed_profiles=policy['allowed_profiles'])
            chosen=forms['matches'][0] if forms.get('matches') else None
            meter={**forms,'profile':chosen,'covered_form_check':forms,
                'basic_target_check':forms.get('reports',{}).get(chosen,{'status':forms['status'],'findings':[]}),
                'basic_target_check_scope':'covered regular variants, not exact basic template',
                'original_internal_hint_check':apply_review(poem,profile,reading,genre=task.genre)}
        else:
            meter=apply_review(poem,profile,reading,genre=task.genre)
            meter={**meter,'status':meter['basic_target_check']['status']}
        if task.genre in ('wulv','qilv'):
            parallelism=stage('meter',lambda:review_parallelism(poem,adapter))
            meter.update(parallelism_review=parallelism,parallelism_status=parallelism['status'])
            if parallelism['status']!='pass':meter['status']='failed'
        known=known_checks(poem,task,meter_policy=topic.get('meter_policy'))
        if known.get('content_issues',known['hard_issues']):content['status']='failed'
        return {'content_review':content,'technique_review':technique,'reading_review':reading,'meter_review':meter}
    def revise(poem,*,target,feedback,remaining_seconds):
        if target=='repair_structure':
            proposal=duplicated_terminal_proposal(poem,[len(s) for s in task_target(task)['tones']])
            if proposal:
                store.event('deterministic_structural_proposal',edits=proposal['edits'],requires_fresh_review=True)
                return proposal['poem']
        # Feedback identifies failure; uncovered characters are never a mandate
        # to replace a poem's expression with the registry's limited word list.
        reports=feedback.get('review_feedback',{})
        brief={'issues':feedback['issues'],
            'structural_errors':reports.get('content_review',{}).get('structural_errors',[]),
            'content_checks':reports.get('content_review',{}).get('checks',[]),
            'diction':reports.get('content_review',{}).get('diction_review',{}),
            'expression':reports.get('content_review',{}).get('expression_review',{}),
            'technique':reports.get('technique_review',{}),
            'parallelism':reports.get('meter_review',{}).get('parallelism_review'),
            'unresolved_readings':reports.get('reading_review',{}).get('unresolved',[]),
            'meter_findings':[f for f in reports.get('meter_review',{}).get('basic_target_check',{}).get('findings',[]) if f.get('status') in ('failed','unknown')]}
        target_spec=task_target(task)
        if topic.get('meter_policy'):
            from poetry_agent.qijue_forms import writing_target
            target_spec=writing_target(target_spec,genre=task.genre,
                allowed_profiles=topic['meter_policy']['allowed_profiles'])
        return api.json(f'revise-{len(store.load("loop-state.json").get("history",[])):02d}',
            poem_system(genre=task.genre)+'根据原题与复核缺陷修改完整作品。repair_structure时只修复明确的句数、字数或重复粘贴问题；repair_expression_connection时处理实际承接缺口，保留已有的有效关系，不为结尾另编情事。局部核音或句法问题应保留已经成立的典源锚点与表达，不整篇退回一般描写；确需改变锚点时重新让典故参与当下关系。完成后仍须全量重审。不把缺核音资料当错字，不为通过资料覆盖率改变表达主题；不能解决时保留真实未决状态。',
            {'original_prompt':topic['prompt'],'poem':poem,'sources':sources,'revision_target':target,
             'feedback':brief,'metrical_target':target_spec},
            lambda v:asdict(Poem.parse(json.dumps(v.get('poem',v),ensure_ascii=False))),
            thinking='disabled' if target=='repair_structure' else 'enabled',
            **({} if target=='repair_structure' else {'reasoning_effort':'low'}),
            max_tokens=2048 if target=='repair_structure' else 12000)
    result=run_revision_loop(initial_poem,review=review,revise=revise,max_rounds=max_rounds,budget_seconds=seconds,
        save=lambda v:store.save('loop-state.json',v))
    result['budget']=api.summary();result['scope']='automatic final review adapter; material coverage and model judgments remain limited'
    store.save('result.json',result)
    return result
