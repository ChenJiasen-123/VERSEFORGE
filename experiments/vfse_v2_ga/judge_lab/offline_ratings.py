"""Direct offline editorial judgments, written before consulting sample_key.
Tuple order: rejection reason, veto flags, six quarter-step dimensions in WEIGHTS order.
No automatic text scoring and no remote model calls.
"""
RATINGS = {
'P01':('芽的生命力被入住、房租的包袱消耗；末行只完成房客笑话，人的处境没有被改变。',['gag_or_copywriting_tone','zero_human_stake'],[2.75,2.5,2.75,1.5,3.75,2.5]),
'P02':('问答式极短体可能过分依赖读者补足相遇情境；但触碰与电击的瞬时性互相校准，无多余说明。',[],[4.5,4,4,4.25,4.5,4]),
'P03':('法庭、移民、传票连续堆梗，酸奶的过期与失眠者的寒冷尚未形成不可替代关系。',['gag_or_copywriting_tone','arbitrary_metaphor'],[2.5,2.75,2.75,2.5,3,2.5]),
'P04':('脾气没短和野字站起都在替橡皮强行配性格；雾到野字的转折缺少物理和心理必然。',['arbitrary_metaphor','zero_human_stake'],[2.5,2.75,2.75,1.5,3.5,2.5]),
'P05':('绳与太阳的弹性运动鲜明，但最后屋檐留在原地略像演示收尾，未留下具体人的损益。',['zero_human_stake'],[3.75,3.75,3.5,2,3.75,3.75]),
'P06':('末句把错与罪责巧妙相接，但轻得像没犯过仍接近格言，主体为何在此擦改没有展开。',[],[3.75,3.5,3.75,3.5,4,3.25]),
'P07':('星星举报内裤的落差只落成邻里笑话；天线比喻的信号没有承受更深的生活压力。',['gag_or_copywriting_tone','zero_human_stake'],[2.5,2.25,2.5,1.25,3.5,2.5]),
'P08':('万千形象与潜伏事物只有本体宣言，没有触觉或具体关系，结句重复题目，惊异依靠命题口气。',['static_description'],[2.5,2.75,1.5,2.5,3.5,2.75]),
'P09':('笔树互换清楚，但就是到写诗一行把喻义讲尽，种树的行动被收成环保宣传式的圆满结论。',['over_explained_ending'],[3.5,3,2.75,2.5,3.75,3]),
'P10':('血管蚯蚓略有熟悉的病痛拟物风险；骨缝的风却把不可见疼痛变成身体通道，结尾克制。',[],[4.25,3.75,4.75,4.25,4.25,4]),
'P11':('辞职与方糖的反差主要靠跨物种笑话，橡皮进入咖啡没有支点，向世界道歉替身体经验喊话。',['gag_or_copywriting_tone','arbitrary_metaphor','over_explained_ending'],[2.25,2.5,2.5,2.5,3.25,2.5]),
'P12':('掀桌、勾销冬账、朝天喊、笑裂花盆连环拟人，芽的真实力量变成热闹的励志喜剧。',['gag_or_copywriting_tone','over_explained_ending'],[2.5,2.75,2.75,2,3.25,2.5]),
'P13':('空衣架寄托缺席者有效，但让光挂上去过于顺手，亮意立即替代失落，缺少难以消解的抵抗。',['ai_literary_cliche'],[3.25,3,3.25,3.25,3.75,2.75]),
'P14':('饭桌、路对齐、合伙人三套喻体互相稀释，最后共守光的温暖收束预制了读者的感动。',['ai_literary_cliche','arbitrary_metaphor'],[2.5,2.5,2.75,2.75,3,2.25]),
'P15':('衣领应答把缺席变成可听的亲密，挪盆也有行动；但光多走两步的结尾过于舒适，熟悉的治愈写法压平了失去。',['ai_literary_cliche'],[3.5,3.5,3.75,3.75,4,2.75]),
'P16':('不叫空叫椅子的重命名先讲解再抒情，肩膀和光顺滑拼接，缺席被漂亮句子迅速解决。',['over_explained_ending','ai_literary_cliche'],[2.75,2.75,3,2.5,3.5,2.5]),
}
if __name__=='__main__':
    from build_pool import dump
    from rubric_v7 import WEIGHTS,score_v7_from_dimensions
    rows=[]
    for aid,(reason,flags,values) in RATINGS.items():
        dimensions=dict(zip(WEIGHTS,values))
        rows.append(dict(anonymous_id=aid,rejection_reason=reason,taste_veto_flags=flags,dimensions=dimensions,**score_v7_from_dimensions(dimensions,flags)))
    dump('v7_scores.json',{'rubric':'v7-prototype-1','evaluator':'Codex direct offline editorial judgment; no API','scope':'16 source-masked poems; scores fixed before source unmasking','scores':rows})
