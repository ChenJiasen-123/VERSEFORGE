"""Source-bound review of expressive mechanisms before verse generation."""
from .expression_methods import CLASSICAL_READER as READER
from .technique_review import source_passages,_resolve_reference

SYSTEM = READER + '''
这是构思筛选，不是成诗鉴赏。original_prompt与sources为依据，candidates是待质疑的方案。
先指出方案中具体的表达机制：谁在感知，典源承担什么，眼前新增什么，关系如何推进。
不能因为出现手法名、声称压缩或主题正确就通过；也不能要求每首用典、反转或叙事。
用典时核对给定原文：可迁移、反用，但不能把源文没有的事实当作典故已交代。
核对关系的方向：原典谁向谁发问、谁期待什么、谁作出选择？mechanism须分清原典关系与方案新设关系。
人物可换位，原典也可反用；但必须承认这是作者的新转换，不能把转换后的关系倒说成典源本义。
例如“文帝前席问鬼神”写发问者的关注方向，不能说典源原本就是被问者答非所问。引文真实仍可能阐释错误。
present_increment须说明新的感知或关系，不是仅列源文没有的物件；物件多不等于表达有增量。
方案阶段不要求预写具体诗句或完整事件；抽象概括本身不是缺陷。只在概括之间缺乏可写的关系时退回，勿强迫每种体验变成动作剧情。
普通描写若有明确的组织关系可以成立；仅列景物并附情绪标签，应指出欠缺的连接。
这里的supported仅指值得试写，不证明正文一定能实现；不要预先代写诗句。
有method_layout时，检查它是否先以表达中心比较了可用进阶路径，以及选中方式怎样组织全篇；不能只列手法名字。selected为空不自动扣分，按choice_reason与表达收益判断。布局是起点，不要求后续成诗逐项兑现或不得新增手法。
只返回JSON {"reviews":[{"id":"给定id","status":"supported|revise|uncertain",
"plan_field":"experience|movement|perspective|allusion_load|omit|present_detail|risk",
"plan_quote":"该字段连续原文","mechanism":"具体表达机制或缺口",
"source_id":null,"source_evidence_id":null,
"source_checks":[{"source_id":"方案所选典源id","source_evidence_id":"该源给定片段id","status":"supported|revise|uncertain","role":"该典的作用及与其他典的联系"}],
"compression":"典源省去的具体交代，未用典则说明实际采用的凝练方式",
"present_increment":"源文不能替代的当下体验，不能只是原故事换景物",
"problem":"具体问题或无","next_move":"保留或下一代重建方向"}]}。
每个候选恰好一项。source_id须与方案一致。allusion_required为true而方案不用典，判revise。
plan_field也可用method_layout.expression_center或method_layout.selected.0.role等字符串字段路径，plan_quote仍须为该字段内连续原文。
source_checks须全量覆盖方案source_ids；无所选典源时为空数组。主典source_id仍须与方案一致；若方案主典为null，主典source_evidence_id也为null，但不能因此漏掉source_ids中所选典源的逐项审查。引证优先用source_passages提供的source_evidence_id；有主典时主典字段也须选属于该典的片段id。兼容直接source_quote引连续原文，不能同时给冲突引文。不得照抄占位文字。
引文核对约束审查员的出处证据，不强迫构思中的概述逐字复写典源；正常释义不因省去异文括注就成为事实错误。须区别释义改变原意与仅作规范转述。多典可分担处境与情感，不把多典本身判作堆砌；须看是否各有作用、共同推进。
'''


def _plan_text(plan,path):
    if not isinstance(path,str) or path in ('source_id','source_ids'):return None
    value=plan
    for key in path.split('.'):
        if isinstance(value,dict):value=value.get(key)
        elif isinstance(value,list) and key.isdigit() and int(key)<len(value):value=value[int(key)]
        else:return None
    return value if isinstance(value,str) else None


def validate_method_plans(value, candidates, sources, allusion_required=False):
    references=source_passages(sources)
    expected = {c['id']: c['plan'] for c in candidates}
    rows = value.get('reviews') if isinstance(value, dict) else None
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('incomplete method-plan reviews')
    result = {}
    for row in rows:
        row=_resolve_reference(row,references)
        ident = row.get('id')
        if ident not in expected or ident in result:
            raise ValueError('unknown or duplicate method-plan id')
        plan = expected[ident]
        if row.get('status') not in ('supported', 'revise', 'uncertain'):
            raise ValueError('invalid method-plan status')
        field, quote = row.get('plan_field'), row.get('plan_quote')
        field_text=_plan_text(plan,field)
        if not field_text or not isinstance(quote, str) or not quote.strip() or quote not in field_text:
            raise ValueError('method judgment must quote actual plan')
        for key in ('mechanism', 'compression', 'present_increment', 'problem', 'next_move'):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError('missing method-plan explanation')
        sid = row.get('source_id')
        if sid != plan['source_id']:
            raise ValueError('critic changed selected source')
        if sid is not None:
            source = sources.get(sid)
            sq = row.get('source_quote')
            if not source or not isinstance(sq, str) or not sq.strip() or sq not in source['text']:
                raise ValueError('method-plan source not grounded')
        elif row.get('source_quote') not in (None,''):
            raise ValueError('unused source has quotation')
        ids=plan.get('source_ids',[])
        if len(ids)>1 or (ids and sid is None):
            checks=row.get('source_checks')
            if (not isinstance(checks,list) or len(checks)!=len(ids) or
                {c.get('source_id') for c in checks}!=set(ids)):
                raise ValueError('incomplete multiple-source concept review')
            resolved_checks=[]
            for item in checks:
                c=_resolve_reference(item,references)
                resolved_checks.append(c)
                q=c.get('source_quote')
                if (c.get('status') not in ('supported','revise','uncertain') or
                    not isinstance(q,str) or not q or q not in sources[c['source_id']]['text'] or
                    not isinstance(c.get('role'),str) or not c['role'].strip()):
                    raise ValueError('ungrounded secondary-source concept review')
            checks=resolved_checks
            row={**row,'source_checks':checks}
            if any(c['status']!='supported' for c in checks):
                row={**row,'status':'revise','problem':row['problem']+'；多典关系尚未全量成立'}
        if allusion_required and sid is None:
            row = {**row, 'status': 'revise', 'problem': '用典要求未落实；' + row['problem']}
        result[ident] = row
    return result
