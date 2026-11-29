"""Autonomous bounded review/revision scheduling with a verified fallback."""
import copy
import time
from .classical_delivery import submission_gate


def revision_target(issues,reviews=None):
    if (reviews or {}).get('content_review',{}).get('structural_errors'):
        return 'repair_structure'
    expression=(reviews or {}).get('content_review',{}).get('expression_review')
    if expression and expression.get('status')!='pass':
        return 'repair_expression_connection'
    if any(i.startswith(('content:','technique:')) for i in issues):
        return 'rebuild_expression'
    if any(i.startswith('reading:') for i in issues):
        return 'resolve_readings_or_rephrase'
    return 'repair_meter'


def run_revision_loop(initial_poem, *, review, revise, max_rounds=4,
                      budget_seconds=240, clock=time.monotonic, save=lambda _:None):
    """Adapters must review the exact body and record calls within one task budget.

    `review` returns the four named review records accepted by submission_gate.
    No failed output becomes an externally submitted poem. A verified fallback
    survives later failed edits. A missing fallback remains a system failure.
    """
    if type(max_rounds) is not int or max_rounds<1 or budget_seconds<=0:
        raise ValueError('invalid revision budget')
    started=clock();poem=copy.deepcopy(initial_poem);fallback=None;history=[]
    for number in range(max_rounds):
        if clock()-started>=budget_seconds:break
        try:
            reviews=review(copy.deepcopy(poem))
            gate=submission_gate(poem,**reviews)
            if gate['status']!='ready_to_submit':
                gate['review_feedback']=copy.deepcopy(reviews)
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            gate={'status':'internal_revision_required','issues':['review:incomplete'],
                  'poem':None,'failure_type':type(exc).__name__,'failure_message':str(exc)[:200]}
        history.append({'round':number,'poem':copy.deepcopy(poem),'gate':gate})
        if gate['status']=='ready_to_submit':
            fallback={'poem':copy.deepcopy(poem),'reviews':copy.deepcopy(reviews),'gate':copy.deepcopy(gate)}
            save({'history':history,'verified_fallback':fallback})
            break
        save({'history':history,'verified_fallback':fallback})
        if number+1==max_rounds or clock()-started>=budget_seconds:break
        try:
            poem=revise(copy.deepcopy(poem),target=revision_target(gate['issues'],gate.get('review_feedback')),
                        feedback=copy.deepcopy(gate),remaining_seconds=max(0,budget_seconds-(clock()-started)))
        except (ValueError,KeyError,TypeError,RuntimeError):break
    result={'status':'ready_to_submit' if fallback else 'system_failure_no_verified_submission',
            'poem':fallback['poem'] if fallback else None,'verified_submission':fallback,
            'history':history,'elapsed_seconds':clock()-started}
    save(result)
    return result
