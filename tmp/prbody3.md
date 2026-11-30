## 这个 PR 是什么

把 VERSEFORGE 的独立实验模块 `experiments/reverse_prompt_engineering/`（EMNLP 2025 RPE-GA 的中文诗歌改造）连同 `REReport.md` 交付回原仓库。不修改原有创作工作流、不训练/微调、不访问权重或梯度。

31 个文件、约 9.6k 行：

- 代码：初始种群、生成、确定性风格指标、匿名 LLM 评审、差异分析、LLM 变异、父代+子代选择、确认重评、缓存、预算上限、断点续跑、checkpoint、A/B/C 对照、报告与 Prompt 独立输出
- 测试：单元 + Mock 端到端（21 个）
- 文档：`README.md`、`METHOD_ADAPTATION.md`、`REReport.md`（实施过程、验证方式、负结果、费用、未完成事项）
- `research/haizi/`：实验所用海子参考篇目选择、manifest、覆盖报告与采集脚本（全文仍在被忽略的 `var/`）

## 运行产物没有进这个 PR

真实 DeepSeek 运行产物（cache、逐代种群、evaluations、mutations、checkpoints、ledger、日志，约 110MB / 522 文件）保留在 fork 的 `main` 分支：

`experiments/reverse_prompt_engineering/runs/`

这样 PR 只含代码与报告，可正常 review。需要产物的话我可以另开分支或打包提供。

## 当前真实结果（`live-haizi-expanded-progression-01`）

10 个独立测试题目、15 首参考、13 首留出，三组同题目/同参考/同参数、评审匿名：

| 组 | 风格相似度 | 文学质量 | 题意 | 原创 | 格式通过 | 复制率 | 适应度 |
|---|---|---|---|---|---|---|---|
| A 直接点名模仿 | 51.22 | 52.0 | 4.80 | 3.50 | 0.80 | 0 | 44.61 |
| B 一次性反推 Prompt | 55.47 | 60.0 | 5.00 | 4.00 | 0.80 | 0 | 50.15 |
| C RPE-GA 迭代 Prompt | **58.43** | **62.0** | 5.00 | 4.00 | **0.60** | 0 | 46.97 |

> 修正：初版 PR 用的是运行时的 `form_ok_rate`（1.00 / 1.00 / 0.80）。当时格式门只查总行数上限，
> 没有检查 12 行下限、2—4 节、每节 1—6 行。补上检查后离线重算为 0.80 / 0.80 / 0.60，适应度同步下调；
> 排序不变，C 仍未通过硬约束。修复已包含在本 PR（`0fd050a`，`main` 上为 `8082ae4`）：
> `generator.py` 新增 `stanza_shape()` / `requirement_issues()`，并补了 6 个单元测试。

- C 在风格与文学质量上超过 B（+2.96 / +2.0），但 10 首里有 4 首违反题目结构要求（21/23 行、单节 7 行、只有 1 节），按“题目约束优先”的适应度判为不合格，总分低于 B。
- 初查原因：最终 Prompt 有 1241 字、15 条规则，其中“4—8 节、15—40 行”“每节 2—5 行”等绝对结构约束与题目要求直接冲突。
- 成本：1444 次调用、4,986,853 token、约 21.6 分钟；价格未配置，未折算金额。

## 结论边界

- `live-haizi-02` 是明确负结果；`live-haizi-expanded-01` 只有单次正向信号；本次长跑 C 未通过格式门槛。
- 目前**没有**“可靠且可复现”的最终 Style Prompt；不宜引用为研究结论。
- 仍需：干净复跑、人类读者判断、跨模型评审、显著性检验。

## 复现（无需付费）

```powershell
python -m unittest discover -s experiments/reverse_prompt_engineering/tests -v
python experiments/reverse_prompt_engineering/run.py --mode mock --run-id pr-check
```


