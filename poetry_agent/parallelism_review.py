"""Independent, exact-body semantic review of the two middle lushi couplets."""
import json
from .context_review import body_hash

SYSTEM='''只读给定律诗正文，独立检查颔联（3、4句）、颈联（5、6句）的对仗。不看作者构思、拟用手法或旧评分。
逐联检查词语在该句中的实际作用、句法组织及意义关系，不仅数相同字数。名词能作动词，典语可整体成分相对，流水对可以上下承接；不机械要求逐字词性或意义完全相反。
句法可通而稍宽，与句法不成立、生造搭配要区分；不为求工改坏表达。对仗不证明全诗表意、用典、格律皆通过。
古诗可用名词性、形容词性谓语及名词意象并置，不能单凭“缺少谓语动词”判句法不成立；仍须具体解释两句怎样组织，是否构成有据的宽对或承接，不能由此一律放行。远近、动静、自然与人事可以形成对照，不因意象不属同一类别就断言没有意义关系。
返回一个JSON：{"status":"pass|revise|uncertain","couplets":[{"lines":[3,4],"upper":"给定上句原文","lower":"给定下句原文","verdict":"supported|partial|unsupported|uncertain","syntax":"实际句法如何相对或哪里不称","meaning":"两句怎样相映或承接","evidence":[{"upper_quote":"上句连续原文","lower_quote":"下句连续原文","relation":"该处实际对法或问题"}],"problem":"具体问题或无"},同结构的[5,6]联],"reason":"整体依据"}。
完整覆盖两联，不能把未见证据的所谓破格、借对当成自动豁免。整体pass须两联均supported；无把握uncertain。'''


def validate_parallelism(value,poem):
    if not isinstance(value,dict) or value.get('status') not in ('pass','revise','uncertain'):
        raise ValueError('invalid parallelism status')
    if len(poem['lines'])!=8:raise ValueError('parallelism reviewer needs eight-line lushi')
    rows=value.get('couplets')
    if not isinstance(rows,list) or len(rows)!=2:raise ValueError('both middle couplets required')
    seen=set()
    for row in rows:
        pair=row.get('lines')
        if pair not in ([3,4],[5,6]) or tuple(pair) in seen:raise ValueError('invalid couplet pair')
        seen.add(tuple(pair));upper,lower=[poem['lines'][n-1] for n in pair]
        if row.get('upper')!=upper or row.get('lower')!=lower:raise ValueError('stale couplet evidence')
        if row.get('verdict') not in ('supported','partial','unsupported','uncertain'):raise ValueError('invalid couplet verdict')
        if any(not isinstance(row.get(k),str) or not row[k].strip() for k in ('syntax','meaning','problem')):
            raise ValueError('missing actual couplet analysis')
        evidence=row.get('evidence')
        if not isinstance(evidence,list) or not evidence:raise ValueError('missing couplet evidence')
        for item in evidence:
            for key,line in (('upper_quote',upper),('lower_quote',lower)):
                quote=item.get(key)
                if not isinstance(quote,str) or not quote or quote not in line:raise ValueError('invented couplet quote')
            if not isinstance(item.get('relation'),str) or not item['relation'].strip():raise ValueError('missing quoted relation')
    if not isinstance(value.get('reason'),str) or not value['reason'].strip():raise ValueError('missing parallelism basis')
    # Aggregate the two actual judgments deterministically. Keep a contradictory
    # model header for audit; it must neither hide a failed pair nor overrule
    # two complete supported pair judgments by a stray status token.
    verdicts={r['verdict'] for r in rows}
    status='pass' if verdicts=={'supported'} else 'uncertain' if 'uncertain' in verdicts else 'revise'
    return {**value,'reported_status':value.get('reported_status',value['status']),'status':status,
        'aggregation':'Derived from both bound couplet verdicts; no pair judgment changed',
        'body_sha256':body_hash(poem['lines']),
        'scope':'Exact-body model judgment of middle-couplet syntax and meaning, not objective literary certification'}


def review_parallelism(poem,client,*,save_response=lambda _:None):
    result=client.complete(SYSTEM,json.dumps({'passages':{f'p{i}':s for i,s in enumerate(poem['lines'],1)}},ensure_ascii=False),
                           timeout=90,max_tokens=6000,thinking='disabled')
    save_response(result)
    return validate_parallelism(json.loads(result['content']),poem)
