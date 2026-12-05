# 创作工作流替换交接（creation.md）

日期：2026-12-05  
入口：终端 `verseforge`（无子命令）→ `verseforge_cli.py:_cmd_studio` → `web_server.make_server` → 本地网页控制台 `http://127.0.0.1:8765`  
范围：古典诗歌创作（`mode=workshop`）、评审验收、韵律核验、控制台展示与任务调度。

## 1. 替换了哪些部件

| 原部件 | 替换为 | 说明 |
| --- | --- | --- |
| `web_server.py` 中 `run_workshop(..., max_rounds=1 if polish else 0)` 的单轮/有限轮评审 | `run_workshop(..., max_rounds=3, max_calls=48)` | 网络端改为有界自动迭代，避免无限续跑 |
| `classical_workshop.run_workshop` 每到一轮停下等人工判断 | 双席自动验收循环：初稿→工具检查→双席评审→必改→复审，目标 3 首接受（续写模式 1 首） | 所有版本保留，`record.json` 可恢复 |
| 评审只给文学维度与 `decision` | 新增 `acceptance_review`（`meter/clarity/naturalness/requirements`）、`rhythm_review`、`scene_review`、`feedback_resolution`、`improvement_suggestions` | 平仄、扣题、清晰、自然成为优先验收项 |
| 七绝仅按“逐字死谱” `basic_target_check` | 使用通行覆盖谱 `REGULAR_LINES`（含一三五灵活位）核验，并新增 `couplet_check` 显式核验粘对/押韵 | 七绝未明说体式时默认 `ping_rhyme`（平起首句入韵） |
| `rhythm_gate.audit` 只给模糊的 `pending/failed` 与泛化摘要 | 区分 `pass/pending/failed`，并输出 `hard_requirements`：平仄、押韵、粘对逐项状态、冲突字位、待核数量 | 摘要直接写“硬性要求未过：平仄；押韵待核” |
| `web/app.js` 未完成工单自动 `/resume` 无限续跑 | 删除自动续跑；任务结束后展示全部版本 | 未通过时自动选“硬性未过最少”的一版作为 `recommended_index` |
| 控制台只显示泛化韵律摘要 | 每个版本卡片直接显示“硬性要求”和“专家验收”逐项通过/未过/待核 | 评审详情状态改为中文 |
| 活动任务 ≥3 时返回 429“已有任务正在创作，请稍候” | 取消队列上限，任务排队顺序执行 | 允许连续提交 |
| 提示词未约束“为合谱造生僻词” | 明确禁止为平仄/押韵改用生僻字、异体字、冷僻词、生造搭配 | 平仄冲突只能调语序、换常用同义表达或重写整句 |

## 2. 改动清单（按文件）

- `poetry_agent/classical_workshop.py`
  - 新增 `ACCEPTANCE_POLICY` 硬性验收规则；`validate_review` 绑定工具证据：
    - 工具韵律 `failed` → `acceptance_review.meter` 必须 `revise`；
    - 工具 `shape_issues` 非空（扣题存疑、必用/禁用词、句式字数） → `requirements` 必须 `revise`；
    - `rhythm_review.status` 必须忠实反映工具报告。
  - 新增 `normalize_plan`：七绝未明说平起/仄起、首句入韵与否时默认 `ping_rhyme`。
  - `checks()` 新增原题关键词扣题检查（标题+正文无原题二字关键词 → 扣题存疑）。
  - 写作/修订提示：failed 字位必须逐位修；unknown 不强制换字；禁止生僻凑谱；修平仄不得删换主题关键词/必用词。
  - 结束逻辑：未达目标时按“失败项→冲突字位→待核数”排序选出最佳版，`recommended_index`/`poem` 可先采用；`delivery_status` 明确未完成验收。
- `poetry_agent/rhythm_gate.py`
  - 基本谱通过时状态为 `pass`；新增 `hard_requirements`（平仄/押韵/粘对）与逐项摘要。
- `poetry_agent/qijue_forms.py`
  - 新增 `couplet_check(report)`：对（1↔2、3↔4）与粘（2↔3）的第 2/4/6 字平仄、以及押韵韵部显式核验。
- `poetry_agent/rhyme_data.py`
  - `qijue_evidence` 增加 `covered_target_check`（通行覆盖谱）与粘对结果；保留原精确基本谱作为证据。
- `poetry_agent/core.py`
  - 七绝 `_metrical_target_and_report` 优先使用覆盖谱报告。
- `web_server.py`
  - 创作管线缓存版本加入 `classical_workshop.py` 与评审提示词；重启不误杀 workshop 任务；
  - workshop 调用加 `max_rounds=3, max_calls=48`；取消任务队列上限；
  - resume / improve / adopt-version 接口沿用并纳入新验收语义。
- `web/app.js`
  - 版本卡片显示硬性要求与专家验收；专家详情中文化；删除自动续跑；队列不再拦截。
- `poetry_agent/data/classical-panel-prompts.json`、`verseforge_cli.py`、`README.md`：提示词、入口文案与说明同步。
- `tests/test_classical_workshop.py`、`tests/test_web_server.py`、`tests/test_all_in_one_console.py`：覆盖新验收、覆盖谱、粘对、任务队列与有界迭代。

## 3. 端到端流程

1. 控制台提交 `POST /api/jobs`（`mode=workshop`），任务入 `var/studio.sqlite3`，单工作线程顺序执行。
2. 审题与构思：`expand_scene` → 生成 `brief`（体裁、谱式、方向、必用/禁用词、使用场景）；七绝未指定起式默认 `ping_rhyme`。
3. 写作：携带 `metrical_target` 生成 JSON 诗稿；`canonical_poem` 规范化。
4. 工具检查：`checks()` = `rhythm_gate.audit` + `shape_issues` + 参考重合。
5. 双席评审：substance/craft 两席独立评审，返回验收项、韵律复核、场景、手法、历史意见解决情况与可选提升。
6. 硬门槛校验（见第 4 节）；不通过则把必改意见与 `metrical_revision_grid`（逐句目标字位、冲突字位）交给编辑修订。
7. 修订必须逐项落实全部意见 id、不得拒绝、正文实质改变；再次检查与双席复审。
8. 双席均 `keep`、正文不与已接受作品重复、且非续写首版 → 计入接受；达到目标则完成。
9. 达到轮数/调用上限或异常 → 保留全部版本，选最佳版推荐；不再自动续跑。

## 4. 验收语义（硬性要求）

- **平仄**：工具出现明确 `failed` → `meter` 必须 `revise`，作品不能接受；`unknown/待核`（多音、缺读、异体）不阻塞，可按语境说明。
- **押韵**：韵脚归部不一致为 `failed`；缺失读音为 `unknown`。
- **粘对（七绝）**：1↔2、3↔4 的第 2/4/6 字平仄相对；2↔3 的第 2/4/6 字平仄相同；与押韵一并显式报告。
- **扣题**：必用词、禁用词、句数/字数、原题关键词任一不过 → `requirements` 必须 `revise`。
- **表意清晰 / 自然**：不得因合谱使用生僻字、异体字、冷僻词或生造搭配；改稿必须保持原意与可读性。
- 四个验收项全部 `pass` 且两席 `keep` 才接受；可选提升不得阻塞通过。

## 5. 数据与接口

- 任务库：`var/studio.sqlite3`；审计目录：`var/classical-workshop/<uuid>/record.json`、`api-calls.jsonl`。
- 关键字段：`versions[].checks.rhythm.hard_requirements`、`versions[].panel.review.split_raw.*.acceptance_review`、`accepted_indices`、`target_accepted_count`、`recommended_index`、`stop_reason`、`panel_error`、`delivery_status`。
- 主要接口：`POST /api/jobs`、`GET /api/jobs/<id>`、`/resume`、`/improve`、`/adopt-version`、`/review`、`/iterate`。
- 展示：版本卡片“硬性要求：平仄/押韵/粘对”；“专家验收：平仄/表意清晰/自然/扣题”；详情内逐席显示中文状态与依据引文。

## 6. 运行与验证

- 重启 `verseforge`（或结束旧进程后重新运行）加载新代码；控制台缓存会因创作管线版本变化而拒绝复用旧实例。
- 测试（mock，不调用付费 API）：
  - `python -m unittest tests.test_classical_workshop`
  - `python -m unittest tests.test_web_server tests.test_all_in_one_console`
  - 相关格律：`tests.test_rhyme_data tests.test_wujue tests.test_lushi tests.test_meter_cli tests.test_classical_workflow tests.test_workflow`

## 7. 已知边界

- 韵表为保守主表，未覆盖读音保留 `unknown`，不冒充完整合律认证。
- 七绝覆盖谱只含常用一三五灵活与粘对/押韵；不穷尽拗救、邻韵、特殊变格。
- 词曲仅部分谱体可自动核验；古体不套近体定式。
- 验收最终仍由双席模型裁决，工具证据是硬门槛与展示依据；音频/排演为独立管线。
