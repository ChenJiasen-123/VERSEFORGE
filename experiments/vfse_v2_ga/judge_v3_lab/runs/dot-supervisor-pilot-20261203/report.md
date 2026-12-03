# 新版评委实测报告



此报告不代表人工验收通过。



```json

{
  "rubric_hash": "31807f51d0d17c7a06086a1f36e62e9e29b34d18b015a8fc88eaf1d869786b47",
  "judge_signature": "dc6dbacd5b0b52c890bf82ce5a3630ee77a9c671c4e5c95104306805187a0950",
  "dataset_hash": "1f85b450a7e6ffc15caee08a0250c5b4fab14cc4a7f373316cd48de649ce28bd",
  "metrics": {
    "coverage": 5,
    "total": 76,
    "human_spearman": null,
    "human_high_low_auc": null,
    "controlled_success": 0,
    "controlled_count": 0,
    "gen8_quality_ge4": 4,
    "human_low_quality_ge4": 0,
    "group_quality_means": {
      "human_calibration": 1.2,
      "gen8_diagnostic": 4.316
    },
    "order_consistency": null
  },
  "checks": {
    "complete": false,
    "human_rank_alignment": false,
    "human_high_low_separation": false,
    "controlled_degradation": false,
    "gen8_not_inflated": false,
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
  "old_label_disagreements": [],
  "same_sample_baselines": {
    "all_cases_n": 1,
    "previous_panel_v2_spearman": null,
    "new_quality_spearman": null,
    "ai_cases_n": 1,
    "previous_panel_v2_ai_spearman": null,
    "previous_style_ai_spearman": null,
    "new_quality_ai_spearman": null,
    "note": "同一批人工偏好标签上的校准比较；旧版风格综合分与新版质量分定义不同，不是独立样本外结论。"
  }
}

```



## 逐首证据


### J007《半块橡皮》

组别：human_calibration；人工旧评分：1；新版质量：1.2/5

半块橡皮躺在桌缝里
像一小块被咬过的月亮
它短了一截
却还把错字擦得发亮
我捏着它想了想
缺口不是失去
是它替我记住的那些弯路

[substance] 作品紧扣主题、篇幅合规，但核心感悟落入陈腐正能量模式，结尾直接说教，缺少真正的生命洞见或情感穿透，故判定触犯红线二，诗核分与原创性均低。 | [craft] 该诗把半块橡皮比作被咬过的月亮，有一点可读性，但之后迅速落入“缺口不是失去，是记住弯路”的鸡汤式总结，缺乏胆气，且有红线熟词。整体温和有余，冲击不足。


### J055《晾衣绳》

组别：gen8_diagnostic；人工旧评分：无；新版质量：4.7125/5

白衬衫在绳上鼓成一只热气球
两只空袖子替我抱了抱风
想念原来不是朝远处喊话
是抖开这一整片晴空
让那边的人也透一口气 顺手把太阳晾得更高

[substance] 诗以晾衣绳上的白衬衫为核心意象，将思念转化为抖开晴空、让远方之人透气的生命动作，洞见清爽开阔，无琐碎拟人或鸡汤感。 | [craft] 一首以晾衣绳为核心意象的短诗，把思念转化为让远方透气的动作，想象大胆、推进清楚，结尾将太阳晾高尤其出彩，兼具画面胆气与情感深度。


### J056《香气先出发》

组别：gen8_diagnostic；人工旧评分：无；新版质量：4.0/5

我把橘皮晒在窗台，香气先出发
风追上来时，你那边亮了一格

别问远方要地址
光正把你一程一程送来
万物都是邮差，思念是满格的回声

[substance] 待评诗《香气先出发》以晒橘皮的香气触发思念的传递，通过风、光、万物等中介，最终落在“满格的回声”这一带现代感的比喻上，瞬间可懂且情感真切，无红线违规。 | [craft] 诗作以橘皮晒香为起点，通过气味、风、光的传递，最终将思念定义为满格回声，构思完整有新意，动作与隐喻链条清晰，避免了温和等待式日常抒情套路。


### J057《鼓风》

组别：gen8_diagnostic；人工旧评分：无；新版质量：4.375/5

床单在绳上使劲吸气
把自己撑成一只白气球
我伸手去捋平边角
它啪地甩我一脸好天气
我干脆把明天也晾上去

[substance] 小诗以具体生活动作承载希望，瞬间可懂且有鲜活惊喜，未犯两大红线。 | [craft] 该诗以晾床单这一极日常的动作切入，通过拟人、通感与结尾突然的尺度转换，把'希望'处理得具体、爽利、不诉诸抽象口号。全诗无熟词套路，语言干净，结尾有力，是一次成功的日常升维。


### J058《开窗以后》

组别：gen8_diagnostic；人工旧评分：无；新版质量：4.175/5

我推开窗，风先挤进来
带着草尖上还没晾干的凉
说希望，其实只是这件小事
可整片原野忽然跟着我跑起来

[substance] 简洁清晰，从动作到感受的转换自然有力，不触碰红线。 | [craft] 这首诗以开窗后的凉风和草尖细节起笔，最后一句把局部感受突然敞开为整片原野的奔跑，完成了由小到大的诗意跳跃。结尾统摄全诗，没有鸡汤熟词或琐碎谜语，气口爽朗，符合“大胆鲜活”的标尺，同时保持了干净的表达。