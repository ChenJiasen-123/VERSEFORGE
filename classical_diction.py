"""Bare-poem diction contract; no task, source card or author plan enters its payload."""

POLICY={'version':'bare-diction-0.1','thinking':'enabled','max_tokens':8192,
    'approval':'no broken status or central issue; local doubts stay disclosed'}

SYSTEM='''只读给定的一首古诗，检查语句是否能自行成立；你没有题目、创作构思或作者解释，不替作者推测想完成什么任务。
逐句填写reading，辨认词语的实际搭配、动作与对象。允许省略、换主语、比喻、典语和非线性，不以日常白话顺畅为唯一标准，也不要求每句复述身份。
若能从诗中读出合理关系，应如实保留。若一个词或词组必须靠额外编造事实、改变字义才能接通，要指出具体缺口，不能列出多种猜想后就判已通。
能猜出作者想说什么，不等于原句搭配已成立。将原句译成顺畅白话时，核对是否悄悄补了原句没有支撑的动作或对象、改换了词义，或将半截复词自动扩成完整意思。单字活用与省略可以成立，但须联系实际句法，不因标作古雅、比喻或压缩便默认可通。
特别检查动词的意义方向：扩张、消解、保存、遗忘等不能在赏析中被偷换为相反作用。比喻允许新的搭配，也允许愁绪加深；须说明该动词在该句实际做了什么，不能仅因整句看似典雅就代换字义使它顺畅。
只评句法语义，不查是否合题、是否准确用典，不评创意高低，不强迫加故事或解释留白。
返回JSON {"status":"clear|uncertain|broken","reading":[{"passage_id":"p1","meaning":"此句可读出的实际关系，或具体缺口"}],"issues":[{"passage_id":"p1","importance":"central|local","problem":"具体词语关系问题"}],"reason":"整体判断依据"}。
reading逐句覆盖所有给定编号，issues无问题可为空；central只指影响主要语意的缺口。不要把示意枚举原样返回。'''

def validate_diction(value,passages):
    if not isinstance(value,dict):raise ValueError('diction response must be an object')
    if value.get('status') not in ('clear','uncertain','broken'):raise ValueError('invalid diction status')
    rows=value.get('reading');issues=value.get('issues')
    if not isinstance(rows,list) or len(rows)!=len(passages) or {x.get('passage_id') for x in rows}!=set(passages):raise ValueError('incomplete line readings')
    if any(not isinstance(x.get('meaning'),str) or not x['meaning'].strip() for x in rows):raise ValueError('missing actual reading')
    if not isinstance(issues,list) or any(x.get('passage_id') not in passages or x.get('importance') not in ('central','local') or not isinstance(x.get('problem'),str) or not x['problem'].strip() for x in issues):raise ValueError('invalid diction evidence')
    if not isinstance(value.get('reason'),str) or not value['reason'].strip():raise ValueError('missing reason')
    return value

def passes_diction(value):
    return value['status']!='broken' and not any(i['importance']=='central' for i in value['issues'])
