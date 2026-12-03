# VFSE-V2 演化实时进度与人工检验文档

## 1. 运行元数据与当前指标配置

- **运行 ID (`run_id`)**：`vfse-v2-gen6-dual-expand`
- **模式 (`mode`) / 状态 (`status`)**：`live` / `completed`
- **更新时间（本地）**：`2026-12-02 16:27:31 +0800`
- **更新时间（UTC）**：`2026-12-02T08:27:31.735921+00:00`
- **当前阶段 (`stage`)**：已完成至第 1/1 代（状态：completed）
- **演化代数**：`1 / 1`
- **当前轮换活跃题目 (`active_topic_ids`)**：`opt-01, opt-02, opt-06, opt-07, opt-08`
- **模型配置**：生成 `deepseek-flash` / 评审 `deepseek-chat`（前置扩写：`vfse_v2_expand`）
- **API 调用**：`221 / 1200`（缓存命中 `100` 次）
- **Token 消耗**：`892,816 / 15,000,000`
- **当前评审 Rubric / 特征 Schema**：`vfse-v2-poetry-zh-v6` / `vfse-v2-poetry-style-v7`
- **当前风格维度权重 (`style_dimension_weights`)**：`whimsical_twist=0.19, epigrammatic_core=0.18, everyday_leap=0.14, progression=0.11, compression_lineation=0.10, lexical_lightness=0.07, closure_resonance=0.07, emotional_warmth=0.08, syntax_equation=0.04, metapoetic_imagery=0.02`

## 2. 逐代演化轨迹（Gen 0 / 1 / 2 ...）

| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |
|---:|---|---:|---:|---:|---:|---:|
| 0 | `g00-s01-6437002e` | 1.00 | 75.87 | 75.86 | 73.76 | 0 |
| 1 | `g01-d01-23d2c93b` | 1.00 | 77.46 | 77.90 | 70.98 | 0 |

## 3. 实时种群与进行中子代排行榜

### 当前父代 / 活跃种群

| 排名 | 候选 ID | 代/来源(算子) | 生态位(QDAIF) | 父代 | 合格率 | 合格风格分 | 确定性分 | LLM 评审 | 推进感 | 情感温度 | 跨题罚分 | 适应度 | 字数 | 筛选去向 |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `g01-d01-23d2c93b` | `g1/mutation_dropout(clause_dropout)` | `low_luminous|medium_short` | `g00-s01-6437002e` | 1.00 | 77.46 | 70.76 | 82.31 | 4.00 | 4.15 | 0.00 | 77.90 | 303 | `selected_by_rank` |
| 2 | `g00-s01-6437002e` | `g0/seed` | `low_luminous|medium_short` | `—` | 1.00 | 75.87 | 72.31 | 79.64 | 4.00 | 4.20 | 0.70(verbose_narrative_sprawl) | 75.86 | 358 | `selected_by_pareto_frontier` |
| 3 | `g00-s02-960495c5` | `g0/seed` | `high_luminous|ultra_short` | `—` | 1.00 | 75.92 | 72.31 | 78.53 | 3.80 | 4.05 | 0.00 | 75.71 | 258 | `selected_by_rank` |
| 4 | `g01-z00-fd09e1eb` | `g1/immigrant(zero_order_immigrant)` | `high_luminous|medium_short` | `—` | 1.00 | 66.26 | 69.95 | 70.81 | 3.55 | 4.00 | 4.19(luminous_ending_monotony,verbose_narrative_sprawl,simile_cross_topic_overuse) | 65.88 | 432 | `selected_by_behavioral_niche` |

## 4. 当前领先 Style Prompt

- 领先候选：`g01-d01-23d2c93b`（来源 `mutation_dropout`，第 `1` 代，303 字）

```text
写一首极简、好笑又带点天真神气的现代自由短诗，不要押韵。
1. 短制一击：单核单转，围绕一个反常识判断或重新命名直推到底；砍掉连续动作链、第二场景和解释性收束，别写成口语微散文。
2. 日常起跳，纵向加码：从具体小物或日常窘境出发，沿同一奇想轴不断升级尺度或后果，不水平换喻，也不退回说明。
3. 硬判断优先：用可独立成立的压缩判断、命名或拟人变形完成翻转；少用“像/如同”，避免给抽象名词贴标签的说明性明喻。
4. 口语俏皮：措辞直白有锐气，避开文艺套话、段子化插入语和“原来/承认/我明白”式点题。
5. 断行与收尾：默认用断行制造停顿，标点克制；行末不落句号，末行停在物象、动作或反转词上，干脆停住。
```

## 5. 实时生成样诗与逐首诊断

### 当前领先候选：`g01-d01-23d2c93b`（合格率 1.00，合格风格分 77.46，适应度 77.90）

#### 1) 《天台菜园》（题目：天台菜园，rep 0）
- 诊断（合格）：det=`70.81` ｜ judge=`85.60` ｜ progression=`4.25` ｜ emotional_warmth=`4.50` ｜ literary_quality=`4.25/5 (85.00)` ｜ anti_slop_flags=`无`
```text
泡沫箱沿探出一排嫩芽
踮着脚，往楼下张望
它们管十八层叫自家院子
根须往下拧了两扣
整栋楼跟着发芽
```

#### 2) 《热饮柜值班》（题目：孤独，rep 0）
- 诊断（合格）：det=`77.67` ｜ judge=`80.95` ｜ progression=`3.75` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`无`
```text
便利店把孤独热着卖
我买下最烫的一罐
它朝我哈了口白气
在玻璃上替我签了到
```

#### 3) 《越狱》（题目：生命，rep 0）
- 诊断（合格）：det=`60.72` ｜ judge=`87.50` ｜ progression=`4.50` ｜ emotional_warmth=`4.50` ｜ literary_quality=`4.50/5 (90.00)` ｜ anti_slop_flags=`无`
```text
湿纸巾还盖着，像临时监狱
豆芽没敲门，直接顶出一个洞
它探出头，对窗台说：
我来借点光，顺便把天花板拆了
```

#### 4) 《楼的喉咙》（题目：电梯，rep 0）
- 诊断（合格）：det=`74.06` ｜ judge=`74.60` ｜ progression=`3.50` ｜ emotional_warmth=`3.25` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
电梯是楼的喉咙
把八个陌生人一口含住
没人喊救命
十七楼先咽下我
门缝里剩下的人朝我点头
咕咚，继续往上
```

#### 5) 《时间在窗台上搬光》（题目：时间，rep 0）
- 诊断（合格）：det=`70.57` ｜ judge=`82.89` ｜ progression=`4.00` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`missing_metaphor_leap(no_copula_simile_or_twist)`
```text
时间蹲在窗台搬光
一寸一寸往绿萝叶缝里码
它不催我

搬完今天这一格
顺手把我影子翻了个面
```
