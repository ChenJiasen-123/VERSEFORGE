# Judge v7 区分度实验

固定种子 7122026；4 held_out 真诗 + 12 AI。Mann–Whitney U=41/48，AUC=0.8542（同分计半）；均值差 23.56，中位数差 31.31（真诗−AI，100分制）。

真诗均值 66.48 / 中位数 68.10；AI 均值 42.92 / 中位数 36.78。

## Gen6 C 离散度（总体标准差 ddof=0）

|范围|v7 std / 极差（100）|v6 std / 极差（5）|v6 std / 极差（线性乘20）|
|---|---|---|---|
|盲评4首|1.738 / 4.18|0.108 / 0.25|2.165 / 5.00|
|全8首（含后续非严格盲评补读）|11.968 / 35.43|0.165 / 0.50|3.307 / 10.00|

全C组 v6 literary_quality max=4.00。这只是观测上限，并非rubric硬上限。whimsical_twist：{'n': 8, 'mean': 3.875, 'median': 3.875, 'std': 0.125, 'min': 3.75, 'max': 4.0, 'range': 0.25}。不能把不同量纲直接比较；v7低分段压缩也是可能的副作用。

## 否决规则与拦截

raw=20×六维加权和；每个标签因子相乘，再取所有命中标签最低封顶。系数与封顶在 rubric_v7.py 冻结；不依据来源施加。所有标签最高封顶≤74。

- 《入住通知》：v6 4.00/5 → v7 34.58/100；raw 52.15；gag_or_copywriting_tone, zero_human_stake
- 《半块橡皮》：v6 3.75/5 → v7 38.45/100；raw 51.40；arbitrary_metaphor, zero_human_stake
- 《希望》：v6 3.75/5 → v7 34.27/100；raw 52.30；gag_or_copywriting_tone, over_explained_ending
- 《空衣架守则》：v6 3.75/5 → v7 37.05/100；raw 56.55；over_explained_ending, ai_literary_cliche

拦截是本评委自身标签与规则的一致性，尚无独立人类真值，不能声称准确率或假阳性率。真诗《大地之诗》同样被结尾说满折损，避免以真诗身份豁免。

## 16首完整对照

|匿名ID|来源|标题|v7|v6 /5|退稿理由|veto|
|---|---|---|---:|---:|---|---|
|P01|gen6_C|入住通知|34.58|4.0|芽的生命力被入住、房租的包袱消耗；末行只完成房客笑话，人的处境没有被改变。|gag_or_copywriting_tone, zero_human_stake|
|P02|corpus_held_out|闪电|84.45|缺失|问答式极短体可能过分依赖读者补足相遇情境；但触碰与电击的瞬时性互相校准，无多余说明。|无|
|P03|gen4_C|凌晨的冰箱|36.52|4.0|法庭、移民、传票连续堆梗，酸奶的过期与失眠者的寒冷尚未形成不可替代关系。|gag_or_copywriting_tone, arbitrary_metaphor|
|P04|gen6_C|半块橡皮|38.45|3.75|脾气没短和野字站起都在替橡皮强行配性格；雾到野字的转折缺少物理和心理必然。|arbitrary_metaphor, zero_human_stake|
|P05|gen5_C|晾衣绳|58.52|3.75|绳与太阳的弹性运动鲜明，但最后屋檐留在原地略像演示收尾，未留下具体人的损益。|zero_human_stake|
|P06|gen6_B|半块橡皮|72.95|3.0|末句把错与罪责巧妙相接，但轻得像没犯过仍接近格言，主体为何在此擦改没有展开。|无|
|P07|gen4_C|晾衣绳|31.53|4.25|星星举报内裤的落差只落成邻里笑话；天线比喻的信号没有承受更深的生活压力。|gag_or_copywriting_tone, zero_human_stake|
|P08|corpus_held_out|我不是我|45.27|缺失|万千形象与潜伏事物只有本体宣言，没有触觉或具体关系，结句重复题目，惊异依靠命题口气。|static_description|
|P09|corpus_held_out|大地之诗|52.0|缺失|笔树互换清楚，但就是到写诗一行把喻义讲尽，种树的行动被收成环保宣传式的圆满结论。|over_explained_ending|
|P10|corpus_held_out|痛风|84.2|缺失|血管蚯蚓略有熟悉的病痛拟物风险；骨缝的风却把不可见疼痛变成身体通道，结尾克制。|无|
|P11|gen4_C|半块橡皮的辞职信|29.15|4.25|辞职与方糖的反差主要靠跨物种笑话，橡皮进入咖啡没有支点，向世界道歉替身体经验喊话。|gag_or_copywriting_tone, arbitrary_metaphor, over_explained_ending|
|P12|gen6_C|希望|34.27|3.75|掀桌、勾销冬账、朝天喊、笑裂花盆连环拟人，芽的真实力量变成热闹的励志喜剧。|gag_or_copywriting_tone, over_explained_ending|
|P13|gen6_B|留一个位置|50.15|3.5|空衣架寄托缺席者有效，但让光挂上去过于顺手，亮意立即替代失落，缺少难以消解的抵抗。|ai_literary_cliche|
|P14|gen6_B|站牌下的一小片暖影|36.0|3.25|饭桌、路对齐、合伙人三套喻体互相稀释，最后共守光的温暖收束预制了读者的感动。|ai_literary_cliche, arbitrary_metaphor|
|P15|gen6_A|留出的位置|55.89|3.0|衣领应答把缺席变成可听的亲密，挪盆也有行动；但光多走两步的结尾过于舒适，熟悉的治愈写法压平了失去。|ai_literary_cliche|
|P16|gen6_C|空衣架守则|37.05|3.75|不叫空叫椅子的重命名先讲解再抒情，肩膀和光顺滑拼接，缺席被漂亮句子迅速解决。|over_explained_ending, ai_literary_cliche|

## 边界、复现与限制

语料和旧评分原样抽取，源文件 SHA-256 见 source_manifest.json。old_v6.score 明确采用 literary_quality_raw；style/fitness 等另存原始 components，不能混用。语料无 v6 则保持 null。

单次 Codex 离线主观评审，来源和旧分在16首评分前隐藏；非独立人类评分，标题可能被认出，不能保证认知盲态。结构检查时暴露《空夹值班》，它不在16首主分析内；补评显式标明非严格盲态，不合并AUC。只评一次，不按AUC调分。4首真诗/4首C都很小，探索性结果不证明普遍改进；六维仍可能相关，未验证正交性。

12对为目的性高信息量设计，非随机总体效应估计；前4对AI按旧v6≥4/5选取。category统一为诗歌对读以免泄漏配对类型。v6缺真诗分数，前4题一致率不可计算，明确排除；共同可比子集另报。四类精确一致与折叠平局方向一致分别统计；门槛差值>5/100，否则两首均≥75为高平局，其余低平局。

重现：依次运行 build_pool.py、offline_ratings.py、build_pairs.py --prepare、supplement_ratings.py、build_pairs.py、eval_discrimination.py、build_html.py、validate.py。脚本只使用标准库，不含模型服务或网络调用。评分复现指重放已保存判断，不是重生成主观判断。
