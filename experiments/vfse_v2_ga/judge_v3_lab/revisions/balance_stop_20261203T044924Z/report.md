# 新版评委实测报告



此报告不代表人工验收通过。



```json

{
  "rubric_hash": "31807f51d0d17c7a06086a1f36e62e9e29b34d18b015a8fc88eaf1d869786b47",
  "judge_signature": "56db147c24f44877fcb8de538758263a63db0ebbf57027e6841a8b855ab6d638",
  "dataset_hash": "1f85b450a7e6ffc15caee08a0250c5b4fab14cc4a7f373316cd48de649ce28bd",
  "metrics": {
    "coverage": 0,
    "total": 76,
    "human_spearman": null,
    "human_high_low_auc": null,
    "controlled_success": 0,
    "controlled_count": 0,
    "gen8_quality_ge4": 0,
    "human_low_quality_ge4": 0,
    "group_quality_means": {},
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
  "old_label_disagreements": [],
  "same_sample_baselines": {
    "all_cases_n": 0,
    "previous_panel_v2_spearman": null,
    "new_quality_spearman": null,
    "ai_cases_n": 0,
    "previous_panel_v2_ai_spearman": null,
    "previous_style_ai_spearman": null,
    "new_quality_ai_spearman": null,
    "note": "同一批人工偏好标签上的校准比较；旧版风格综合分与新版质量分定义不同，不是独立样本外结论。"
  }
}

```



## 逐首证据