"""Source-bound review of expressive mechanisms before verse generation."""
from .expression_methods import CLASSICAL_READER as READER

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
只返回JSON {"reviews":[{"id":"给定id","status":"supported|revise|uncertain",
"plan_field":"experience|movement|perspective|allusion_load|omit|present_detail|risk",
"plan_quote":"该字段连续原文","mechanism":"具体表达机制或缺口",
"source_id":null,"source_quote":"用典时引给定典源连续原文，否则空串",
"compression":"典源省去的具体交代，未用典则说明实际采用的凝练方式",
"present_increment":"源文不能替代的当下体验，不能只是原故事换景物",
"problem":"具体问题或无","next_move":"保留或下一代重建方向"}]}。
每个候选恰好一项。source_id须与方案一致。allusion_required为true而方案不用典，判revise。
'''


def validate_method_plans(value, candidates, sources, allusion_required=False):
    expected = {c['id']: c['plan'] for c in candidates}
    rows = value.get('reviews') if isinstance(value, dict) else None
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('incomplete method-plan reviews')
    result = {}
    for row in rows:
        ident = row.get('id')
        if ident not in expected or ident in result:
            raise ValueError('unknown or duplicate method-plan id')
        plan = expected[ident]
        if row.get('status') not in ('supported', 'revise', 'uncertain'):
            raise ValueError('invalid method-plan status')
        field, quote = row.get('plan_field'), row.get('plan_quote')
        if field == 'source_id' or field not in plan or not isinstance(quote, str) or not quote.strip() or quote not in plan[field]:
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
        elif row.get('source_quote') != '':
            raise ValueError('unused source has quotation')
        if allusion_required and sid is None:
            row = {**row, 'status': 'revise', 'problem': '用典要求未落实；' + row['problem']}
        result[ident] = row
    return result
