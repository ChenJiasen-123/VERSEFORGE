# 人类盲测对齐与评审校准报告

- 已完成单首盲评：24 / 24 首
- 已完成两两盲选：10 / 10 组
- 人类盲辨真人 vs AI 准确率：0.4
- 人类 vs Codex 专家团成对一致率：3/4
- 人类 vs 旧体系成对一致率：3/3

## 各组作品人类均分

| 来源分组 | 样本数 | 人类均分 (1—5) |
|---|---:|---:|
| Human_Corpus | 6 | 4.33 |
| gen4_C | 2 | 2.00 |
| gen5_C | 2 | 2.50 |
| gen6_A | 4 | 2.00 |
| gen6_B | 4 | 2.00 |
| gen6_C | 6 | 2.50 |

## 各自动评审信号与人类评分的 Spearman 相关性

| 指标 | 样本数 | Spearman ρ |
|---|---:|---:|
| `old_det_score` | 24 | -0.0867 |
| `old_style_score` | 18 | 0.0078 |
| `old_judge_style_score` | 18 | 0.1488 |
| `compressed_det_9core` | 24 | 0.3583 |
| `codex_panel_score` | 24 | -0.1283 |
| `codex_surprise_density` | 24 | -0.1076 |
| `codex_conceit_leap` | 24 | -0.0757 |
| `codex_human_authenticity` | 24 | -0.164 |
| `codex_compression_rhythm` | 24 | -0.1375 |

## 基于本次人类评分反推的专家维度建议权重（L2 Ridge）

| 维度 | 有向系数 | 归一化权重 |
|---|---:|---:|
| `conceit_leap` | +0.0034 | 0.93% |
| `surprise_density` | -0.1344 | 36.94% |
| `human_vs_ai_authenticity` | -0.0253 | 6.95% |
| `compression_rhythm` | -0.0597 | 16.41% |
| `warmth_vitality` | -0.1163 | 31.98% |
| `ai_slop_risk` | -0.0247 | 6.79% |
