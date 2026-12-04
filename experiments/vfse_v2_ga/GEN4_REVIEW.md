# VFSE-V2 演化实时进度与人工检验文档

## 1. 运行元数据与当前指标配置

- **运行 ID (`run_id`)**：`vfse-v2-gen4-wit`
- **模式 (`mode`) / 状态 (`status`)**：`live` / `completed`
- **更新时间（本地）**：`2026-12-02 14:09:09 +0800`
- **更新时间（UTC）**：`2026-12-02T06:09:09.337415+00:00`
- **当前阶段 (`stage`)**：已完成至第 2/2 代（状态：completed）
- **演化代数**：`2 / 2`
- **当前轮换活跃题目 (`active_topic_ids`)**：`opt-01, opt-02, opt-09, opt-10, opt-11`
- **模型配置**：生成 `deepseek-flash` / 评审 `deepseek-chat`
- **API 调用**：`312 / 1200`（缓存命中 `5` 次）
- **Token 消耗**：`1,209,748 / 15,000,000`
- **当前评审 Rubric / 特征 Schema**：`vfse-v2-poetry-zh-v4` / `vfse-v2-poetry-style-v6`
- **当前风格维度权重 (`style_dimension_weights`)**：`whimsical_twist=0.24, epigrammatic_core=0.20, everyday_leap=0.14, compression_lineation=0.12, lexical_lightness=0.08, closure_resonance=0.08, emotional_warmth=0.06, syntax_equation=0.05, metapoetic_imagery=0.03`

## 2. 逐代演化轨迹（Gen 0 / 1 / 2 ...）

| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |
|---:|---|---:|---:|---:|---:|---:|
| 0 | `g00-s01-4418e749` | 1.00 | 76.51 | 76.20 | 69.59 | 0 |
| 1 | `g00-s01-4418e749` | 1.00 | 76.51 | 76.20 | 68.67 | 1 |
| 2 | `g00-s00-6437002e` | 1.00 | 76.58 | 76.60 | 71.82 | 2 |

## 3. 实时种群与进行中子代排行榜

### 当前父代 / 活跃种群

| 排名 | 候选 ID | 代/来源(算子) | 生态位(QDAIF) | 父代 | 合格率 | 合格风格分 | 确定性分 | LLM 评审 | 情感温度 | 跨题罚分 | 适应度 | 字数 | 筛选去向 |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `g00-s00-6437002e` | `g0/seed` | `low_luminous|medium_short` | `—` | 1.00 | 76.58 | 70.41 | 81.55 | 4.15 | 0.29(verbose_narrative_sprawl) | 76.60 | 358 | `selected_by_rank` |
| 2 | `g02-d00-960495c5` | `g2/mutation_dropout(clause_dropout)` | `low_luminous|ultra_short` | `g00-s00-6437002e` | 1.00 | 76.22 | 73.96 | 77.85 | 4.10 | 0.00 | 75.77 | 258 | `selected_by_rank` |
| 3 | `g02-r02-e2b8404a` | `g2/mutation_reframe(disruptive_reframe)` | `low_luminous|medium_short` | `g01-d01-3ac0b418` | 1.00 | 75.07 | 70.29 | 78.52 | 4.10 | 0.00 | 75.10 | 259 | `selected_by_pareto_frontier` |
| 4 | `g02-z00-f52b5a6d` | `g2/immigrant(zero_order_immigrant)` | `high_luminous|medium_short` | `—` | 1.00 | 61.20 | 62.24 | 71.48 | 3.75 | 6.40(verbose_narrative_sprawl,simile_cross_topic_overuse) | 61.36 | 396 | `selected_by_behavioral_niche` |

## 4. 当前领先 Style Prompt

- 领先候选：`g00-s00-6437002e`（来源 `seed`，第 `0` 代，358 字）

```text
总纲：写一首极简、好笑又带点天真神气的现代自由短诗——不要押韵，不写慢吞吞的文艺腔场景铺陈，直接用一个大胆的反常识脑洞一击即中。

1. 短悍凝练：在题目允许的篇幅里尽量短小紧凑、一气呵成，单节即完，不铺设前后景或第二场景，废话一句不留。

2. 大胆脑洞：从题目里的具体小东西或日常窘境起跳，用一本正经的荒诞逻辑把它瞬间拆解、夸大尺度或重新命名（如“A是B”“表面上看…实际上…”），让人读完嘴角上扬；尽量不用“像/如同”拖成平庸明喻。

3. 现代口语：措辞直白清澈、略带俏皮锐气，无需尾韵也不凑顺口溜；避开“余温、沉默、各自变轻”类装深沉的文艺套话。

4. 断行与收束：行末不用句号，行内可用逗号停顿；结尾在最出奇、最有反转余味或机智自嘲的一笔干脆停住，不硬凑光、星、暖色等固定套路，也不说教或写死灰冷闭环。
```

## 5. 实时生成样诗与逐首诊断

### 当前领先候选：`g00-s00-6437002e`（合格率 1.00，合格风格分 76.58，适应度 76.60）

#### 1) 《电梯的自我介绍》（题目：电梯，rep 0）
- 诊断（合格）：det=`83.31` ｜ judge=`84.05` ｜ emotional_warmth=`4.00` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`无`
```text
我不是在上升
我是在把整栋楼向下摁
好在每次只成功一层
门一开，谁都以为到了
```

#### 2) 《旧书签》（题目：旧书签，rep 0）
- 诊断（合格）：det=`65.55` ｜ judge=`79.85` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`long_line_prose_drift(long_rate=0.25)`
```text
它卡在第47页，自称书的门牙
每个翻页的人都在它面前犹豫一下
实际上它是一张过期的请假条
替这本书申请：今天先看到这儿
```

#### 3) 《换班》（题目：失眠数羊，rep 0）
- 诊断（合格）：det=`67.27` ｜ judge=`86.45` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.25/5 (85.00)` ｜ anti_slop_flags=`long_line_prose_drift(long_rate=0.17)`
```text
数到第七只，它回头
说，换班了
现在轮到羊数人
它们一只一只数我，数到第二只
就集体睡着
我卡在数目缝里，成了没被数完的那个
```

#### 4) 《会议纪要》（题目：头发打结，rep 0）
- 诊断（合格）：det=`74.91` ｜ judge=`79.50` ｜ emotional_warmth=`4.00` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
表面上是头发打结
实际上是它们连夜开会
全票通过集体辞职
但谁也没找到出口
```

#### 5) 《绿萝的野心》（题目：窗台上的绿萝，rep 0）
- 诊断（合格）：det=`60.99` ｜ judge=`77.90` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`无`
```text
窗台上那盆绿萝
表面看是植物，实际上在偷偷做室内设计
它把藤蔓伸进插座
宣布这面墙归它了
我拔掉插头
它假装什么也没发生
第二天，灯泡里长出一片新叶
还亮着
```
