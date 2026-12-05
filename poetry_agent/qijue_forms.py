"""Identify covered regular forms only after contextual readings are fixed.

The four basic targets remain unchanged. This separate reviewer covers common
first-character freedom and third-character freedom outside the isolated-level
line type, not every traditional variation or rescue pattern.
"""
import re
from .context_review import body_hash
from .prosody import Reading,validate
from .qijue_profiles import PROFILES,SOURCE,specification

REGULAR_LINES={
    'PPZZPPZ':'XPXZPPZ',
    'ZZPPZZP':'XZPPZZP',  # Third must remain level; no automatic 孤平 rescue.
    'ZZPPPZZ':'XZXPPZZ',
    'PPZZZPP':'XPXZZPP',  # Fifth stays oblique to avoid a three-level ending.
}


def writing_target(reference,*,genre,allowed_profiles):
    """Expose whole-poem alternatives; names alone do not show line continuity."""
    names=_profiles(allowed_profiles,None)
    if genre not in ('qijue','qilv'):raise ValueError('unsupported regular form genre')
    if genre=='qilv':
        from .lushi import specification as lushi_specification
        target=lambda name:lushi_specification(genre,name)
    else:target=specification
    alternatives=[]
    for name in names:
        spec=target(name)
        alternatives.append({'id':name,'basic_tones':spec['tones'],
            'covered_tones':[REGULAR_LINES[row] for row in spec['tones']],
            'rhyme_lines_1based':spec['rhyme_lines_1based']})
    return {**reference,'scope':'internal_reference_hint','allowed_profiles':list(names),
        'whole_poem_alternatives':alternatives,
        'instruction':'按原题选择允许的一整套格式，整首保持该套句序、粘对及韵位；不可逐句拼接不同格式。原题未指定时参考谱不锁定起式。P平Z仄，X仅表示当前覆盖的可平可仄位，不能据此省略核音。改稿也先确认全篇所采用格式，再修改局部；读音按句义，不选音凑谱。'}


def compact_provisional_feedback(report):
    """Keep alternatives and observed conflicts, not four copies of a lexicon."""
    return {'scope':'Provisional table observations, not contextual reading decisions',
        'instruction':'以下格式是可择其一的备选，不是同时满足的四套要求。字音按句义；unknown不当错字，当前表未覆盖的历史读法须另核，不为配谱硬选音。',
        'profiles':{name:{'status':r['status'],'conflicts':[
            {k:f[k] for k in ('line','character','text','kind','expected_tone','actual_tone','groups') if k in f}
            for f in r.get('findings',[]) if f.get('status')=='failed']}
            for name,r in report.get('reports',{}).items()}}


def provisional_forms(poem,lexicon,*,allowed_profiles=None,genre='qijue'):
    """Table-based candidate filtering, never a contextual pronunciation pass."""
    names=_profiles(allowed_profiles,None)
    lines=[''.join(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
    reports={}
    if genre not in ('qijue','qilv'):raise ValueError('unsupported regular form genre')
    for name in names:
        if genre=='qilv':
            from .lushi import specification as lushi_specification
            target=lushi_specification('qilv',name)
        else:target=specification(name)
        reports[name]=validate(lines,[REGULAR_LINES[s] for s in target['tones']],
            [(i-1,6) for i in target['rhyme_lines_1based']],lexicon,SOURCE)
    viable=[name for name,r in reports.items() if r['status']!='failed']
    return {'status':'unknown' if viable else 'failed','viable_profiles':viable,'reports':reports,
        'findings':[],'scope':'provisional dictionary inventory; no reading selected to fit a form',
        'rule_source':SOURCE,'contextual_readings_verified':False}


def couplet_check(report):
    """Explicit 粘对与韵位核验，仅按已定读音；未知读音保持待核。"""
    rows={(f.get('line'),f.get('character')):f for f in report.get('findings',[]) if f.get('kind')=='tone'}
    def tone(line,position):
        row=rows.get((line,position))
        return row.get('actual_tone') if row and row.get('status')=='pass' else None
    findings=[];status='pass'
    for label,left,right in (('对',1,2),('粘',2,3),('对',3,4)):
        for position in (2,4,6):
            a,b=tone(left,position),tone(right,position)
            if a is None or b is None:
                findings.append({'check':label,'lines':[left,right],'position':position,'status':'unknown'})
                status='unknown' if status=='pass' else status
            elif (label=='对' and a==b) or (label=='粘' and a!=b):
                findings.append({'check':label,'lines':[left,right],'position':position,'status':'failed','tones':[a,b]})
                status='failed'
    rhyme=next((f for f in report.get('findings',[]) if f.get('kind')=='rhyme'),None)
    if rhyme:
        if rhyme.get('status')=='failed':status='failed'
        elif rhyme.get('status')=='unknown' and status=='pass':status='unknown'
        findings.append({'check':'押韵','status':rhyme.get('status'),'groups':rhyme.get('groups')})
    return {'status':status,'findings':findings,'scope':'粘对与韵位仅按已定读音检查；未知读音保持待核'}


def _profiles(allowed,locked):
    names=list(PROFILES) if allowed is None else allowed
    if (not isinstance(names,list) or not names or any(n not in PROFILES for n in names) or
        len(names)!=len(set(names))):raise ValueError('invalid allowed qijue forms')
    if locked is not None:
        if locked not in names:raise ValueError('locked form outside allowed forms')
        names=[locked]
    return names


def review_forms(poem,ledger,*,locked_profile=None,allowed_profiles=None,genre='qijue'):
    if genre not in ('qijue','qilv'):raise ValueError('covered regular forms support qijue or qilv')
    count=4 if genre=='qijue' else 8
    if genre=='qilv':
        from .lushi import specification as lushi_specification
        get_target=lambda name:lushi_specification('qilv',name)
    else:get_target=specification
    sha=body_hash(poem['lines'])
    if ledger.get('body_sha256')!=sha:raise ValueError('stale contextual readings')
    if locked_profile is not None and locked_profile not in PROFILES:raise ValueError('unknown locked profile')
    names=_profiles(allowed_profiles,locked_profile)
    lines=[''.join(re.findall(r'[\u4e00-\u9fff]',s)) for s in poem['lines']]
    common={'body_sha256':sha,'rule_source':SOURCE,'locked_profile':locked_profile,'genre':genre,
        'allowed_profiles':names,'scope':f'four basic {genre} forms with a limited set of conventional variants',
        'limitations':['No adjacent-rhyme allowance or rescue patterns encoded',
                       'Source and contextual judgments remain reviewable; no literary-quality certificate']}
    allowed=r'[\u4e00-\u9fff\s，。！？；、：,.!?;:‘’“”"《》〈〉（）()—…·]+'
    if len(lines)!=count or any(len(s)!=7 for s in lines) or any(not re.fullmatch(allowed,s) for s in poem['lines']):
        return {**common,'status':'failed','reason':f'not {count} seven-character lines','matches':[]}
    expected={(i,j,c) for i,line in enumerate(lines,1) for j,c in enumerate(line,1)}
    rows=ledger.get('decisions',[]);actual=[(r.get('line'),r.get('position'),r.get('character')) for r in rows]
    if ledger.get('status')!='pass' or set(actual)!=expected or len(actual)!=count*7:
        return {**common,'status':'unknown','reason':'complete contextual readings required even at flexible positions','matches':[]}
    overrides={}
    for row in rows:
        card=ledger.get('source_cards',{}).get(row.get('card_id'))
        fields=('character','pinyin','sense','tone','rhyme','source','source_quote')
        if (row.get('source_verified') is not True or not isinstance(card,dict) or
            card.get('verified') is not True or any(not card.get(k) or row.get(k)!=card[k] for k in fields)):
            return {**common,'status':'unknown','reason':'unbound source decision','matches':[]}
        overrides[(row['line']-1,row['position']-1)]=[Reading(row['tone'],row['rhyme'],row['source'])]
    reports={}
    for name in names:
        target=get_target(name);tones=[REGULAR_LINES[s] for s in target['tones']]
        reports[name]=validate(lines,tones,[(i-1,6) for i in target['rhyme_lines_1based']],{},SOURCE,overrides)
    matches=[name for name,report in reports.items() if report['status']=='pass']
    return {**common,'status':'pass' if matches else 'unknown','matches':matches,'reports':reports,
        'reason':'covered regular form matched' if matches else 'not matched by covered forms; do not infer that all other forms are illegal'}
