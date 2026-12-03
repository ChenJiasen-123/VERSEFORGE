# VFSE-V2 RPE-GA 中文现代短诗逆向提示词实验报告

- 运行 ID：`vfse-v2-gen7-human-aligned`
- 模式：`live`
- 状态：`completed`
- 生成时间：2026-12-02T13:27:36.517386+00:00
- 实验名称：vfse-v2-rpe-ga-gen7

## 1. 运行设置

| 项目 | 值 |
|---|---|
| 参考诗数量 | 15 |
| 留出诗数量 | 12 |
| 种群规模 m | 4 |
| 最大演化轮数 k | 1 |
| 每代算子 | 变异 4 个 + 语义重组 1 个 |
| 优化题目数 | 12 |
| 独立测试题目数 | 4 |
| 每题基础生成次数 | 1 |
| 盲测每题重复次数 | 2 |
| 评审 rubric | vfse-v2-poetry-zh-v7 |
| 特征 schema | vfse-v2-poetry-style-v8 |
| 前置场景扩写 | vfse_v2_expand |
| 生成模型 | deepseek-flash |
| 评审模型 | deepseek-chat |
| API 调用上限 | 1200 |
| Token 上限 | 15000000 |

## 2. 参考语料与留出语料

语料文件：`C:\Users\Linza\Documents\workspace\VERSEFORGE\experiments\vfse_v2_ga\data\corpus.jsonl`；SHA-256：`98d8130b7055bea9a9c929328f67a57ac8ca6d9ab2999da3f83d42471fc36aa0`

### 参考集（仅用于搜索 Prompt）

| poem_id | 标题 | 汉字数 | 时期 | 文本哈希 |
|---|---|---|---|---|
| vfse2-p007 | 柠檬 | 21 | contemporary | a224483d4b11 |
| vfse2-p011 | 飞奔的尺子 | 32 | contemporary | 2149de6ab137 |
| vfse2-p014 | 月光 | 23 | contemporary | f5054f797cef |
| vfse2-p034 | 诗意的捕手 | 27 | contemporary | 1efa274202fb |
| vfse2-p039 | 造句 | 17 | contemporary | 6244003304f2 |
| vfse2-p040 | 暧昧 | 20 | contemporary | 88a3f4e7a995 |
| vfse2-p041 | 气泡水 | 24 | contemporary | 323157e6479e |
| vfse2-p042 | 思想是透明的苏打 | 39 | contemporary | 6004f34f8123 |
| vfse2-p052 | 碎片 | 62 | contemporary | 633956f84b95 |
| vfse2-p053 | 草地嬉戏 | 23 | contemporary | 9bf050705a3f |
| vfse2-p056 | 咖啡 | 18 | contemporary | 76b22890b798 |
| vfse2-p061 | 一见钟情 | 26 | contemporary | 1410ff2f9585 |
| vfse2-p064 | 忧伤工厂 | 24 | contemporary | b9da651c8fb7 |
| vfse2-p071 | 夜的眼睛 | 14 | contemporary | 860dbd83f3ab |
| vfse2-p081 | 噩梦 | 22 | contemporary | 82c62cadc991 |

### 留出集（仅用于最终独立测试）

| poem_id | 标题 | 汉字数 | 时期 | 文本哈希 |
|---|---|---|---|---|
| vfse2-p045 | 闪电 | 10 | contemporary | 1269cb369406 |
| vfse2-p049 | 时间之河 | 92 | contemporary | 9bc5c84e9fb0 |
| vfse2-p072 | 大地之诗 | 27 | contemporary | 0146cb4fd810 |
| vfse2-p073 | 包子 | 25 | contemporary | 324816217ff7 |
| vfse2-p074 | 痛风 | 18 | contemporary | d32390ca4dec |
| vfse2-p082 | 纸上下雨 | 22 | contemporary | fefa3a1495f2 |
| vfse2-p083 | 看海 | 11 | contemporary | f3022352812f |
| vfse2-p089 | 报答 | 32 | contemporary | 101c6e840ce3 |
| vfse2-p106 | 周游世界 | 84 | contemporary | 29b0646b2871 |
| vfse2-p134 | 雨季 | 28 | contemporary | 26ba6600534f |
| vfse2-p146 | 我不是我 | 31 | contemporary | 8adefa974dd8 |
| vfse2-p152 | 火种 | 68 | contemporary | 2d1f0f9b496e |

参考集内部平均风格相似度（确定性指标，仅作诊断）：35.81

## 3. 题目

### 优化题目

| id | 题目 | 体裁 | 行数上限 | 要求 |
|---|---|---|---|---|
| opt-01 | 天台菜园 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-02 | 孤独 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-03 | 一双袜子 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-04 | 爱情 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-05 | 旧书签 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-06 | 生命 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-07 | 电梯 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-08 | 时间 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-09 | 便利店微波炉 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-10 | 告别 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-11 | 晾衣绳 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| opt-12 | 成长 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |

### 独立测试题目

| id | 题目 | 体裁 | 行数上限 | 要求 |
|---|---|---|---|---|
| test-01 | 思念 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| test-02 | 希望 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| test-03 | 半块橡皮 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |
| test-04 | 公交站台 | modern | 12 | 2—12行，可不分节或分2—3节；每节1—8行；使用现代汉语；不得出现任何诗人姓名或笔名。 |

## 4. 每代适应度变化

| 代 | 领先候选 | 合格率 | 合格作品风格分 | 综合适应度 | 候选池均值 | 连续未提升 |
|---|---|---|---|---|---|---|
| 1 | g00-s03-8901a360 | 1.00 | 75.06 | 74.37 | 64.62 | 0 |

## 5. 当前种群与淘汰记录

| 排名 | 候选 | 父代 | 来源 | 合格率 | 合格风格分 | 适应度 | 文学质量 | 跨题罚分 | 入选 | 淘汰/入选原因 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | g00-s03-8901a360 | — | seed | 1.00 | 75.06 | 74.37 | 74.00 | 0.00 | 是 | selected_by_rank |
| 2 | g00-s00-23d2c93b | — | seed | 1.00 | 69.25 | 68.85 | 68.00 | 0.00 | 是 | selected_by_rank |
| 3 | g01-r03-28a3a139 | g00-s01-a398714e | mutation_reframe | 1.00 | 68.69 | 69.23 | 78.00 | — | 是 | selected_by_pareto_frontier |
| 4 | g00-s02-133b2b11 | — | seed | 1.00 | 65.91 | 65.46 | 73.00 | 6.40 | 否 | lower_fitness_than_survivors |
| 5 | g01-m00-6511ad7c | g00-s03-8901a360 | mutation | 1.00 | 65.02 | 64.69 | 69.00 | — | 否 | lower_fitness_than_survivors |
| 6 | g01-r02-bbea2bd5 | g00-s02-133b2b11 | mutation_reframe | 1.00 | 63.66 | 63.55 | 68.00 | — | 否 | lower_fitness_than_survivors |
| 7 | g01-z00-69104524 | — | immigrant | 1.00 | 60.56 | 59.15 | 56.00 | — | 是 | selected_by_behavioral_niche |
| 8 | g01-d01-143c6188 | g00-s00-23d2c93b | mutation_dropout | 0.80 | 68.80 | 63.10 | 75.00 | — | 否 | ineligible_constraints |
| 9 | g00-s01-a398714e | — | seed | 0.80 | 66.70 | 55.84 | 61.00 | 4.00 | 否 | ineligible_constraints |
| 10 | g01-x00-dfc99c34 | g00-s03-8901a360+g00-s00-23d2c93b | crossover | 0.60 | 71.67 | 61.94 | 67.50 | — | 否 | ineligible_constraints |

## 6. 当前/最优 Style Prompt

```text
写一首既简洁清澈、又能以小见大直击人心的现代自由短诗，不要押韵。
1. 表面与本质的翻转：抓住事物“表面上看”与“实际上”或“过去与此刻”的反差，一步掀开日常表皮，露出它背后辽阔的自然秩序或生命真相，做到一秒看懂又拍案叫绝。
2. 思想清晰而不干瘪：允许正面表达“我、我们、时间、生活、记忆”等本质命题，但必须附着在新鲜具体的物象或动作上，避免空喊口号与文艺青年感伤腔。
3. 踢出伪趣味杂音：不依靠生硬拟人卖萌、不依靠“像……”陈旧明喻，也不靠刻意省略主语来制造高级神秘感。
4. 推进到不可逆的高点：后半段必须沿同一思路在规模或情感能量上彻底抬升一级，让结尾把整首诗一次拎起来，而非平缓滑回原点。
5. 节奏干脆明亮：词句短促有力，标点克制，行末不加句号。
```

| 指标 | 值 |
|---|---|
| 候选 ID | g00-s03-8901a360 |
| 合格率 | 1.00 |
| 合格作品风格分 | 75.06 |
| 适应度 | 74.37 |
| 满足全部约束 | True |
| 风格相似度（全样本） | 75.06 |
| 其中确定性指标 | 69.97 |
| 其中 LLM 评审 | 77.80 |
| 文学质量 | 74.00 |
| 题意符合 | 4.90 |
| 原创性 | 4.05 |
| 跨题模板罚分（cross_topic_penalty） | 0.00 |
| 评价样本数 | 5 |
| 逐首适应度标准差 | 4.40 |
| Prompt 字数 | 330 |
| 长度惩罚 | 0.00 |
| 来源 | seed |
| 代 | 0 |
| 父代 | — |

> 跨题模板诊断：{"poem_count": 5, "metapoetic_topic_rate": 0.0, "copula_opening_rate": 0.0, "luminous_ending_rate": 0.2, "simile_topic_rate": 0.0, "petty_roleplay_hits": 0, "mean_han": 44.2, "median_lines": 6.0, "metapoetic_penalty": 0.0, "copula_opening_penalty": 0.0, "luminous_ending_penalty": 0.0, "length_sprawl_penalty": 0.0, "simile_topic_penalty": 0.0, "petty_roleplay_penalty": 0.0, "total_penalty": 0.0, "flags": []}

### 初始最优 Prompt 与当前最优 Prompt 的差异

初始最优与当前最优文本相同。

初始最优候选：`g00-s03-8901a360`（合格率 1.00，合格风格分 75.06，适应度 74.37）；当前最优候选：`g00-s03-8901a360`（合格率 1.00，合格风格分 75.06，适应度 74.37）。

### 最优候选的评审维度

| 维度 | 均分 | 不确定性计数 | 证据摘录 |
|---|---|---|---|
| 1秒可读大格局洞见 | 4.05/5 | {'medium': 1, 'low': 4} | 雨水落进泡沫箱 / 不会往下渗 / 它顺着叶脉向上爬；整栋楼的裂缝都在夜里 / 把根须举向天空 |
| 胆气鲜活画面 | 3.50/5 | {'medium': 2, 'low': 3} | 雨水落进泡沫箱 / 不会往下渗 / 它顺着叶脉向上爬；整栋楼的裂缝都在夜里 / 把根须举向天空 |
| 反鸡汤反谜语透彻度 | 4.05/5 | {'medium': 1, 'low': 4} | 泡沫箱、叶脉、裂缝、根须；没有余温、未说完的话、微光、天亮等熟词收束 |
| 文学质量 | 3.70/5 | {'medium': 4, 'low': 1} | 不会往下渗 / 它顺着叶脉向上爬；整栋楼的裂缝都在夜里 / 把根须举向天空 |
| 题意符合程度 | 4.90/5 | {'low': 5} | 泡沫箱；叶脉 |
| 原创性 | 4.05/5 | {'medium': 2, 'low': 3} | 雨水落进泡沫箱；它顺着叶脉向上爬 |

## 7. 演化子代记录（变异与语义重组）

| 代 | 子代 | 算子 | 父代 | 操作 | 合格率 | 合格风格 | 适应度 | 摘要 |
|---|---|---|---|---|---|---|---|---|
| 1 | g01-m00-6511ad7c | mutation | g00-s03-8901a360 | add、adjust、conflict_fix、replace | 1.00 | 65.02 | 64.69 | 本次变异把“以小见大”从空泛宏大收束改为压缩句法、具体小落点与不可逆语义翻转，并恢复少量新鲜短喻支点，同时强化微暖回甘与节奏控制。 |
| 1 | g01-d01-143c6188 | mutation_dropout | g00-s00-23d2c93b | delete、merge、relax | 0.80 | 68.80 | 63.10 | 删去末行具体落点与拟人变形出口等微操，合并重复的短制、明喻与俏皮条款，保留单核纵向加码和命名式硬判断，松开收尾与句法空间。 |
| 1 | g01-r02-bbea2bd5 | mutation_reframe | g00-s02-133b2b11 | delete、reframe、replace | 1.00 | 63.66 | 63.55 | 把短诗重构成一次沿单轴不断加码的日常奇想实验，以俏皮反转或戛然停住取代亮色抒情收束。 |
| 1 | g01-r03-28a3a139 | mutation_reframe | g00-s01-a398714e | delete、reframe、replace | 1.00 | 68.69 | 69.23 | 本次重构把诗从“小物向上突围的抒情推演”改造成“一本正经拆穿常识、沿同一荒谬轴逐级加码的极简短制”，用反常识后果替代说教收尾。 |
| 1 | g01-x00-dfc99c34 | crossover | g00-s03-8901a360+g00-s00-23d2c93b | crossover_a、crossover_b | 0.60 | 71.67 | 61.94 | 以 B 的单核单转与日常纵向加码为骨架，装入 A 的表面/本质翻转与不可逆抬升，并统一为口语锐气、行末无句号、收在物象或反转词上的轻盈收束。 |
| 1 | g01-z00-69104524 | immigrant | None | zero_order_reset | 1.00 | 60.56 | 59.15 | 从15首参考诗随机采样6首零阶重建新风格分支 |

> 注意：被淘汰的子代不在最终 `state.population` 中；完整父子代与变更记录见 `population/gen_*.json`、`mutations/*.json`。

## 8. 对照实验

| 组 | 说明 | 合格率 | 合格风格分 | 全样本风格分 | 文学质量 | 题意 | 原创性 | 格式通过率 | 复制率 | API 调用 | Token |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A | Baseline A：直接要求模仿目标诗人 | 0.88 | 59.94 | 59.34 | 51.88 | 4.62 | 3.25 | 1.00 | 0.00 | 32 | 71407 |
| B | Baseline B：阅读参考作品后一次性反推 Prompt | 0.88 | 63.87 | 64.28 | 60.62 | 4.66 | 3.56 | 1.00 | 0.00 | 25 | 66219 |
| C | Experimental C：RPE-GA 迭代优化 Prompt | 0.88 | 68.74 | 66.52 | 66.25 | 4.75 | 3.66 | 1.00 | 0.00 | 25 | 74999 |

| 组 | 合格数/评估数 | 合格率 | 合格作品平均风格分 |
|---|---|---|---|
| A | 7/8 | 0.88 | 59.94 |
| B | 7/8 | 0.88 | 63.87 |
| C | 7/8 | 0.88 | 68.74 |

按合格率、合格作品风格分排序：C > B > A

| 同题双方均合格 | 题数 | 配对样本 | C 胜/平/负（按题） | C 风格分平均差 | 逐题剔除后差值范围 |
|---|---|---|---|---|---|
| C vs A | 4 | 6 | 4/0/0 | 9.14 | [7.5204, 12.1374] |
| C vs B | 4 | 7 | 3/0/1 | 3.63 | [1.3308, 6.1301] |

全部已评分作品风格分（诊断）：C, B, A

C 组相对基线差值：

```json
{
  "C_minus_A": {
    "style_score": 7.1719,
    "literary_quality_score": 14.375,
    "topic_adherence": 0.125,
    "originality": 0.4062,
    "fitness": 9.5723
  },
  "C_minus_B": {
    "style_score": 2.235,
    "literary_quality_score": 5.625,
    "topic_adherence": 0.0938,
    "originality": 0.0937,
    "fitness": 3.4243
  }
}
```

公平性记录：

- same_test_topics: True
- same_reference_set: held_out
- same_generation_parameters_within_group: True
- judge_sees_prompt_or_group: False
- prompts_mutated_after_test: False
- note: A 组按题目生成模仿指令；B/C 使用固定 Prompt。三组均使用相同题目、参考集、生成参数和评审 rubric。

局限：

- 样本量小，单次运行不能证明统计显著性或普遍优越性。
- 评委可能与被生成模型同家族；即使匿名和独立调用，仍存在自评偏差。
- 风格相似度是特征与 LLM 评审的代理指标，不等于人类读者对‘像’的判断。

## 9. API 使用与成本

| 项目 | 值 |
|---|---|
| max_api_calls | 1200 |
| calls | 286 |
| max_total_tokens | 15000000 |
| input_tokens | 363340 |
| output_tokens | 427665 |
| total_tokens | 791005 |
| cache_hits | 70 |
| cached_tokens_saved_estimate | 102253 |
| price_per_million_input | — |
| price_per_million_output | — |
| estimated_cost | — |
| elapsed_seconds | 1749.89 |
| note | estimated_cost 仅在配置了价格时计算；缓存命中不计入 API 调用。 |

## 10. 事实边界与方法说明

**运行性质：** 本次为真实 DeepSeek API 运行（生成模型 `deepseek-flash`，匿名评审模型 `deepseek-chat`），全部记录可由 `ledger.jsonl` 与 `cache.jsonl` 审计。

本实验寻找的是“在新题目下具有稳定可迁移风格控制效果的精炼 Prompt”，**不是**恢复诗人的真实创作指令。高 ROUGE-1 只说明字面重合，不参与风格主分；审美判断仍建议结合人工盲读核查。

### 本次运行特定限制

- 评审模型（deepseek-chat）与生成模型（deepseek-flash）不同，但仍属同一供应商家族，建议结合离线统计与人工盲评。

