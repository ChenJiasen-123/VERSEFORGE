# VFSE-V2 演化实时进度与人工检验文档

## 1. 运行元数据与当前指标配置

- **运行 ID (`run_id`)**：`vfse-v2-gen7-human-aligned`
- **模式 (`mode`) / 状态 (`status`)**：`live` / `completed`
- **更新时间（本地）**：`2026-12-02 21:27:36 +0800`
- **更新时间（UTC）**：`2026-12-02T13:27:36.459248+00:00`
- **当前阶段 (`stage`)**：已完成至第 1/1 代（状态：completed）
- **演化代数**：`1 / 1`
- **当前轮换活跃题目 (`active_topic_ids`)**：`opt-01, opt-02, opt-06, opt-07, opt-08`
- **模型配置**：生成 `deepseek-flash` / 评审 `deepseek-chat`（前置扩写：`vfse_v2_expand`）
- **API 调用**：`286 / 1200`（缓存命中 `70` 次）
- **Token 消耗**：`791,005 / 15,000,000`
- **当前评审 Rubric / 特征 Schema**：`vfse-v2-poetry-zh-v7` / `vfse-v2-poetry-style-v8`
- **当前风格维度权重 (`style_dimension_weights`)**：`original_macro_insight=0.45, audacious_vividness=0.30, anti_cliche_clarity=0.25`

## 2. 逐代演化轨迹（Gen 0 / 1 / 2 ...）

| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |
|---:|---|---:|---:|---:|---:|---:|
| 0 | `g00-s03-8901a360` | 1.00 | 75.06 | 74.37 | 66.13 | 0 |
| 1 | `g00-s03-8901a360` | 1.00 | 75.06 | 74.37 | 64.62 | 0 |

## 3. 实时种群与进行中子代排行榜

### 当前父代 / 活跃种群

| 排名 | 候选 ID | 代/来源(算子) | 生态位(QDAIF) | 父代 | 合格率 | 合格风格分 | 确定性分 | LLM 评审 | 推进感 | 情感温度 | 跨题罚分 | 适应度 | 字数 | 筛选去向 |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `g00-s03-8901a360` | `g0/seed` | `low_luminous|medium_short` | `—` | 1.00 | 75.06 | 69.97 | 77.80 | — | — | 0.00 | 74.37 | 330 | `selected_by_rank` |
| 2 | `g00-s00-23d2c93b` | `g0/seed` | `low_luminous|medium_short` | `—` | 1.00 | 69.25 | 68.25 | 69.80 | — | — | 0.00 | 68.85 | 303 | `selected_by_rank` |
| 3 | `g01-r03-28a3a139` | `g1/mutation_reframe(disruptive_reframe)` | `low_luminous|medium_short` | `g00-s01-a398714e` | 1.00 | 68.69 | 59.78 | 75.30 | — | — | 1.18(verbose_narrative_sprawl) | 69.23 | 322 | `selected_by_pareto_frontier` |
| 4 | `g01-z00-69104524` | `g1/immigrant(zero_order_immigrant)` | `high_luminous|medium_short` | `—` | 1.00 | 60.56 | 63.20 | 62.22 | — | — | 2.00(luminous_ending_monotony,verbose_narrative_sprawl) | 59.15 | 440 | `selected_by_behavioral_niche` |

## 4. 当前领先 Style Prompt

- 领先候选：`g00-s03-8901a360`（来源 `seed`，第 `0` 代，330 字）

```text
写一首既简洁清澈、又能以小见大直击人心的现代自由短诗，不要押韵。
1. 表面与本质的翻转：抓住事物“表面上看”与“实际上”或“过去与此刻”的反差，一步掀开日常表皮，露出它背后辽阔的自然秩序或生命真相，做到一秒看懂又拍案叫绝。
2. 思想清晰而不干瘪：允许正面表达“我、我们、时间、生活、记忆”等本质命题，但必须附着在新鲜具体的物象或动作上，避免空喊口号与文艺青年感伤腔。
3. 踢出伪趣味杂音：不依靠生硬拟人卖萌、不依靠“像……”陈旧明喻，也不靠刻意省略主语来制造高级神秘感。
4. 推进到不可逆的高点：后半段必须沿同一思路在规模或情感能量上彻底抬升一级，让结尾把整首诗一次拎起来，而非平缓滑回原点。
5. 节奏干脆明亮：词句短促有力，标点克制，行末不加句号。
```

## 5. 实时生成样诗与逐首诊断

### 当前领先候选：`g00-s03-8901a360`（合格率 1.00，合格风格分 75.06，适应度 74.37）

#### 1) 《天台菜园》（题目：天台菜园，rep 0）
- 诊断（合格）：det=`66.52` ｜ judge=`81.02` ｜ insight=`4.00` ｜ vivid=`3.75` ｜ anti_cliche=`4.50` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`missing_metaphor_leap(no_copula_simile_or_twist)`
```text
雨水落进泡沫箱
不会往下渗
它顺着叶脉向上爬

我俯身为它浇水
整栋楼的裂缝都在夜里
把根须举向天空
```

#### 2) 《末班车后》（题目：孤独，rep 0）
- 诊断（合格）：det=`68.53` ｜ judge=`74.39` ｜ insight=`4.00` ｜ vivid=`3.25` ｜ anti_cliche=`3.75` ｜ literary_quality=`3.50/5 (70.00)` ｜ anti_slop_flags=`无`
```text
空下的双人座不等人
一个人的呼吸铺开整排夜色
城市在窗外退潮

玻璃上我的脸和灯火各占一半
孤独是那道清楚的边
```

#### 3) 《顶》（题目：生命，rep 0）
- 诊断（合格）：det=`84.34` ｜ judge=`81.25` ｜ insight=`4.00` ｜ vivid=`4.00` ｜ anti_cliche=`4.25` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`无`
```text
湿土裂开一道细缝
很轻的一声

不是我听见的
是整片原野在下面
把天空往上顶
```

#### 4) 《电梯》（题目：电梯，rep 0）
- 诊断（合格）：det=`70.95` ｜ judge=`77.25` ｜ insight=`3.75` ｜ vivid=`3.50` ｜ anti_cliche=`4.50` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
门合上时脚下一轻
十几个人同时离开地面
铁盒上升
把地面从每双脚底收走

门开
我们各自落成自己的楼层
```

#### 5) 《正午漏了一滴水》（题目：时间，rep 0）
- 诊断（合格）：det=`59.49` ｜ judge=`75.10` ｜ insight=`4.50` ｜ vivid=`3.00` ｜ anti_cliche=`3.25` ｜ literary_quality=`3.25/5 (65.00)` ｜ anti_slop_flags=`missing_metaphor_leap(no_copula_simile_or_twist)`
```text
晾衣绳上那滴水松开手
钟表少了一格
盆底多出一寸日影
我们俯身喝水
喉咙里涨起潮汐
呼吸里跑过一条不可逆的河
```
