"""Prewriting choices, separate from retrospective claims about a finished poem."""

GUIDE='''
写诗之前先作手法布局，表达中心优先。优先考察用典/化典/多典合用、对面落笔、移情、比兴寄托、虚实与时间组织、复义等进阶方式，按题取舍。
在每条构思中另填method_layout:{"expression_center":"本诗要使读者经历什么",
"opportunities":[{"method":"考虑的手法","fit":"此题何处可用","gain":"可能增加的表达容量"}],
"selected":[{"method":"选中手法","role":"服务表达中心的作用","organization":"怎样参与关系、感知或时间的展开","source_ids":[]}],
"choice_reason":"采用或暂不采用的理由"}。
先比较可用路径再选择，不为每首强配进阶手法；selected可以为空，但须说明表达收益的取舍。手法名称开放，不限上述名单。
布局写组织关系，不预写诗句，也不把每句固定分配一个手法。后续创作、改稿可增加、替换或撤掉手法；保留写前布局原记录，新正文仍须独立重审。
在organization中交代手法如何参与全篇推进：起初是什么关系或感受，经何种观察、联想或转念，后文怎样承接。推进也可以是逐层深化，不必反转。不能只罗列地点、景物和手法名称。
多典合用时说明各典分别省去哪段交代、为当下增加什么、彼此如何接续；可共同深化同一关系，不强制每典对立，也不以数量加分。不必把这些说明写进诗里；诗成后读者仍须能从正文感受到联系。
'''


def validate_layout(layout,sources):
    if not isinstance(layout,dict):raise ValueError('missing prewriting method layout')
    def text(value):return isinstance(value,str) and bool(value.strip()) and len(value)<=1200
    if not all(text(layout.get(k)) for k in ('expression_center','choice_reason')):
        raise ValueError('method layout needs an expression center and choice rationale')
    opportunities=layout.get('opportunities');selected=layout.get('selected')
    if not isinstance(opportunities,list) or not opportunities or not isinstance(selected,list):
        raise ValueError('method layout must explore opportunities before choosing')
    for row in opportunities:
        if not isinstance(row,dict) or not all(text(row.get(k)) for k in ('method','fit','gain')):
            raise ValueError('method name alone is not a prewriting opportunity')
    normalized=[]
    for row in selected:
        if isinstance(row,dict) and 'role' not in row and 'gain' in row:
            row={**row,'role':row['gain']}
        if not isinstance(row,dict) or not all(text(row.get(k)) for k in ('method','role','organization')):
            raise ValueError('selected method needs an explored role and organization')
        # A later discovery need not be inserted into the earlier opportunity
        # list. Non-allusive methods need no source references.
        ids=row.get('source_ids',[])
        if (not isinstance(ids,list) or any(not isinstance(s,str) or s not in sources for s in ids) or
            len(ids)!=len(set(ids))):raise ValueError('unverified layout source')
        normalized.append({**row,'source_ids':ids})
    return {**layout,'selected':normalized}
