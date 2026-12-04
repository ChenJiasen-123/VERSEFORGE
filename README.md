# 诗词创作 Agent

文本 Agent 使用 Python 3.11+ 和 DeepSeek API，负责审美、创作、改稿与格律。独立朗读模块使用 Python 3.10／3.11 与 IndexTTS-2.5，固定采用已认可的夏木音色；调用、部署、起承转合及音高范围说明见[朗读完整教程](recitation/docs/tutorial.md)。

直接看：[六篇真实 API 作品](WORKS.md)。研究依据：[审美基础](research/aesthetic-foundation.md)、[逐篇目录](research/reading-catalog.md)。候选不等于比赛定稿，也没有已验证的整体质量提升结论。

## 开始运行

### 一键安装终端命令（Windows）

安装 Python 3.11+ 并加入 PATH 后，双击仓库根目录的 [`install-verseforge.cmd`](install-verseforge.cmd)。安装器检查入口、按需安装 PyYAML，并为 Windows PowerShell、PowerShell 7 和 CMD 注册 `verseforge`；无需管理员权限。安装结束后重新打开终端，在任意目录运行：

```powershell
verseforge                         # 古诗创作、双席评审、逐轮人工反馈（默认）
verseforge studio --no-open        # 仅启动服务，手动打开 http://127.0.0.1:8765/
verseforge workbench               # 原有遗传创作、3D与机器人工作台
verseforge workbench --mock        # 原有工作台离线模拟
verseforge --help
```

默认古诗台使用 `var/studio.sqlite3`，原有3D工作台使用独立的 `var/workbench.sqlite3`。古诗评审台需要在本项目 `.env` 配置 DeepSeek API；每轮结束后等待人工反馈再继续。离线模拟目前只用于 `workbench`。安装本身不发起模型调用。

命令直连安装时的仓库源码，因此拉取更新后立即生效；请保留仓库目录，移动目录后重新双击安装器。安装脚本也可直接运行：`powershell -ExecutionPolicy Bypass -File scripts/install-verseforge-cli.ps1`；卸载时在该命令末尾加 `-Uninstall`。Python 开发环境可使用 `python -m pip install -e .` 安装同名源码入口。

文本创作使用 `main.py`，朗读使用 `recitation/scripts/synthesize.py`。两者均可从命令行运行，模型也可在 Python 程序中调用。

在本目录打开终端，先离线检查入口：

```powershell
python main.py --task examples/modern.json --mock
```

mock 固定输出，不使用密钥、不调用 API，不能评价创作质量。词类暂无专用 mock 作品，固定示例可能无法通过其分句要求。

真实运行读取本目录 `.env` 或同名环境变量，环境变量优先。配置项见 `.env.example`；已有 `.env` 时直接编辑，不覆盖。密钥不要写进任务或聊天。默认模型 deepseek-flash；仅允许官方 HTTPS 主机，禁止重定向，不自动重试 HTTP 请求。

```powershell
python main.py --topic 雨后的公交站 --max-lines 10 --aesthetic
python main.py --topic 雨后的公交站 --max-lines 10 --aesthetic --candidates 2
python main.py --topic 雨后春江 --genre qijue --qijue-pattern ping_rhyme --aesthetic
python main.py --topic 雨后巷中候人 --genre wujue --wujue-pattern ze_no_rhyme --aesthetic
python main.py --topic 雨后小城 --genre ci --ci-profile baixiang_yijiangnan_liyu
```

真实调用会产生供应商费用。`--max-revisions 0`只生成一次；多候选时每个候选仍可各生成一次并参与比较。`--task 文件.json`读取完整任务，任务相关命令行字段不覆盖文件；预算、候选数等工作流参数仍生效。

## 当前检查范围

| 体裁 | 已实现 | 未完成 |
|---|---|---|
| modern | 正文行数上限、必用词／禁用词；可选文学审读 | 没有确定性的文学或音韵美评分 |
| qijue | 四句七字；可指定四种基本谱；与网页平水主表核对、定位明确不符 | 完整语境辨音、全部异体覆盖、所有变格与完整合律认证 |
| wujue | 四句五字；须指定四种律绝基本谱之一；平仄与韵脚核对、结构化修订反馈；支持逐稿绑定的离线核音记录 | 古绝、所有变格、完整自动语境辨音；核音判断仍需有字书依据 |
| ci | 指定白香词谱李煜例作忆江南；五句3／5／7／7／5字、指定平仄；按词林十九部网页主字表核韵脚并反馈明确冲突 | 其他词牌、原书校勘、完整语境辨音；缺字、多读及多归部仍待核 |

七绝起式：ping_rhyme、ping_no_rhyme、ze_rhyme、ze_no_rhyme。不指定起式时不强加基本谱。词必须指定 ci_profile；不把同名词牌所有变体视为同一模板。

谱中的 X 为可平可仄，记作 not_required，不表示该字读音已经确定。平仄与韵部独立，多音字不自动挑能过关的一音，未知不升级为合律。韵书网页主表已有106个分组与快照校验值，但未完成原书逐字校勘。

平水与词林字表现接入固定版本OpenCC单字候选，不修改原稿。每个派生归部记录字形来源及全部候选；一对多候选声调不同时保留unknown，任一候选缺证也不以已知子集判通过。所有候选声调一致时可核这一声调要求，但不表示义项已选择，韵部仍独立判断。具体规则、许可证与历史诗稿重检见[字形候选说明](research/glyph-candidates-01.md)。

任务支持 topic、genre、max_lines、required_words、forbidden_words、extra_requirements、qijue_pattern、wujue_pattern、ci_profile。关键词只查正文，不查标题；附加要求由模型理解，程序并未确定性验证全部自然语言条件。

## 审读、修订与选稿

`--aesthetic`按体裁增加文学审读，先保护有效表达，再提出一项关键问题和修改代价；保留决定也必须回应合理质疑。程序核对引文与结构，不保证模型的解释正确。单字变化也可能影响意义，不按改字数量判断价值。

`--revision-scope local`默认不增加基准稿行数，改动行数至多为基准行数的三分之一向下取整（至少一行）；字符数可增加原稿的10%向上取整，增量至少2、至多12字符。按整行对齐计算替换、删除与插入，累计相对于第一份审美修订基准检查，不因多轮重置额度；标题不计入。这是工程范围限制，不保证语义或美感得到保留，换行调整也计入改动。`rewrite`允许在题目上限内重写。硬条件修复在建立审美修订基准前不受这一范围限制。具体证据见[局部修订说明](research/local-revision-scope-01.md)。

指定基本谱的连续修订现记录`metrical_transition`：原错误修好、原错误变未知、新增错误、已通过检查退步等分别列出；下一次修订会收到该对照。错误数量减少不自动算修好，变化记录也不作为文学分数或新的硬门槛。见[格律变化核对](research/meter-transition-01.md)。

另有独立的[句级候选修复实验](research/line-repairs-01.md)：`repair_lines.py`从已有运行稿出发，每个问题句最多提议两种替代，程序组合重查，并将规则通过与待语境复核的稿子分开保留。不会自动替换原稿，尚未接入默认创作流程。

同等硬条件候选以带双方短引文的正反序模型比较选择；两次映射回原稿别一致才采用偏好，分歧或未完成则保留已有稿，并记录弃权原因（不等于两稿等优）。`--candidates 2`可独立生成两稿（最多3稿），先比较硬条件，再比较同等候选，不保证比单稿好。

现代诗有默认关闭的正面示例实验：`--aesthetic --aesthetic-examples`读取三处用户认可的项目原句、用户点评摘录和单独标明的助手分析。只发给生成／修订，不把这些例子和用户喜好送入审读或选稿。示例及来源均核对字节校验值，不是参数微调，也未证明提高质量。

可加`--generation-thinking disabled`或`enabled`显式选择生成思考模式；省略时沿用服务默认。该参数不改变审读与比较各自的非思考设置。对照实验应保持两组模式一致，截断输出仍按失败记录，不自动续写。示例实验与两轮实测见[记录](research/aesthetic-example-memory-01.md)。

比较记录注明independent（不同创作候选）或revision（较早稿与后续修订）。前者分别评价整体关系，后者另核修改所得与损失，不把所有B稿默认视为改稿。

默认单候选最多3次生成、2次审读、4次比较调用（最多两对，每对正反序各一次）；多候选还增加跨候选的双向比较。`--budget`为共享时间预算（1—600秒），不是硬实时截止；预算、失败或提前保留会减少调用。无完成审读不等于认可原稿，失败类型写入记录。

请求使用[官方 JSON 输出](https://api-docs.deepseek.com/guides/json_mode/)；审读和比较明确关闭思考模式，生成保留服务默认设置，输出上限4096。结束截断、空正文、无效引文均不自动当成功。实际请求设置在新运行记录中保存，旧记录不回写。

## 结果与证据

逐字语境复核可离线执行：`python review_meter.py --run 运行记录.json --ledger 读音复核表.json --output 新报告.json`。复核表须绑定正文校验值、字位、义项、声韵、出处与理由；诗稿改动会拒绝旧表。输出记录输入文件校验值，不覆盖已有文件，不调用API。支持指定基本谱五绝、七绝及当前指定词谱；五绝与词的核音表须显式声明genre。词韵另填ci_rhyme_part与ci_rhyme_source，不由平水韵名自动推部。复核人提供的字书判断不是程序独立认证。

每次创作保存 `runs/<run_id>.json`，包括原题、候选、审读、比较、用量和耗时，不含请求头或 API 密钥。多稿另有 candidate_runs／candidate_selection。

constraints_passed 只表示已实现条件未发现失败，不认证文学质量、原创性或全部格律。needs_review 表示仍有已记录问题。退出码0／2／1分别为当前条件通过／待复核／运行错误。

五绝、七绝的 prosody 与词的 ci_evidence 分别保留有限检查结果；外层格律状态仍待核。具名语境复核另存文件，不能把原稿的复核结论直接转给修订稿。作品集中的忆江南已有[限定读法的复核记录](runs/ci-rain-town-context-report.json)，不将它代替原始自动报告。

`.env`等密钥文件不入库。朗读统一使用 [recitation](recitation/README.md) 的原生生成入口，模型权重、运行缓存和新试音不入普通 Git；完整教学音频通过 Git LFS 保存。旧 `--speak` 仍只打印模拟文本，不连接机器人。

## 验证与研究工具

风格相似度与语料归属可离线执行：`python style_similarity.py --corpus 海子=var/haizi/corpus.jsonl --corpus 北岛=var/beidao/corpus.jsonl --text "……"`。字符 1—2gram TF-IDF 余弦，纯标准库，与 scikit-learn 口径核对的最大偏差为 9.2e-15；输出近邻投票、各语料平均相似度与最近邻清单，不产生质量分。`--parity` 仅在开发环境装有 sklearn 时做口径校验。结论与限制见[基线对照](research/style-similarity-baseline-01.md)：真实语料上 1-NN 约 0.81—0.84，监督分类器可达 0.88—0.92，每位作者至少 8 首、16 首以上才稳定；公开的 560M 风格嵌入在同一语料上与 n-gram 持平，且对“同体裁不同作者”只有 0.015 的薄差，不引入。

```powershell
python -m unittest discover -s tests
python evaluate.py --mock --count 4
python diagnose_reviews.py
python export_works.py
```

测试不发起付费 API 调用。evaluate.py 去掉 mock 可做真实成对流程对照；审稿只看 blind.json，raw.json 与 mapping.json由组织者另存。不同流程调用成本不相同，单次探索不能证明稳定收益。

diagnose_reviews.py 加 --live 才调用真实接口；诊断问题不发送给模型，结果不自动转为训练标签。export_works.py 从既有记录导出作品，不调用 API。

现有真实试验说明工作流能出稿、审读、修订和比较，也保留了失败与未采纳改稿。它们尚未证明公认的审美提升。比赛可接受平台、题材、人工改稿及提交形式仍以主办方规则为准；命令行项目不等于已完成组委会访问交付。

双向选稿的协议、真实分歧记录和局限见[研究说明](research/bidirectional-selection-01.md)。一致判断不等于审美正确；所有候选和两次理由保留供复核。

八句律诗等已有谱体的整稿提议可用 `repair_poem.py`。它保留原稿、仅调用一次、重新检查并记录前后字位变化，不自动覆盖或把未知当出律；用法和真实失败提议见[整稿修订记录](research/whole-repair-01.md)。


## 双模型创作台（2026-12-03）

在本仓库运行 `powershell -File start-studio.ps1`，沿用 `http://127.0.0.1:8765`。
默认调用当前仓库 RPE-v6 Agent 与服务器 Verseforge-Poet L3-SFT，页面可选择 VFSE-v2 或基础流程。
流程为双方独立起稿、直接对照；作品、模型身份及选择保存于 `var/studio.sqlite3`。
结果左右并排，可单独保留版本；用户的保留操作不会自动写入训练集。
单方失败时保留另一方作品，后续步骤失败时保留已有原稿和评语。

服务器 `qwen_service.py` 仅监听回环端口8790，本地8791通过已校验主机密钥的SSH转发连接。
连接信息及服务令牌保存在被Git忽略的 `var/duel-connection.json`，SSH密码不落盘；隧道断开后自动重连。
重启电脑后若隧道不存在，启动脚本会提示输入一次SSH密码。服务空闲300秒后释放模型显存；下次请求重新加载，显存不足时最多等待180秒。
原有模型API配置优先读取本项目 `.env`，未配置时兼容读取相邻 `poetry-agent/.env`，不复制密钥。
项目隔离依赖为 `var/studio-deps` 下的 PyYAML 6.0.3；推理服务器沿用现有独立Python环境。

本轮验证：双模型与HTTP流程12项测试通过；真实RPE-v6与L3已完成起稿、互审、修订和页面导出。
额外运行的27项原仓库studio/VFSE测试有1项失败：`test_studio_vfse_v2_missing_baseline_corpora_does_not_crash`（归因预期为空但本地语料产生归因）；未为此修改既有风格引擎。

### 流程调整

双模型模式现为双方各生成一版后直接对照，不再发起交叉审稿和二次修订。历史修改记录保留在数据库中，但对照页面及导出仅展示双方初次成稿。词牌自选及其他指定词牌允许创作；无对应自动词谱时标记待核，不强制换成忆江南。

### Qwen Agent模式

Qwen创作方式默认使用仓库Agent，与原模型使用同一套审题、构思、写作及要求核对流程；每步都调用服务器L3模型，记录原始返回与adapter身份，不回退到原模型。可切回“模型直接写作”比较。双方均关闭自动修订。首次加载及长步骤最多等待600秒；协议错误会显示失败并保留原始返回。

### 教师工作台

首页精简为题目输入、两版独立作品、教师指导、人工编辑审定及历史记录。创作设置折叠保留风格引擎和偏好。教师指导调用原模型，只在点击后发起，保留学生原稿与教师独立作品，改定稿单独保存。人工点击收录后，`/api/training/export`导出创作与修改两类JSONL样本；打回或待审内容不导出。导出并不启动训练。旧记录保留。

### 当前方向：原模型 + Gen8古诗适配

停止模型权重训练。首页改为原模型单独创作，默认`g08_classical`：复用Gen8审题、三方向构思、写作及核对流程，独立古典提示词位于`poetry_agent/data/g08-classical-style-prompt.txt`。不复用现代诗禁韵、分节及强行抬升约束。保留原流程对照选项与历史记录，不调用Qwen、不自动修改、不自动训练。启动不再依赖GPU服务或SSH。现有体式支持范围不因提示词扩展而改变。

### 连续对话

“和Agent聊”支持先讨论再创作，也可打开历史作品后直接解释、点评和要求修改。使用同一原模型及Gen8古诗风格上下文。消息与版本持久保存在SQLite的`conversations`表；完整记录保留，模型每轮读取最近20条、约32000字符以内的对话。候选整稿不自动替换作品，点击采用后更新该对话的当前作品并保留原作及旧版；原始创作记录不被覆盖。对话改稿不自称完成格律核验，不生成训练任务。

### 600首真实古典作品参考库

已将服务器`31_gushi_learning_hints_600.md`解析为`poetry_agent/data/classical-reference-600.jsonl`，含600首原作及辅助学习笔记。古诗Gen8审题、写作及连续对话按题检索4首参考，记录引用ID和库哈希。明确标注原作为真实作品，只学习方法，不复制、拼接、近句替换冒充原创；辅助笔记不作为已审定规则。创作结果针对全600首做至少5字整句或连续6字重合提示；对话中命中重合的候选稿不提供采用按钮。检测不是完整抄袭鉴定，不改变权重，不触发训练。

### 缺谱自动查找

创作或对话核验遇到未收录词曲谱时，按牌名向维基文库与中国古典戏曲资料库实际检索，不把完整诗稿发往搜索站。记录资料页版本、原文快照和SHA256，缓存于`var/meter-sources`；单次最多30秒、两份资料，失败保留状态。找到资料不自动代表规则已程序化或作品已合律。连续对话核验支持最近未采用候选稿，句读可按原文标点拆分而不改文字。


### Gen8古诗评审与打磨（当前默认）

默认古诗模式现支持起稿、双席评审、最多两轮打磨及交换顺序比较。页面左右对照原稿与候选，过程折叠；你可保留、采用、合并或打回，意见保存后用于后续上下文校准，不自动训练。原稿与历次修改均保留，文学接受不代替韵律认证。原流程对照仍可选。启动：`python start_dual_studio.py`，打开 http://127.0.0.1:8765/ 。详见 `research/classical-gen8-panel-pilot-20261204/architecture.md`。


#### 评审准则v2：韵律保护与高阶手法

每席必须读取绑定正文的韵律报告，说明依据与改稿保护条件；手法意见列原句、机制、作用及典源状态。优先鼓励用典融典、对写、虚实相生、比兴寄托、移情、反衬及含蓄情景表达，不按数量凑齐，不压低白描。未核典源不冒充已核。

改稿复用`meter_changes.compare_meter`比较同一规则下每个字位：新增冲突阻止自动推荐，已通过字位变待核、原失败变待核、新引入未定字或不可比较谱体均只保留待核候选。无可执行谱时不宣称改后保持合律。文学判断仍单独保存，历史评审不改写。实跑记录在`research/classical-gen8-panel-pilot-20261204/policy-v2/`。


#### 逐轮人工反馈（当前流程）

现在每次只打磨一轮，交付稿件和双席评审后暂停。保存判断及评语后，点击“按我的意见继续下一轮”，新任务继承你选定/合并的稿件、具体意见和父任务ID，重新评审后改写；每轮单独保存，旧稿不覆盖，不自动连跑。加大贴切用典的构思与修改尝试，同时重点检查同一意象的无效重复；有作用的复沓照应可保留并说明。未核典源保持待核，改稿仍受逐字位韵律保护。反馈作用于后续上下文，不训练模型权重。


### 云端批改台部署

本地启动仍为 `python start_dual_studio.py`。云端模板位于 `deploy/studio/`：应用以独立用户在127.0.0.1:8765运行，systemd套接字代理在TCP27提供入口。部署时按实际目录和用户修改模板，将 `.env` 及SQLite数据库保存在仅部署用户可读写的共享目录，不提交到仓库。

设置 `VERSEFORGE_PUBLIC_ORIGIN` 为实际完整访问源（含非标准端口），`VERSEFORGE_ACCESS_PASSWORD_HASH` 为独立网页口令的PBKDF2-SHA256值；云端开启口令后，登录前不能读取稿件API。服务启动示例：`python web_server.py --port 8765 --database /path/to/shared/studio.sqlite3`。直接公网监听还须显式配置口令、访问源及 `--host 0.0.0.0`。防火墙只放行实际使用的入口端口。模板目前为HTTP入口；需要HTTPS时另配可信证书和代理，并将访问源改为HTTPS。

逐轮评审每次交稿后暂停；保存判断或仅保存修改意见后再启动下一轮。模型JSON仅对“已知扩展字段前提前闭合最外层对象”做无损结构修复，其他错误仍保留失败记录，不丢弃多余内容冒充通过。
