"""Ancillary readings after primary unmasking; not part of the 16-poem AUC.
Selection was purposeful and source familiarity is possible; S01 prior exposure explicit.
"""
from build_pool import dump
from rubric_v7 import WEIGHTS,score_v7_from_dimensions
R={
'S01':('咬空气的夹子有力度，但像在说直接解释留位，末句俏皮替等待卸掉了重量。',['over_explained_ending'],[3.5,3.25,3.5,3.25,3.75,3]),
'S02':('小行星到种句号更换奇想轴，手背的白本可成立，却被未写完的句号惯用抒情覆盖。',['arbitrary_metaphor','ai_literary_cliche'],[2.75,2.75,3.25,3,3,2.5]),
'S03':('影子与鞋底接近身体，但阴影晒暖鞋底的物理关系含混，最后温暖奉献的人设收得过满。',['over_explained_ending'],[3,2.75,3.25,2.75,3.5,3]),
'S04':('细缝变窗的尺度跃迁清楚，却是熟悉的希望寓言；顶成窗的实体后果尚不足以摆脱励志金句。',['over_explained_ending'],[3.5,3.25,3,2.5,3.75,2.75]),
'S05':('车与长椅通过重量和上下客真实相接，但谁坐下谁到站太圆滑，困在站台的人的急迫还没有进入。',[],[3.75,3.5,3.25,2.75,4,3.75]),
'S06':('擦痕的小坑有触觉，把一个世代擦透却缺少所指，烫手与催错的后果由修辞硬造。',['arbitrary_metaphor'],[3,3,3.5,2.75,3.25,3]),
'S07':('冰川到宇宙尺度逐级加码，但缺少必须走到宇宙的生活理由，解冻自己配粥把孤独兑成了包袱。',['gag_or_copywriting_tone','arbitrary_metaphor'],[3,3.25,3.5,3,3.25,3]),
}
rows=[]
for aid,(reason,flags,values) in R.items():
    d=dict(zip(WEIGHTS,values)); rows.append(dict(anonymous_id=aid,rejection_reason=reason,taste_veto_flags=flags,dimensions=d,**score_v7_from_dimensions(d,flags)))
dump('v7_supplement.json',{'scope':__doc__,'scores':rows})
