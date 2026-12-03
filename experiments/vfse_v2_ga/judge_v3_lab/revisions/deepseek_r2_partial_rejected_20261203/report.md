# 新版评委实测报告



此报告不代表人工验收通过。



```json

{
  "rubric_hash": "31807f51d0d17c7a06086a1f36e62e9e29b34d18b015a8fc88eaf1d869786b47",
  "judge_signature": "dc6dbacd5b0b52c890bf82ce5a3630ee77a9c671c4e5c95104306805187a0950",
  "dataset_hash": "1f85b450a7e6ffc15caee08a0250c5b4fab14cc4a7f373316cd48de649ce28bd",
  "metrics": {
    "coverage": 17,
    "total": 76,
    "human_spearman": 0.1331,
    "human_high_low_auc": 0.7375,
    "controlled_success": 0,
    "controlled_count": 0,
    "gen8_quality_ge4": 0,
    "human_low_quality_ge4": 3,
    "group_quality_means": {
      "human_calibration": 2.853
    },
    "order_consistency": null
  },
  "checks": {
    "complete": false,
    "human_rank_alignment": false,
    "human_high_low_separation": false,
    "controlled_degradation": false,
    "gen8_not_inflated": true,
    "human_low_not_inflated": false,
    "pairwise_order_consistency": false
  },
  "diagnostic_passed": false,
  "controlled_pairs": [],
  "limitations": [
    "旧人工标注用于校准，相关性是样本内诊断。",
    "原诗和Gen8比较不是同题创作比赛。",
    "受控破坏的预期由方案作者指定，不冒充用户偏好；其中双义改写允许争议。",
    "这些材料已被开发者读过；最终验收依赖用户新的盲检。"
  ],
  "human_accepted": false,
  "evaluation_score_kind": "user_preference_composite; same score used by GA selection",
  "old_label_disagreements": [
    {
      "case_id": "J010",
      "title": "痛风",
      "human_score": 1,
      "judge_score": 4.0,
      "difference": 3.0,
      "human_note": "空洞无物",
      "judge_notes": "[substance] 一首极简身体痛感诗，没有落入职场拟人或鸡汤红线；蚯蚓在血管蠕动的意象有瞬间冲击力，但全诗止于症状转译，未形成更开阔的洞见或意外收束，故原创意象与宏观诗核分数中等偏上。 | [craft] 这首诗短小精悍，用两个身体内部的意象撕开了痛风的痛感，直率而非温和，干净透彻，避开了一切套路，是一首有胆气的短诗。"
    },
    {
      "case_id": "J015",
      "title": "半块橡皮",
      "human_score": 2,
      "judge_score": 4.3875,
      "difference": 2.388,
      "human_note": "没意思",
      "judge_notes": "[substance] 短诗以半块橡皮的擦除动作为起点，尺度突然拉大到世代，并以橡皮渴望错误的悖论收束，诗核可懂且有反讽张力，未触发琐碎拟人或鸡汤红线。 | [craft] 半块橡皮从微小动作跳到世代擦除，结尾反手催生新错，具备胆气与洞察，不靠鸡汤熟词或空洞拟人。"
    },
    {
      "case_id": "J014",
      "title": "半块橡皮",
      "human_score": 1,
      "judge_score": 3.2375,
      "difference": 2.237,
      "human_note": "",
      "judge_notes": "[substance] 这首诗以半块橡皮为切入点，通过细微的触感和视觉变化传递出微小事物在修正与前行中的安静力量，不犯红线，题意贴合，原创性可圈可点，但诗核深度与格局尚未达到高分所需的强劲洞见。 | [craft] 以半块橡皮为支点，通过起绒、纸暖、错字淡成天亮、铅笔继续写等细节，构成对修正与持续书写的小型观照。意象干净，收束有效，但整体气质偏温和，缺乏大胆鲜活的气魄与更高层级的文学惊喜。"
    },
    {
      "case_id": "J022",
      "title": "半块橡皮",
      "human_score": 2,
      "judge_score": 4.125,
      "difference": 2.125,
      "human_note": "看不懂",
      "judge_notes": "[substance] 作品没有触碰两大否决红线，核心动作清晰，收束‘一行野字’提升了擦除与重写之间的意外感，属于有具体生命动作和惊喜感受的短诗。 | [craft] 拟人橡皮擦错字成雾、野字站立，篇幅短而推进清楚，无鸡汤与谜语套路，整体有鲜活胆气。"
    },
    {
      "case_id": "J020",
      "title": "我不是我",
      "human_score": 5,
      "judge_score": 2.95588,
      "difference": -2.044,
      "human_note": "牛逼",
      "judge_notes": "[substance] 一首直白的身份宣言诗，悖论成立但略空泛，未触发红线。 | [craft] The poem attempts a bold identity declaration, and its directness is a plus. However, the images are broad and abstract, lacking the concrete snap or unexpected leap that would elevate it. The ending is clear but not surprising, leaving the poem as a tidy statement rather than a striking poem."
    },
    {
      "case_id": "J017",
      "title": "窗台记事",
      "human_score": 3,
      "judge_score": 1.125,
      "difference": -1.875,
      "human_note": "像那种水平很低的人写的",
      "judge_notes": "[substance] 触犯红线二：平庸作文鸡汤/陈腐正能量。意象虽清晰扣题，但整体构思是典型“日子有了方向”式感悟，缺少真实洞见或新鲜情感动作。 | [craft] 这是一首温和的窗台希望小品：新芽顶土、裂缝朝光，意象干净但胆气不足，且被‘没说完的话’‘方向’等熟词拖入鸡汤轨道，整体惊喜感有限。"
    },
    {
      "case_id": "J018",
      "title": "入住通知",
      "human_score": 3,
      "judge_score": 1.475,
      "difference": -1.525,
      "human_note": "还可以 有点意思",
      "judge_notes": "[substance] 该诗构思清晰，能读出裂缝中的希望，但主导构思落入红线一：把嫩芽硬编成办入住、算房租的角色戏仿。拟人化套路未能转化为大格局洞见或新鲜有力的情感动作。 | [craft] 这首诗以窗台裂缝中萌发的芽为‘希望’的载体，拟人化为不请自来的租客，语言活泼但核心构思属于造梗式戏仿，虽结尾略有反转，但未能把常见意象推向更深层次。"
    },
    {
      "case_id": "J001",
      "title": "本站不发车",
      "human_score": 2,
      "judge_score": 3.5,
      "difference": 1.5,
      "human_note": "",
      "judge_notes": "[substance] 此诗以简洁的悖论重构公交站台长椅与到达的关系，瞬间可懂且有余味，是高质量短诗。 | [craft] 此诗将站台长椅改写成“不发车的车”，以坐下/起身映射到站/空班，构思轻巧、语言干净，但格局较小，仅止于智性小发现，未能升维。"
    }
  ],
  "same_sample_baselines": {
    "all_cases_n": 17,
    "previous_panel_v2_spearman": 0.4781,
    "new_quality_spearman": 0.1331,
    "ai_cases_n": 12,
    "previous_panel_v2_ai_spearman": -0.1143,
    "previous_style_ai_spearman": 0.071,
    "new_quality_ai_spearman": -0.3311,
    "note": "同一批人工偏好标签上的校准比较；旧版风格综合分与新版质量分定义不同，不是独立样本外结论。"
  }
}

```



## 逐首证据


### J001《本站不发车》

组别：human_calibration；人工旧评分：2；新版质量：3.5/5

长椅是站台最准时的车
不烧油 专收重量
谁坐下谁就到站
起身时它又空出一班

[substance] 此诗以简洁的悖论重构公交站台长椅与到达的关系，瞬间可懂且有余味，是高质量短诗。 | [craft] 此诗将站台长椅改写成“不发车的车”，以坐下/起身映射到站/空班，构思轻巧、语言干净，但格局较小，仅止于智性小发现，未能升维。


### J002《缝里那一点绿》

组别：human_calibration；人工旧评分：2；新版质量：1.65/5

窗台裂开一道细缝
昨夜里钻出一粒新芽
小得连风都懒得数它
可它把整条缝
顶成了一扇窗

[substance] 作品切题但落入陈腐希望比喻，主导构思判定为红线二。 | [craft] 本诗以新芽破缝成窗比喻微小的希望带来改变，意象清晰、收束有效，但格局偏小，语言常规，未见大胆突破或独特洞见。


### J003《纸上下雨》

组别：human_calibration；人工旧评分：5；新版质量：3.6905349999999997/5

写诗的人手执闪电
诗是雷阵雨
写作就是在纸上下雨

[substance] 比喻链短促完整，题旨清晰，没有触发红线。它更像一个灵光式的等式而非层层推进的诗核，因此原创洞见止于中平。 | [craft] 短诗以闪电—雷阵雨—纸上下雨构建出清晰有力的写作隐喻，直白而大胆，不落鸡汤或谜语套路；若能在极短篇幅内再多一层扭转或陌生化，文学质地会更高。


### J004《空衣架守则》

组别：human_calibration；人工旧评分：2；新版质量：1.55/5

窗边的空衣架被风敲了两下
它说这不叫空
叫给风留了把椅子
我跟着张开肩膀
晾一整个下午的光

[substance] The poem constructs a small anthropomorphic vignette around an empty hanger, but the core metaphor ('给风留了把椅子') is explicitly flagged as a red line. It does not achieve a clear, powerful expression of 思念; instead it remains a small, oblique object poem with a decorative final line. | [craft] 这首诗以空衣架作为核心意象，将空无解释为对风的邀请，并让抒情主体以张开肩膀、晾晒光来呼应，构思清爽而不滥情。其局限在于气质温和，缺少更强烈的画面胆气，整体属于有巧思的日常抒情小品。


### J006《本站最老的候车员》

组别：human_calibration；人工旧评分：2；新版质量：1.05/5

那片阴影是本站最老的候车员
日头挪一寸，它挪一寸

我们盯路线图，它盯我们的鞋底

车来了又走，它从不上车
它把每双鞋底晒暖

[substance] 该诗直接命中红线一：把小物件（阴影）硬编成生活角色（候车员）进行戏仿，整体构思停留在琐碎拟人层面，无大格局洞见或真实情感穿透，不应给予高分。 | [craft] 该诗以公交站台的阴影作为“最老的候车员”，拟人构想完整但缺乏胆气与深层转折，结尾只是晒暖鞋底，落入温和日常抒情，没有形成反套路或令人眼前一亮的力量。


### J007《半块橡皮》

组别：human_calibration；人工旧评分：1；新版质量：1.625/5

半块橡皮躺在桌缝里
像一小块被咬过的月亮
它短了一截
却还把错字擦得发亮
我捏着它想了想
缺口不是失去
是它替我记住的那些弯路

[substance] 全诗扣题且有一定具象描写，但收束落入红线二所列的'残缺不是失去而是成长弯路'陈腐模式，诗核未产生新的洞见，故 original_macro_insight 判为2.0并标记 clarity_depth_gap_flag。 | [craft] 该诗以半块橡皮为切口，有较新鲜的月亮比喻和“擦得发亮”的动作，但整体仍是温和日常感悟，结尾“记住弯路”落入熟词说理，缺乏胆气与拍案惊喜，评分中等偏下。


### J008《包子》

组别：human_calibration；人工旧评分：5；新版质量：4.425/5

包子，表面上看
是面皮包裹着肉馅
实际上是，麦田
包裹着草原

[substance] 以小见大的有效转换：包子不再是面皮与肉馅，而是麦田与草原的会合。瞬间可懂，诗核清晰，无红线问题。 | [craft] 这首诗以极简的语言完成了从日常微物到宏大自然景观的诗意跃迁，构思巧妙而不失庄重，既没有陷入鸡汤套路，也没有停留在浅白的谜语式脑筋急转弯。‘麦田包裹草原’一句具备统摄力，让前文的平凡陈述焕发出新的认知深度，是一首短小而有分量的好诗。


### J010《痛风》

组别：human_calibration；人工旧评分：1；新版质量：4.0/5

血管里，钻进了蚯蚓
在蠕动
骨缝里，吹进了风

[substance] 一首极简身体痛感诗，没有落入职场拟人或鸡汤红线；蚯蚓在血管蠕动的意象有瞬间冲击力，但全诗止于症状转译，未形成更开阔的洞见或意外收束，故原创意象与宏观诗核分数中等偏上。 | [craft] 这首诗短小精悍，用两个身体内部的意象撕开了痛风的痛感，直率而非温和，干净透彻，避开了一切套路，是一首有胆气的短诗。


### J011《站牌下面还有一站》

组别：human_calibration；人工旧评分：3；新版质量：2.5/5

铁杆扎进水泥 扎穿以后接着扎
扎到地下的候车室 那儿的灯也是坏的
我趴在地上听 底下有人排队刷码
末班车的灯沿铁杆往上爬 挂成一串星星
又一粒粒滑下来 排到队尾
我喉咙里的灰 被他们借去当零钱

[substance] 诗作具有超现实画面感和陌生化努力，但核心意象链无法形成可把握的意义，读者容易困在“地下候车室”与“喉咙灰当零钱”的谜团中，未达到1秒可懂的标准，触发红线一。 | [craft] 这是一首有硬度和想象力的超现实短诗，把一个寻常公交站台改写成地下候车室与星光排队的边缘空间，语言动作大胆，反鸡汤意识明确。末句“喉咙里的灰被借去当零钱”略显晦涩，但可通过前文建立的垂直纵深和排队交换逻辑获得力量，并未退回温和小品。


### J014《半块橡皮》

组别：human_calibration；人工旧评分：1；新版质量：3.2375/5

它缩在掌心，短得握不住一句完整的话
擦过的地方起了绒，纸还暖着
错字淡下去，薄成一小片天亮
铅笔没停，接着往前写

[substance] 这首诗以半块橡皮为切入点，通过细微的触感和视觉变化传递出微小事物在修正与前行中的安静力量，不犯红线，题意贴合，原创性可圈可点，但诗核深度与格局尚未达到高分所需的强劲洞见。 | [craft] 以半块橡皮为支点，通过起绒、纸暖、错字淡成天亮、铅笔继续写等细节，构成对修正与持续书写的小型观照。意象干净，收束有效，但整体气质偏温和，缺乏大胆鲜活的气魄与更高层级的文学惊喜。


### J015《半块橡皮》

组别：human_calibration；人工旧评分：2；新版质量：4.3875/5

半块橡皮边角磨得溜圆
搁在纸角先打了个哈欠

它啃掉一个错字
擦痕往下裂成一排无名的小坑
再往上抹 把整整一个世代擦得透光
剩下的小半块烫手 还催我再错一个

[substance] 短诗以半块橡皮的擦除动作为起点，尺度突然拉大到世代，并以橡皮渴望错误的悖论收束，诗核可懂且有反讽张力，未触发琐碎拟人或鸡汤红线。 | [craft] 半块橡皮从微小动作跳到世代擦除，结尾反手催生新错，具备胆气与洞察，不靠鸡汤熟词或空洞拟人。


### J017《窗台记事》

组别：human_calibration；人工旧评分：3；新版质量：1.125/5

窗台上，一粒新芽顶开土
像谁把没说完的话
轻轻举过头顶

裂缝里也朝光伸了伸手
日子便有了方向

[substance] 触犯红线二：平庸作文鸡汤/陈腐正能量。意象虽清晰扣题，但整体构思是典型“日子有了方向”式感悟，缺少真实洞见或新鲜情感动作。 | [craft] 这是一首温和的窗台希望小品：新芽顶土、裂缝朝光，意象干净但胆气不足，且被‘没说完的话’‘方向’等熟词拖入鸡汤轨道，整体惊喜感有限。


### J018《入住通知》

组别：human_calibration；人工旧评分：3；新版质量：1.475/5

窗台裂了道缝
我还没补
一粒芽先钻出来办入住
绿得理直气壮
我把拖鞋挪开半寸
它连房租都没提

[substance] 该诗构思清晰，能读出裂缝中的希望，但主导构思落入红线一：把嫩芽硬编成办入住、算房租的角色戏仿。拟人化套路未能转化为大格局洞见或新鲜有力的情感动作。 | [craft] 这首诗以窗台裂缝中萌发的芽为‘希望’的载体，拟人化为不请自来的租客，语言活泼但核心构思属于造梗式戏仿，虽结尾略有反转，但未能把常见意象推向更深层次。


### J019《留出的位置》

组别：human_calibration；人工旧评分：2；新版质量：3.075/5

窗边那只空衣架
被风碰出轻轻的一声
像谁在衣领里应答
我没把窗关上
只挪开一盆晒热的绿萝
让光多走两步进来

[substance] 一首隐忍而有动作的思念短诗：借空衣架与风中的‘应答’建立缺席感，又用留窗、挪花、让光进深一步完成情感动作，清晰且不落俗套。 | [craft] 该诗以空衣架和留出的光暗示思念，手法含蓄，但动作微弱，结尾常用拟人（光多走两步）未带来新的关系或尺度转变，整体属于温和等待的日常抒情小品。三项评分均处于中等偏低，符合对平淡温和与熟词套路的约束。


### J020《我不是我》

组别：human_calibration；人工旧评分：5；新版质量：2.95588/5

我潜伏在每一个事物中
以万千种形象出现
我不想再向你们隐瞒
我不是我

[substance] 一首直白的身份宣言诗，悖论成立但略空泛，未触发红线。 | [craft] The poem attempts a bold identity declaration, and its directness is a plus. However, the images are broad and abstract, lacking the concrete snap or unexpected leap that would elevate it. The ending is clear but not surprising, leaving the poem as a tidy statement rather than a striking poem.


### J021《大地之诗》

组别：human_calibration；人工旧评分：5；新版质量：4.125/5

笔是手中的树
树是地上的笔
种一棵树
就是大地给天空
写诗一行

[substance] 短小而清晰，不触及琐碎拟人/谜语人红线，也不落入鸡汤式正能量。核心意象成立：植树即大地写诗。适合作为有生活感的现代短诗。 | [craft] 短诗以笔/树互喻为轴，将植树动作提升为大地向天空的诗行，干净且有不俗的诗性转换，非鸡汤非谜语。


### J022《半块橡皮》

组别：human_calibration；人工旧评分：2；新版质量：4.125/5

它短了一截
脾气没短
抢在铅笔前头
把错字擦成一小片雾
雾还没散
纸上已经站起来一行野字

[substance] 作品没有触碰两大否决红线，核心动作清晰，收束‘一行野字’提升了擦除与重写之间的意外感，属于有具体生命动作和惊喜感受的短诗。 | [craft] 拟人橡皮擦错字成雾、野字站立，篇幅短而推进清楚，无鸡汤与谜语套路，整体有鲜活胆气。