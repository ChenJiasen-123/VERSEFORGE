# VFSE-V2 评审团优化探索报告（基于本机 Codex `gpt-6.1-sol` + 统计预审计）

- **实验范围**：小规模盲测样本包（24 首诗 = 6 首真实语料 `held_out` + 6 首 Gen6-C + 4 首 Gen6-B + 4 首 Gen6-A + 2 首 Gen4-C + 2 首 Gen5-C，以及 10 组匿名盲对）与全量历史语料/生成数据（`corpus.jsonl` 36 首、Gen 4/5/6 盲测 72 首、基线三诗人 316 首、Gen 6 全量评估 74 条）。
- **推理模型**：本机 `codex-cli 0.171.0-alpha.13.2`，`model = "gpt-6.1-sol"`，`model_reasoning_effort = "high"`，只读沙箱 `--ephemeral` 隔离运行 5 轮结构化任务。
- **盲测洁净性**：[blind_pack.json](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/blind_pack.json) 与 [blind_ui.html](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/blind_ui.html) 均已剥离来源、模型、Prompt 与旧分数，原海子工程 [experiments/reverse_prompt_engineering](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/reverse_prompt_engineering/config.yaml) 保持零改动。

---

## 1. 隐藏指标发现（Codex 6.1-sol 对比真人语料 vs 高分 AI vs 失误 AI）

通过向 `gpt-6.1-sol` 传入统计摘要与三组对照样本（Group X 真人语料 vs Group Y 高分 AI vs Group Z 失误/中低分 AI），识别出 **5 个现有 19+13 指标未能捕获或存在失真的隐藏指标**（详见 [codex_hidden_metrics.json](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/codex_hidden_metrics.json)）：

| 编号 | 隐藏指标名称 | 类别 | 现有指标盲区 | 可操作测量信号与样例佐证 |
|---|---|---|---|---|
| **HM01** | **跨题材构式复用率** | 确定性规则预处理 + 复核旁路 | 现有系词/明喻计数与单篇 `originality` 均无法观察“换题目不换套路”。 | 对去词汇化句式骨架（保留否定/系词/转折/代词槽位）做跨题材最近邻比对，并监控职业/交易/办事框架词簇：如 Gen4《半块橡皮的履历》（“提前退休去当月亮”）与 Gen6《入住通知》（“钻出来办入住…房租都没提”）共享办事/交易框架风险。只作复用报警与独立复核，不直接扣诗质分。 |
| **HM02** | **语义增量与解释冗余** | 独立专项评委（`J1`） | 字数短、`core_lexical_focus` 高不代表紧密；现有压缩维度仍会给完整流畅的“小故事解释”高分。 | 逐行标注新增关系/感知/动作并做 **删行测试**（删去后核心发现与节奏是否真正受损）：区分人工《包子》（表面→原料尺度支撑，非冗余）与“反复解释同一隐喻”的短诗。 |
| **HM03** | **奇想的物性支撑与关系自洽** | 独立专项评委（`J2`） | 显式标记只看表层词面；无显式系词的《痛风》《入住通知》被正则误判“缺跃迁”，而空洞大尺度奇想却易拿高分。 | 先列原物属性/动作，再追踪转换关系与后续延续：如《包子》“面皮→麦田 / 肉馅→草原”具可追踪原料支点；Gen5《半块橡皮》陡跳至“把整整一个世代擦得透光”缺乏文本支点。 |
| **HM04** | **具体经验的不可替代性** | 独立专项评委（`J3`） | 日常物件词表测的是题材，第一人称测的是人称代词，均测不出“观察是否驱动诗意”。 | **细节替换测试**：把身体位置/触感/数量换成邻近常见词后核心关系是否坍塌。真人《痛风》（“血管里钻进了蚯蚓 / 骨缝里吹进了风”）与 Gen6《入住通知》（“把拖鞋挪开半寸”）均有不可替代细节；概念/身份诗允许按冻结规则标 `N/A`。 |
| **HM05** | **收尾的可预期性与回读增益** | 独立专项评委（`J4`） | `closure_resonance` + `emotional_warmth` 容易把“顺滑、温暖、可预料的漂亮闭环”误当成好结尾。 | **两阶段遮尾盲评**：先遮住末 1–2 行锁定预期收束类型，再揭晓尾句检验其是否改变前文理解（回读增益）。区分 Gen6-A“日子便有了方向”一类可预料励志闭环与真人《时间之河》“有时则把整条河流，拎起”的尺度回振。 |

---

## 2. 现有指标诊断、冗余压缩与权重重校准

统计预审计（[stats_digest.json](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/stats_digest.json)）与 Codex 方案（[codex_panel_proposal.json](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/codex_panel_proposal.json)）给出了两项硬发现：

### 2.1 确定性指标：`19 维 → 8–9 维正交核心`（去冗余后分离度反升）
1. **5 组强共线冗余被实证抓出**：
   - `unpunctuated_break_rate` ↔ `line_end_punct_rate`：**`r = -0.9791`**（近乎完全互斥，却双占权重）；
   - `copula_equation_rate` ↔ `copula_per_100`：**`r = +0.9334`**；
   - `mid_line_comma_rate` ↔ `comma_per_line`：**`r = +0.8856`**；
   - `mid_stanza_novelty` ↔ `char_ttr`：**`r = +0.8027`**；
   - `total_han_chars` ↔ `total_lines`：**`r = +0.7842`**。
2. **压缩后留一法 AUC 反升**：在目标语料（36 首）vs AI 生成诗（72 首）上，用 L2 正则逻辑回归做留一法交叉验证：
   - 原 **19 维**全量：`LOO AUC = 0.9753`；
   - 精简 **9 维正交核心**（[analyze_metrics.py](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/analyze_metrics.py)）：**`LOO AUC = 0.9826`**（降维后泛化更高）。
3. **24 首盲测集实测分离度对比**（[pilot_comparison.json](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/pilot_comparison.json)）：
   - 真人 vs 全部 AI：`old_det_score` AUC = **`0.6481`（d=+0.497）** → `compressed_det_9core` AUC = **`0.9815`（d=+3.921）**；
   - Gen6-C vs Gen6-A/B（完全未参与权重拟合的组内区分）：`old_det_score` AUC = **`0.4792`（d=-0.130，近乎失效）** → `compressed_det_9core` 升至 **`0.6458`（d=+0.715）**，各组均分严格单调：`Human (92.47) > gen4_C (47.09) > gen6_C (31.06) > gen6_B (19.51) > gen6_A (17.57) > gen5_C (7.49)`。
   *(诚实边界注：`compressed_det_9core` 权重是在 36+72 全样本拟合后投影到 24 首盲集，对 `Human vs AI` 存在样本内成分；严格无偏评估须在未来人类标注留出折中重训。)*

4. **确定性特征权重重校准对比（19 项 → 8 项建议核心，权重和 = 1.00）**：

| 保留特征 | 现行权重 (`v7`) | 目标语料 vs AI `d` | Gen6-C vs A/B `d` | L2 9-core 重要性 | Codex 建议权重 | 调整依据 / 角色定位 |
|---|---:|---:|---:|---:|---:|---|
| `clause_mean_length` | **0.01** | **-1.017** | -0.220 | 0.155 | **0.20** | 严重低估的高分离度局部句法节奏轴，替代盲目压总行数；仅按参考区间贴合度计分 |
| `copula_equation_rate` | 0.10 | +1.511 | +0.142 | 0.172 | **0.16** | 替代 `copula_per_100`（`r=0.933`）；注意其对 Gen6-C/AB 区分弱，只作风格门控与带状参考，不无限加分 |
| `everyday_object_per_100` | 0.07 | +0.924 | **+0.535** | 0.158 | **0.16** | 兼顾来源区分与 Gen6 组内区分，具体细节必要性转交 `J3 (HM04)` |
| `core_lexical_focus` | 0.06 | +1.255 | +0.330 | 0.087 | **0.15** | 对基线三诗人 `d=+1.544`，取代受诗长影响的 `char_ttr` |
| `total_han_chars` | 0.12 | -1.360 | +0.200 | 0.099 | **0.10** | 唯一规模控制轴，剔除强共线的 `total_lines`（`r=0.784`）与 `stanza_count` |
| `first_person_identity_rate` | 0.04 | +0.949 | 0.000 | 0.179 | **0.08** | 收缩回归权重（对 Gen6 内部 `d=0`），仅保留叙述身份风格带 |
| `twist_marker_rate` | 0.09 | +0.665 | +0.130 | 0.093 | **0.08** | 显式转折表层信号，真实关系推进转交 `J2/J4` |
| `simile_stanza_rate` | 0.06 | -0.805 | **-1.206** | 0.044 | **0.07** | 对 Gen6-C 抑制明喻拐杖最敏感，保留作风格对比信号 |

   - **建议退出计分权重的 11 项**（转作诊断日志或由专家评委接管）：`copula_per_100`、`total_lines`、`stanza_count`、`line_end_punct_rate`、`unpunctuated_break_rate`（两者互补 `r=-0.979` 且来源 AUC 仅 ~0.56）、`comma_per_line`、`mid_line_comma_rate`、`char_ttr`、`mid_stanza_novelty`（来源 AUC=0.530）、`core_motif_span`（来源 AUC=0.596）、`line_length_cv`（来源 AUC=0.510）。

### 2.2 LLM 评审端：单体 13 维光环效应坍缩 vs 分拆专项盲评实测
1. **旧体系光环病灶实证**（74 条 Gen 6 DeepSeek 评审）：
   - **PC1 单主成分解释 `78.02%` 方差**，有效秩仅 **`2.68 / 13`**；
   - `whimsical_twist` ↔ `literary_quality` 高达 `r=0.933`、`everyday_leap` ↔ `progression` 达 `r=0.906`，本质上是单次调用“给个整体好感分后顺手填满 13 格”；
   - `topic_adherence` 均值 `4.432`、标准差 `0.375`、`Gen6C vs AB d=0.23`，已饱和，适合只作合格门槛而非排序权重。
2. **Codex `gpt-6.1-sol` 分拆专项小规模盲测实证**（严格盲测 `blind_pack.json` 24 首 + 10 对）：
   - 将评委拆为互不可见的 **评委 A（奇想格局 `conceit_leap`, `surprise_density`, `human_vs_ai_authenticity`）** 与 **评委 B（工艺与反套路 `compression_rhythm`, `warmth_vitality`, `ai_slop_risk`）** 后：
     - 跨维度总主成分 **PC1 从 `78.02%` 降至 `66.84%`**；
     - 更关键的是**跨评委维度平均绝对相关降至 `|r| = 0.49`**（例如 `surprise_density` ↔ `warmth_vitality` 仅 `r = 0.281`、`surprise_density` ↔ `compression_rhythm` 仅 `r = 0.352`，同一首 Gen5-C 作品在评委 A 手里可以拿到奇想高分 `4.0`，同时在评委 B 手里被抓出节奏臃肿 `2.0` 与偏暗 `1.5`；而在同一评委调用内部如 `conceit_leap` ↔ `surprise_density` 仍有 `r = 0.942`）。**实证结论：真正打破光环的关键是“按正交维度拆开独立上下文（1 维 1 判）”。**
   - **盲测分组结果与“AI 偏好陷阱”意外发现**：
     - Codex 盲评对各代 AI 排序：**`gen4_C (69.60)` ≈ `gen6_C (69.27)` > `gen5_C (62.30)` > `gen6_B (59.80)` > `gen6_A (56.15)`**；
     - 在 Gen6 同题区分上，`ai_slop_risk` 精准区分 C vs A/B（`2.83` vs `3.75/4.00`，`d = -0.973`），例如旧 DeepSeek 把 Gen6-B《缝里那一点绿》(`P02`) 打出 `78.20` 的偏高分，而 Codex 盲测识别出“希望的象征较易预料”（`P02=53.4`）并在 `PAIR02` 判 Gen6-C《入住通知》（`P18=80.0`）胜出；在 Gen4/6-C vs Gen5-C 上，评委 B 仅凭 `compression_rhythm`（`AUC=0.9375, d=+2.557`）与 `warmth_vitality`（`AUC=1.00, d=+3.838`）便近乎完美淘汰第 5 代；
     - **但意外暴露一个关键问题——Codex 对部分真实语料打分低于高分 AI**（`Human_Corpus` 均分 `55.63`，仅《包子》`84.6` 居全场第一，而《我不是我》`36.8`、《纸上下雨》`44.4` 偏低；10 组盲对中 Codex 6/10 符合预设层级，并在 `PAIR09` 判《半块橡皮的履历》胜《纸上下雨》、在 `PAIR10` 判《本站不发车》胜《痛风》）。原因很清楚：LLM 评委天然更偏爱“起承转合完整、每行都有显式机关”的工整短诗，而压低真人语料中直白留白或非明朗白描的作品。这直接证明：**必须引入人类盲测校准，否则 AI 评委闭环优化会持续朝“过拟合 AI 机灵结构”漂移！**

---

## 3. 人类盲测 HTML 界面与数据提交闭环

已生成零外部依赖、符合无障碍与中文输入规范的单文件 HTML 盲测台 [blind_ui.html](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/blind_ui.html) 与本地后台服务 [serve_blind_ui.py](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/serve_blind_ui.py)：

- **界面设计**：
  1. **Tab 1 两两盲选（10 组，约 2 分钟）**：同题左右匿名对照，直接单选“作品 A 更好 / 难分高下 / 作品 B 更好”并可选直觉标签（如 `更有灵气`、`像AI套路`）；
  2. **Tab 2 单首盲评（24 首，可只看未评 / 支持部分提交）**：1–5 分制 + 图灵直觉（`像真人诗人 / 拿不准 / 像 AI 生成`）+ 线索多选；
  3. **Tab 3 提交与盲测揭晓**：自动写入 `localStorage`，支持 **“保存到本地 (`human_labels.json`)”** 或 **“下载 JSON / 复制 JSON”**；真实来源与 AI 分数采用 Base64 编码后置锁定，只有主动勾选确认揭晓后才解码对照。
- **一键运行与自动校准闭环**：
  ```powershell
  python experiments/vfse_v2_ga/panel_lab/serve_blind_ui.py --open-browser
  ```
  点击“保存到本地”后，服务端会自动落盘至 `experiments/vfse_v2_ga/panel_lab/human_labels.json`，并立即运行 [calibrate_with_human.py](file:///c:/Users/Linza/Documents/workspace/VERSEFORGE/experiments/vfse_v2_ga/panel_lab/calibrate_with_human.py) 输出你与旧 DeepSeek、9 维压缩指标、Codex 专家团之间的 Spearman 相关系数、成对一致率及 L2 建议权重报告（`human_calibration_report.md`）。

---

## 4. 下一步“专家评审团队（Expert Committee）”改进方案

综合实证数据与 Codex 架构设计，下一步把“单体大一统裁判”演进为 **“规则初筛 + 四位正交专项评委 + 异构模型交叉复核 + 人类锚定校准层”** 的专家评审团队：

1. **四位正交专项专家（13 维 → 4 维独立上下文，权重和 = 1.00）**：
   - **R1 语义编辑与删行评委（`J1` 语义增量与表达经济，权重 `0.28`）**：合并旧 `compression_lineation / lexical_lightness` 与表达经济，必须先输出逐行作用和“删行损失证据”再打分，禁用总字数偷懒替代。
   - **R2 奇想关系与构式复核评委（`J2` 发现的新意与关系支撑，权重 `0.30`）**：合并 `whimsical_twist / everyday_leap / syntax_equation / originality`，要求列出“原物属性→转换支点”的证据链；同时外挂 `HM01` 跨题材骨架查重旁路作批次风险提示（不直接一票否决单首诗）。
   - **R3 感知与经验细节评委（`J3` 具体经验与细节必要性，权重 `0.18`）**：聚焦触觉/身体位置/微动作，执行细节替换测试，替代容易鼓励讨喜煽情的旧 `emotional_warmth`。
   - **R4 结尾预测与回读评委（`J4` 收尾转化与回读增益，权重 `0.24`）**：**两阶段上下文隔离**——先遮住末 1–2 行锁定预期收束类型，再揭晓结尾评判“回读增益”，专治“日出光亮/道理升华”等可预料闭环。
2. **破除同源偏好的模型矩阵与分层漏斗（Cost Control Funnel）**：
   - **第一级（零 API 成本快筛）**：8 维确定性参考区间贴合度 + `topic_adherence` 硬门控 + `HM01` 批次去重骨架扫描，拦截明显不合格与跨题克隆样本；
   - **第二级（高并发经济层初评）**：用高性价比模型（如 `deepseek-chat`）分 4 个极短独立上下文跑 `R1–R4`（仅需少量引文+打分），加上 5%–10% 未入围样本随机复检防漏选；
   - **第三级（跨模型家族专家终审）**：仅将 Top ~20% 候选、边界样本与 `HM01` 高风险样本送入 **异构强推理裁判（例如本机 `gpt-6.1-sol` + `deepseek-chat` 双家族交叉独立复评）**，先锁分、再对证据分歧合议，避免单一模型家族“自产自销、自评自赏”；
   - **人类校准持续回灌**：借助 `blind_ui.html` 收集多批次人类成对裁决与评分（含“极简留白真人诗”和“工整机智 AI 诗”反例），用 `calibrate_with_human.py` 定期重算各专家权重 $v_j$ 与核心混合比例（例如打破目前 AI 偏爱工整叙事而低估真人留白的偏差）。
