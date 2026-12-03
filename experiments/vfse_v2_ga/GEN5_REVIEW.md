# VFSE-V2 演化实时进度与人工检验文档

## 1. 运行元数据与当前指标配置

- **运行 ID (`run_id`)**：`vfse-v2-gen5-progression-expand`
- **模式 (`mode`) / 状态 (`status`)**：`live` / `completed`
- **更新时间（本地）**：`2026-12-02 15:07:56 +0800`
- **更新时间（UTC）**：`2026-12-02T07:07:56.632637+00:00`
- **当前阶段 (`stage`)**：已完成至第 1/1 代（状态：completed）
- **演化代数**：`1 / 1`
- **当前轮换活跃题目 (`active_topic_ids`)**：`opt-01, opt-02, opt-06, opt-07, opt-08`
- **模型配置**：生成 `deepseek-flash` / 评审 `deepseek-chat`（前置扩写：`expand_v1`）
- **API 调用**：`218 / 1200`（缓存命中 `70` 次）
- **Token 消耗**：`895,014 / 15,000,000`
- **当前评审 Rubric / 特征 Schema**：`vfse-v2-poetry-zh-v5` / `vfse-v2-poetry-style-v7`
- **当前风格维度权重 (`style_dimension_weights`)**：`whimsical_twist=0.21, epigrammatic_core=0.18, everyday_leap=0.13, progression=0.11, compression_lineation=0.11, lexical_lightness=0.07, closure_resonance=0.07, emotional_warmth=0.05, syntax_equation=0.04, metapoetic_imagery=0.03`

## 2. 逐代演化轨迹（Gen 0 / 1 / 2 ...）

| 代 | 领先候选 | 合格率 | 合格风格分 | 综合适应度 | 池均值 | 连续未提升 |
|---:|---|---:|---:|---:|---:|---:|
| 0 | `g00-s01-960495c5` | 1.00 | 71.81 | 72.27 | 69.78 | 0 |
| 1 | `g01-m00-c218cd63` | 1.00 | 72.91 | 73.17 | 69.60 | 1 |

## 3. 实时种群与进行中子代排行榜

### 当前父代 / 活跃种群

| 排名 | 候选 ID | 代/来源(算子) | 生态位(QDAIF) | 父代 | 合格率 | 合格风格分 | 确定性分 | LLM 评审 | 推进感 | 情感温度 | 跨题罚分 | 适应度 | 字数 | 筛选去向 |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `g01-m00-c218cd63` | `g1/mutation(compress_light_syntax)` | `low_luminous|medium_short` | `g00-s00-6437002e` | 1.00 | 72.91 | 68.81 | 78.03 | 3.95 | 3.95 | 1.25(verbose_narrative_sprawl) | 73.17 | 445 | `selected_by_rank` |
| 2 | `g00-s01-960495c5` | `g0/seed` | `high_luminous|medium_short` | `—` | 1.00 | 71.81 | 66.76 | 76.37 | 3.90 | 3.90 | 0.53(verbose_narrative_sprawl) | 72.27 | 258 | `selected_by_pareto_frontier` |
| 3 | `g00-s00-6437002e` | `g0/seed` | `low_luminous|medium_short` | `—` | 1.00 | 71.90 | 66.97 | 81.64 | 4.25 | 4.15 | 3.58(verbose_narrative_sprawl) | 72.45 | 358 | `selected_by_rank` |
| 4 | `g01-d01-cf58143c` | `g1/mutation_dropout(clause_dropout)` | `low_luminous|medium_short` | `g00-s01-960495c5` | 1.00 | 71.58 | 66.80 | 78.23 | 4.00 | 4.00 | 1.85(verbose_narrative_sprawl) | 72.24 | 266 | `selected_by_rank` |

## 4. 当前领先 Style Prompt

- 领先候选：`g01-m00-c218cd63`（来源 `mutation`，第 `1` 代，445 字）

```text
总纲：写一首极简、机智、带点天真无厘头的现代自由短诗——现代自由诗不押韵，不为凑尾韵牺牲措辞鲜活，也不写成顺口溜。开篇直接，少铺陈，单节收紧，一击即中。

1. 极度压缩：一首只留一个核心奇想，再加一次同轴升级；删掉环境交代、过渡连词、第二个场景，以及“我发问—物回答”的对话回合；写完不补解释性尾句。

2. 起跳式样放开：可从动作、条件、场景、感官错位、直接判断或一句干脆命名切入；不必每首都套“X是Y”定义公式，也别把任何题目一律写成对词语、句子、标点的自指。

3. 沿同一条推进：后半句要在同一奇想上加码到不可逆——尺度更大、代价更高、逻辑更荒谬；宁可一条道走到黑，不要水平并列或换轨铺排，也不用“像/如同”做明喻拐杖。

4. 断行承担停顿：行末一律不加标点（句号、问号、感叹号都不加），行内尽量不用逗号，严禁让长句靠逗号切成散文分行。

5. 轻巧收束：末笔要松弛、有回甘，可以机智自嘲但不要苦涩；不硬凑光、星、灯、暖色一类收尾，也不留在被拒、无人回应、阴沉终局这类冷闭环上。
```

## 5. 实时生成样诗与逐首诊断

### 当前领先候选：`g01-m00-c218cd63`（合格率 1.00，合格风格分 72.91，适应度 73.17）

#### 1) 《按到最底层》（题目：电梯，rep 0）
- 诊断（合格）：det=`75.67` ｜ judge=`77.05` ｜ progression=`3.75` ｜ emotional_warmth=`3.75` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
我朝井道深处喊了一声
钢索松了半寸 就当它答应
楼层一块块立成路标
最底下那块是倒扣的天
我踩着一朵云把井盖合上
```

#### 2) 《楔子》（题目：旧书签，rep 0）
- 诊断（合格）：det=`65.96` ｜ judge=`79.05` ｜ progression=`4.00` ｜ emotional_warmth=`4.00` ｜ literary_quality=`4.00/5 (80.00)` ｜ anti_slop_flags=`missing_metaphor_leap(no_copula_simile_or_twist)`
```text
书签卡在将翻未翻的那页
一小块时间被谁楔了进去

捏住它往外一抽
整条朝代都哗啦滑下来
我赶紧按回去
假装这页我还没读完
```

#### 3) 《迟到三分钟》（题目：迟到三分钟，rep 0）
- 诊断（合格）：det=`66.69` ｜ judge=`72.45` ｜ progression=`3.75` ｜ emotional_warmth=`3.75` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
钟偷停了三分钟
裂缝向上长成银河的支流
向下落进刚翻的土

我伸手接那口没响的钟声
接到三粒沙
其中一粒还在犹豫要不要迟到
```

#### 4) 《自动售货机》（题目：自动售货机，rep 0）
- 诊断（合格）：det=`69.00` ｜ judge=`76.45` ｜ progression=`3.75` ｜ emotional_warmth=`4.00` ｜ literary_quality=`3.75/5 (75.00)` ｜ anti_slop_flags=`无`
```text
投币口咕咚一声
把我的硬币咽成体内的小太阳

货架深处大概养着一排不睡的星
谁也没贴价

我俯身问哪罐是夜
它找我一枚还在打呼的硬币
```

#### 5) 《晒干的橘子皮》（题目：晒干的橘子皮，rep 0）
- 诊断（合格）：det=`66.73` ｜ judge=`85.15` ｜ progression=`4.50` ｜ emotional_warmth=`4.25` ｜ literary_quality=`4.25/5 (85.00)` ｜ anti_slop_flags=`long_line_prose_drift(long_rate=0.17)、telegraph_mid_line_spacing(rate=0.50)`
```text
我把你按在掌心里审
你蜷得太薄 漏过去年的太阳
晒场的烈日排到天边
一辈一辈地晒 也没晒出第二颗橘子
我只好把你丢进杯子
你这才松口 说了个酸
```
