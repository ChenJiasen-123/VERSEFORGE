# 新版评委实测报告



此报告不代表人工验收通过。



```json

{
  "rubric_hash": "1bb2883b09f493213d6623b8901a48b21361a68571a1d8bc244085e1da79506f",
  "judge_signature": "393459f6a228dd5c2850d4c4cbc134c712a4b07cd5cc6e0242efb010ad3c7e83",
  "dataset_hash": "1f85b450a7e6ffc15caee08a0250c5b4fab14cc4a7f373316cd48de649ce28bd",
  "metrics": {
    "coverage": 6,
    "total": 76,
    "human_spearman": 0.3928,
    "human_high_low_auc": 0.8,
    "controlled_success": 0,
    "controlled_count": 0,
    "gen8_quality_ge4": 0,
    "human_low_quality_ge4": 1,
    "group_quality_means": {
      "human_calibration": 2.29
    },
    "order_consistency": null
  },
  "checks": {
    "complete": false,
    "human_rank_alignment": false,
    "human_high_low_separation": false,
    "controlled_degradation": false,
    "gen8_not_inflated": true,
    "human_low_not_inflated": true,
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
      "case_id": "J001",
      "title": "本站不发车",
      "human_score": 2,
      "judge_score": 4.35,
      "difference": 2.35,
      "human_note": "",
      "judge_notes": "[substance] 此诗以简洁的四行完成了一个完整而可辨认的认知翻转：无车可发的站台上，长椅本身就是最准时的车，坐下即到站，起身即空班。它没有诉诸廉价温暖或拟人职场戏，也没有抽象说教，而是用可逆的坐/起身关系让静止物参与公共交通逻辑，重新揭示了候车中的“停留”意义。 | [craft] 作品以短小悖论刷新公交站台经验，不靠抒情而靠语言逻辑形成张力，具有克制且清晰的机智。"
    }
  ],
  "same_sample_baselines": {
    "all_cases_n": 6,
    "previous_panel_v2_spearman": 0.6547,
    "new_quality_spearman": 0.3928,
    "ai_cases_n": 5,
    "previous_panel_v2_ai_spearman": null,
    "previous_style_ai_spearman": null,
    "new_quality_ai_spearman": null,
    "note": "同一批人工偏好标签上的校准比较；旧版风格综合分与新版质量分定义不同，不是独立样本外结论。"
  }
}

```



## 逐首证据


### J001《本站不发车》

组别：human_calibration；人工旧评分：2；新版质量：4.35/5

长椅是站台最准时的车
不烧油 专收重量
谁坐下谁就到站
起身时它又空出一班

[substance] 此诗以简洁的四行完成了一个完整而可辨认的认知翻转：无车可发的站台上，长椅本身就是最准时的车，坐下即到站，起身即空班。它没有诉诸廉价温暖或拟人职场戏，也没有抽象说教，而是用可逆的坐/起身关系让静止物参与公共交通逻辑，重新揭示了候车中的“停留”意义。 | [craft] 作品以短小悖论刷新公交站台经验，不靠抒情而靠语言逻辑形成张力，具有克制且清晰的机智。


### J002《缝里那一点绿》

组别：human_calibration；人工旧评分：2；新版质量：1.325/5

窗台裂开一道细缝
昨夜里钻出一粒新芽
小得连风都懒得数它
可它把整条缝
顶成了一扇窗

[substance] 全诗以窗台细缝中的新芽为中心，表达了希望破土而出的常见主题，语言流畅但核心转化“把缝顶成窗”正是红线二列举的廉价温柔，缺少具体、可辨认的新认识或真实情感动作，因此判断为低分。 | [craft] 本诗是干净的小型寓言，围绕裂缝、新芽、窗的常见组合展开。它不啰嗦、不说教，但核心转折过于熟悉，缺少大胆的动作或新认知，落入温和的日常抒情范围，因此各项分数不超过2.25。


### J003《纸上下雨》

组别：human_calibration；人工旧评分：5；新版质量：4.125/5

写诗的人手执闪电
诗是雷阵雨
写作就是在纸上下雨

[substance] 短诗直白却完整，以大气象（手执闪电）压缩到纸面降雨，体现出写作的爆发力，没有模糊或鸡汤痕迹。 | [craft] 短诗以直接宣言完成一次写作观的气象化改写，干净有力，无拖泥带水的抒情；局部“闪电”意象不算全新，但因三行整体关系而获得足够诗核，未落入反鸡汤稽查线。


### J004《空衣架守则》

组别：human_calibration；人工旧评分：2；新版质量：1.7632/5

窗边的空衣架被风敲了两下
它说这不叫空
叫给风留了把椅子
我跟着张开肩膀
晾一整个下午的光

[substance] 全诗主导构思是给风留椅子的拟人小把戏，命中红线一；诗末‘我’跟着张开肩膀只是模仿，未能把空衣架的空提升为可感的存在关系，也未能回应思念主题。 | [craft] 五句短诗以空衣架为核心，通过拟人重新定义“空”，并让叙述者模仿同一姿态，结构完整、语言干净。优点是不落熟词，结尾有形象感和身体参与；风险是拟人设定稍显轻巧，更像机智小诗而非深刻洞察。整体属于中档偏上。


### J005《空夹子》

组别：human_calibration；人工旧评分：2；新版质量：1.0875/5

晾衣绳晃了一下
那只空夹子咬住风
又松开
像替谁试了试
今天的天气

[substance] 这首诗读起来顺、意象小，但核心构思是典型的琐碎拟人：空夹子被赋予咬风和试天气的动作，没有形成对思念、缺席或人的新认识。结尾的“替谁”留下悬念，却不是有穿透力的开放，而是接近低分样例 A02 的空衣架式俏皮。 | [craft] 待评诗更接近低分例空衣架守则：语言干净、有局部拟人动作，但空夹子试天气的关系没有为思念提供准确内容，读完仍不知情感指向；低于高分例子的强动作或直接判断。


### J006《本站最老的候车员》

组别：human_calibration；人工旧评分：2；新版质量：1.087275/5

那片阴影是本站最老的候车员
日头挪一寸，它挪一寸

我们盯路线图，它盯我们的鞋底

车来了又走，它从不上车
它把每双鞋底晒暖

[substance] 全诗主导构思是把阴影拟为候车员，属于琐碎拟人/角色戏仿，触发红线一。 | [craft] 待评诗把公交站台的阴影拟作候车员，角色清晰但停在轻微照顾与温暖收束，没有产生可辨认的新关系或强想象，接近参考中的低分温和小品而非高分转换式作品。