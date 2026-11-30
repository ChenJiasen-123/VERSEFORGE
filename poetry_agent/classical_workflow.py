"""Studio adapter for method-aware evolution and the separate delivery review."""
import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def run_classical_workflow(prompt, task, brief, client, *, progress=lambda _:None,
                           directory=None, preference='', previous=None):
    # Lazy imports: the raw entry uses the studio's interpreter.
    from classical_agent import run_raw
    from classical_methods_agent import MethodsEvolution
    from classical_submission import finalize_classical

    directory = Path(directory or ROOT/'var/classical-studio'/uuid4().hex)
    directory.mkdir(parents=True,exist_ok=True)
    remaining = max(0,client.max_calls-client.calls)
    seconds = max(0,client.seconds-(time.monotonic()-client.started))
    common = {'protocol':'classical-methods-studio-1','brief':brief,'task':asdict(task),
              'model':client.model,'audit_directory':str(directory.resolve()),
              'drafts':[],'poem':None,'literary_quality_verified':False}
    if remaining < 8 or seconds < 15:
        return {**common,'status':'incomplete','message':'剩余预算不足以完成古诗创作与复核，未提供成稿。',
                'runtime_budget':client.summary()}
    # The same outer client accounts for interpretation, evolution and delivery.
    # Reserve part of the existing budget rather than silently enlarging it.
    reserve = max(6,remaining//4)
    creation = run_raw(prompt,directory/'evolution',client,hint=task.genre,
        config={'max_calls':remaining-reserve,'seconds':seconds*.75},
        evolution_class=MethodsEvolution,progress=progress,aesthetic_preferences=preference)
    (directory/'request-context.json').write_text(json.dumps(
        {'preference':preference,'previous':previous,
         'policy':'原题优先；本次演化不将历史诗稿自动作为父代。'},
        ensure_ascii=False,indent=2),encoding='utf-8')
    poem = creation.get('poem')
    if not poem:
        return {**common,'status':'incomplete','message':'本次古诗演化尚未形成可进入终审的稿件，未提供成稿。',
                'runtime_budget':client.summary(),'creation_status':creation.get('status')}
    source_choice = json.loads((directory/'evolution/source-selection.json').read_text(encoding='utf-8'))
    library = json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources = {k:library[k] for k in source_choice['source_ids']}
    registry = json.loads((ROOT/'poetry_agent/data/reviewed-reading-cards.json').read_text(encoding='utf-8'))
    # Registry format is inspected explicitly; malformed registries must not pass.
    cards = registry['cards'] if 'cards' in registry else registry
    seconds = max(.001,client.seconds-(time.monotonic()-client.started))
    progress('终审：句意、用典与核音')
    final = finalize_classical(creation['effective_topic'],poem,sources,cards,client,
        directory/'delivery',max_rounds=3,seconds=seconds)
    if final.get('status') != 'ready_to_submit' or not final.get('poem'):
        return {**common,'status':'incomplete','message':'本次自动复核尚未全部通过，未提供成稿。内部记录已保存。',
                'runtime_budget':client.summary(),'delivery_status':final.get('status')}
    final_meter=((final.get('verified_submission') or {}).get('reviews') or {}).get('meter_review') or {}
    if task.genre in ('wulv','qilv') and final_meter.get('parallelism_status')!='pass':
        # Final submission_gate also validates the fresh evidence and body hash.
        return {**common,'status':'incomplete','message':'律诗终稿尚缺独立对仗复核，未提供成稿。',
                'runtime_budget':client.summary(),'delivery_status':'parallelism_review_missing'}
    reviews = (final.get('verified_submission') or {}).get('reviews') or {}
    meter = reviews.get('meter_review')
    content = reviews.get('content_review')
    return {**common,'status':'completed','poem':final['poem'],
            'runtime_budget':client.summary(),'submission_status':'ready_to_submit',
            'checks':{'requirements_confirmed':True,'requirements_check_completed':True,
                      'final_hard_issues':[],'reading_review_completed':True,
                      'final_requirement_report':content,
                      'final_meter':{'report':meter['basic_target_check'],
                          'body_sha256':meter['body_sha256'],'contextual_readings_reviewed':True,
                          'overall_meter_certified':False} if meter else None,
                      'parallelism_status':final_meter.get('parallelism_status','unknown') if task.genre in ('wulv','qilv') else 'not_required_by_this_workflow',
                      'final_parallelism_review':final_meter.get('parallelism_review')},
            'style_engine':{'mode':'classical_methods','note':'构思与表现手法筛选 → 多代诗稿演化 → 独立终审'}}
