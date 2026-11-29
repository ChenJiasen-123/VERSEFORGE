"""Final autonomous review/revision adapter; only cleared text is returned."""
import json
import re
from dataclasses import asdict
from pathlib import Path
from poetry_agent.core import Poem
from poetry_agent.requirement_checks import safe_review
from poetry_agent.technique_review import review_technique
from poetry_agent.expression_review import review_expression
from poetry_agent.reading_sources import select_registered_readings
from poetry_agent.context_review import apply_review,body_hash
from poetry_agent.classical_revision_loop import run_revision_loop
from poetry_agent.expression_methods import WRITER
from poetry_agent.structural_repair import duplicated_terminal_proposal
from classical_diction import SYSTEM as DICTION_SYSTEM,validate_diction,passes_diction
from experiments.classical_evolution.engine import make_task,known_checks,task_target
from experiments.classical_evolution.store import RunStore,RecordedClient,digest


def finalize_classical(topic,initial_poem,sources,reading_cards,client,directory,*,max_rounds=4,seconds=360):
    """Explicit original topic and source registries; no human rewrite callback.

    Registry coverage remains a material dependency. Missing senses fail closed,
    never forcing arbitrary poems into a small fixed vocabulary to gain a pass.
    """
    store=RunStore(Path(directory),{'topic':topic,'initial_poem':initial_poem,'sources':sources,
        'reading_cards':reading_cards,'model':client.model,'max_rounds':max_rounds,'seconds':seconds,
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
        expected=[len(s) for s in task_target(task)['tones']]
        actual=[len(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
        if expected!=actual:
            pending={'body_sha256':sha,'status':'unknown'}
            return {'content_review':{**pending,'status':'failed','structural_errors':[
                        {'expected_line_lengths':expected,'actual_line_lengths':actual}]},
                    'technique_review':{**pending,'methods':[],'evidence':[],'allusion_used':False},
                    'reading_review':{**pending,'decisions':[],'source_cards':{}},
                    'meter_review':{**pending,'status':'failed'}}
        content=safe_review(topic['prompt'],poem,topic['requirements'],adapter,reference_sources=sources)
        passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
        raw=adapter.complete(DICTION_SYSTEM,json.dumps({'title':poem['title'],'passages':passages},ensure_ascii=False),thinking='enabled',max_tokens=8192)
        diction=validate_diction(json.loads(raw['content']),passages)
        content={**content,'body_sha256':sha,'diction_review':diction,
                 'status':'pass' if content['confirmed'] and passes_diction(diction) else 'failed'}
        expected=[len(s) for s in task_target(task)['tones']]
        actual=[len(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
        content['structural_errors']=[] if expected==actual else [{'expected_line_lengths':expected,'actual_line_lengths':actual}]
        if content['structural_errors']:content['status']='failed'
        technique=review_technique(topic['prompt'],poem,sources,adapter,allusion_required=topic.get('allusion_required',False))
        expression=review_expression(topic['prompt'],poem,sources,adapter)
        content.update(require_expression_review=True,expression_review=expression)
        if expression['status']!='pass':content['status']='failed'
        reading=select_registered_readings(poem,reading_cards,adapter);reading.update(genre=task.genre,reviewer_kind='assistant')
        profile={'qijue':task.qijue_pattern,'wujue':task.wujue_pattern,'wulv':task.lushi_pattern,
                 'qilv':task.lushi_pattern,'ci':task.ci_profile}[task.genre]
        meter=apply_review(poem,profile,reading,genre=task.genre)
        meter={**meter,'status':meter['basic_target_check']['status']}
        if known_checks(poem,task)['hard_issues']:content['status']='failed'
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
            'unresolved_readings':reports.get('reading_review',{}).get('unresolved',[]),
            'meter_findings':[f for f in reports.get('meter_review',{}).get('basic_target_check',{}).get('findings',[]) if f.get('status') in ('failed','unknown')]}
        return api.json(f'revise-{len(store.load("loop-state.json").get("history",[])):02d}',
            WRITER+'根据原题与复核缺陷修改完整作品。返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。repair_structure时只修复明确的句数、字数或重复粘贴问题；repair_expression_connection时处理实际承接缺口，保留已有的有效关系，不为结尾另编情事。完成后仍须全量重审。不把缺核音资料当错字，不为通过资料覆盖率改变表达主题；不能解决时保留真实未决状态。',
            {'original_prompt':topic['prompt'],'poem':poem,'sources':sources,'revision_target':target,
             'feedback':brief,'metrical_target':task_target(task)},
            lambda v:asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False))),
            thinking='disabled' if target=='repair_structure' else 'enabled',
            max_tokens=2048 if target=='repair_structure' else 12000)
    result=run_revision_loop(initial_poem,review=review,revise=revise,max_rounds=max_rounds,budget_seconds=seconds,
        save=lambda v:store.save('loop-state.json',v))
    result['budget']=api.summary();result['scope']='automatic final review adapter; material coverage and model judgments remain limited'
    store.save('result.json',result)
    return result
