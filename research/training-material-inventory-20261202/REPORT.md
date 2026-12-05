# 现有诗歌材料盘点（选材讨论前）

日期：2026-12-02。范围：本机 poetry-agent-github 工作树。仅盘点结构、抽读关键文件、核对已有标签；未全面逐首审稿，未拉取远程或服务器新材料，未收集外部语料，未创建训练样本、改动旧标签或启动训练。文件级索引和哈希见 inventory.json（161个重点文件）。

## 1. 当前有什么

| 类别 | 已核实入口与规模 | 性质与边界 |
|---|---|---|
| 作品选 | WORKS.md，六篇：换班之后、检票口、雨后的公交站、雨後春江、冬夜候人、憶江南·雨後小城 | 真实API稿及修订来源可追溯；入选不等于整篇人工认可 |
| 现代诗用户反馈 | research/user-text-feedback-01/02/04.json、user-language-feedback-excerpt.txt | 作品集版本偏好、三处局部正面观察、反对照抄题干例子；并非完整成对胜负标签 |
| 词的修改偏好 | research/user-text-feedback-03.json | 明确选“濕燕避簷風”；偏好限于同词两种末句，不能扩为整词优胜 |
| 古典整首正面反馈 | research/user-preferences/20261129-autumn-letter.json | 《秋夜有寄》与可选对仗获明确认可；记录指原生成出处未找到，不能虚构题目、模型或版本 |
| 用典与语言反馈 | experiments/classical_expression/allusion-study-01/feedback-phrase-naturalness.json | 认可“可以理解”与否定“失步行太生硬”；是措辞判断，不是整首认证 |
| 阅读与诗论研究 | research/reading-notes-01至48.md；classical-reading-01至10.md；poetics-reading-01至07.md；prose-reading-01/02.md | 覆盖、版本缺口见 coverage.md / reading-catalog.md / evidence-index.json；笔记数不是独立诗歌数 |
| 审美总结 | aesthetic-foundation.md、aesthetic-study-report.md、aesthetic-handbook-draft.md、poet-aesthetic-profiles.md | 助手研究与解释；不能冒充用户原话、作者原文或公认文学准则 |
| 教学示例 | research/fuzhou-qilv-teaching-01、night-song-teaching-*等 | 有出处、审读和示例；福州示例 provenance 明示为助手创作且不证明用户认可 |
| 演化与改稿历史 | runs/、experiments/classical_expression、classical_evolution、modern_poetry_studio、reverse_prompt_engineering | 可进一步追踪题目、候选、改稿和失败；有缓存、重复、模型自评、故障测试，不能整目录当成成品 |
| 阅读卡与规则库 | poetry_agent/data/reviewed-reading-cards.json（211张卡）、aesthetic-examples.json及韵书/谱体数据 | 卡片不是211条原创成品或人工审稿；第三方引用仍保留各自来源与权利 |

## 2. 数量与标签核实

结构扫描：research 841个文本/JSON文件，runs 12336个，experiments 1674个，training 3个。数字只表示文件量，含报告、调用、缓存与版本，不是诗歌数量或可用训练条数。

training/candidates/revisions.jsonl：5条、3个题目家族，approved_for_training=true为0。training/curated/revisions.jsonl：同样5条、3个家族，其中2条标true，但reviewer_kind均为assistant，human_quality_label全为空；明确限定为合成局部修订实验，不是文学标准答案。两份文件有同源关系，不能计成10条独立样本。候选manifest是该候选批次记录，不代表curated现状。

目前不能给出“已有多少首人工审核通过、可直接训练”的总数：认可有整首、局部、版本与朗读等不同范围，且尚未逐篇去重、核对来源、核权或人工复审。历史training_approved=false等字段保留其当时状态，本次不把它解释为用户现在禁止训练，也不自动改为已认可。

## 3. 值得带到选材讨论的观察

- 古典材料已有五绝、七绝、律诗、少数词牌，以及用典、对面落笔、移情、表达路径与语言生硬的专项记录。覆盖不等于各体裁样本均衡；古体诗、近体诗和词不能使用同一套硬规则。
- 现代诗材料包含日常关系、劳动、离别、幽默和表达探索，但用户直接反馈目前较集中于少量作品及句子。不能把所有作品都筛成“日常物件＋克制结尾”，也不能要求句句新奇。
- 已有负结果非常有用：现代诗实验记录了同模型评分饱和、提示词膨胀与按规则拼装等问题；古典实验记录了典故搭配、语义和审读分歧。但未认可的失败稿只能先作为研究证据，不能自动定义成偏好训练的rejected。
- 本次聊天里还有未必落盘的作品、修改理由和审美反馈。后续如需整理应单独追溯原文与具体版本，不把聊天中出现过的每首诗都当用户原创或训练授权文本。
- 这次获认可的春天现代诗音频是朗读baseline；认可声音表现不等于已经确认文本作者、使用条件或将其选为文字模型训练答案。

## 4. 当前缺口

1. 每首唯一标识、准确版本和原题约束尚未统一；同题演化与修改容易重复计数。
2. 用户原话、助手解释、模型评审和程序格律结果需要分别保留。
3. 作者/生成来源、引用与典故底本、第三方文本权利需要逐项确认，研究可读不能直接等同可训练。
4. 人工整首认可与同题比较不足；不能将模拟故障稿、mock结果或模型判胜直接补成金标准。
5. 需要先确定首轮训练职责、古今配比、风格跨度和审核方式，再决定筛选哪些材料。

## 5. 讨论提纲（未替用户决定）

- 第一轮优先训练改稿、独立创作，还是两者分别建任务？
- 古典与现代是否均衡；古典内部绝句、律诗、词分别覆盖到哪里？
- 主题是否扩大到欢乐、机趣、公共经验、叙事等，避免现有候选过度集中于离别与怀旧？
- 学习典故与表现手法时，选“手法服务表达”的完整作品，还是增加局部修改任务？
- 已有助手/API作品经过人工复审后能否作目标；第三方原诗先作阅读参考还是另行核权纳入？
- 首批审核只需选优并写理由，还是允许人工直接重写？

下一步等待讨论选材方向。本次不开始筛选、标注或数据集制作。
