"""Fail-closed submission gate; internal candidates are never final submissions."""
from .context_review import body_hash


def submission_gate(poem, *, content_review, technique_review, reading_review, meter_review):
    """Require independent reviews bound to the identical final body.

    This validates provenance/completeness, not the truth of linguistic judgments.
    Reading producers must supply sourced contextual decisions before this gate.
    """
    import re
    expected = body_hash(poem['lines'])
    issues = []
    reviews = {'content': content_review, 'technique': technique_review,
               'reading': reading_review, 'meter': meter_review}
    for name, review in reviews.items():
        if not isinstance(review, dict) or review.get('body_sha256') != expected:
            issues.append(name+':missing_or_stale_review')
        elif review.get('status') != 'pass':
            issues.append(name+':not_passed')
    if isinstance(content_review,dict) and content_review.get('require_expression_review'):
        expression=content_review.get('expression_review')
        if not isinstance(expression,dict) or expression.get('body_sha256')!=expected:
            issues.append('content:missing_or_stale_expression_review')
        else:
            from .expression_review import validate_expression
            try:validate_expression(expression,poem)
            except (ValueError,KeyError,TypeError):issues.append('content:invalid_expression_review')
            if expression.get('status')!='pass':issues.append('content:expression_not_passed')
    if isinstance(reading_review, dict) and reading_review.get('body_sha256') == expected:
        positions = {(i,j,c) for i,line in enumerate(poem['lines'],1)
                     for j,c in enumerate(re.findall(r'[\u4e00-\u9fff]',line),1)}
        decisions = reading_review.get('decisions', [])
        actual = [(r.get('line'),r.get('position'),r.get('character')) for r in decisions]
        if set(actual) != positions or len(actual) != len(positions):
            issues.append('reading:incomplete_or_duplicate_positions')
        for r in decisions:
            if any(not isinstance(r.get(k),str) or not r[k].strip()
                   for k in ('pinyin','sense','source','rationale')):
                issues.append('reading:missing_contextual_evidence');break
            if r.get('tone') not in ('P','Z') or not r.get('rhyme'):
                issues.append('reading:missing_historical_tone_or_rhyme');break
            if r.get('source_verified') is not True:
                issues.append('reading:source_not_verified');break
            card=reading_review.get('source_cards',{}).get(r.get('card_id'))
            if not isinstance(card,dict) or card.get('verified') is not True or not card.get('source_quote'):
                issues.append('reading:missing_registered_source');break
            if any(card.get(k)!=r.get(k) for k in ('character','pinyin','sense','tone','rhyme','source')):
                issues.append('reading:source_decision_mismatch');break
    if isinstance(technique_review,dict) and technique_review.get('body_sha256') == expected:
        if not technique_review.get('methods') or not technique_review.get('evidence'):
            issues.append('technique:missing_actual_method_evidence')
        if technique_review.get('allusion_used') is True:
            for key in ('source_quote','poem_anchor','relation','compression'):
                if not technique_review.get(key):issues.append('technique:missing_'+key)
    return {'status':'ready_to_submit' if not issues else 'internal_revision_required',
            'body_sha256':expected,'issues':issues,
            'poem':poem if not issues else None,
            'scope':'exact body and supplied verified reviews; not universal literary certification'}
