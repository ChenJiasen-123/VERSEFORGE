"""Separate original form restrictions from an internally chosen writing hint."""
import re
from .qijue_profiles import PROFILES


def unrestricted_regular_policy(prompt,genre):
    """Opt in only when no explicit form/rhyme restriction needs interpreting.

    An explicit or potentially specialized restriction stays on the existing
    strict path; this helper never discards it based on model interpretation.
    """
    if genre not in ('qijue','qilv'):return None
    if re.search(r'平起|仄起|韵|韻|押|基本谱|基本譜|[PZ平仄]{5,}|(?:ping|ze)_(?:no_)?rhyme',prompt):return None
    return {'mode':'regular_'+genre,'allowed_profiles':list(PROFILES),
            'requirement_quotes':[],'internal_hint_is_not_requirement':True,
            'scope':'No explicit starting form, rhyme scheme or detailed tone pattern detected in original prompt'}


def policy_from_prompt(prompt):
    allowed=set(PROFILES);quotes=[]
    for clause in re.split(r'[，,。；;\n]',prompt):
        if not re.search(r'平起|仄起|首句.{0,3}入韵|(?:ping|ze)_(?:no_)?rhyme',clause):continue
        if re.search(r'不限|不必|无需|无须|不要求|不指定|不限定|任选|均可|都可|可选|仅供参考',clause):continue
        candidates=set(PROFILES);specified=False
        literal=[name for name in PROFILES if re.search(r'(?<!\w)'+name+r'(?!\w)',clause)]
        if literal:
            candidates=set(literal);specified=True
        else:
            ping='平起' in clause;ze='仄起' in clause
            if ping!=ze:
                candidates={n for n in candidates if n.startswith('ping_' if ping else 'ze_')};specified=True
            no_rhyme=bool(re.search(r'首句.{0,2}不入韵|(?:平起|仄起)仄收',clause))
            yes_rhyme=bool(re.search(r'首句.{0,2}(?<!不)入韵|(?:平起|仄起)平收',clause))
            if no_rhyme!=yes_rhyme:
                candidates={n for n in candidates if ('_no_' in n)==no_rhyme};specified=True
        if specified:allowed&=candidates;quotes.append(clause.strip())
    if not allowed:raise ValueError('conflicting requested qijue forms')
    return {'mode':'regular_qijue','allowed_profiles':[n for n in PROFILES if n in allowed],
        'requirement_quotes':quotes,'internal_hint_is_not_requirement':True}
