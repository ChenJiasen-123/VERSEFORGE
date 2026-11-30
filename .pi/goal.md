目标只有一个：找到一个真正好的中文诗歌 Style Prompt。

“好”的定义：
1. 在从未参与优化的留出诗和独立测试题目上，稳定接近目标诗人的语言、句法、分行、意象、情感和篇章推进。
2. 遵守题目、体裁、行数、分节等硬要求，不靠违反格式换取风格分。
3. 在 A/B/C 对照中至少稳定超过 B（一次性反推），并且最好超过 A（直接点名模仿）；单次正向结果不算成功。
4. Prompt 不应靠 15 条、1200 字的过拟合约束取胜；要短、可复用，换题目仍然有效。
5. 结论必须区分：已实现 / 已用 Mock 验证 / 真实 API 单次结果 / 可复现结论。

每轮只做一件最有助于找好 Prompt 的事。优先级：
- 用当前 compact 配置跑受控实验：题目约束优先、Prompt 长度惩罚、max_prompt_chars=1000、confirmation_top_k=5、每 5 代 checkpoint。
- 检查 C 是否在 clean validation 中稳定超过 B；如果低于 B，继续变异/调整评价，不宣布成功。
- 更新 ledger、checkpoint、report 和最终 Prompt 文件。

预算：
- 用户已明确说先不管预算上限；不因预算主动停止。
- 仍然记录每次调用的 ledger 和累计 token，并在阶段报告里写清楚。
- 只有用户明确叫停才整体停止。

## 当前阻塞（2026-11-26）

- DeepSeek API 返回 **HTTP 402：余额不足**，真实调用已停止。
- compact 长跑停在 `live-haizi-compact-01` 第 5 代，已有 `checkpoints/gen_005/`；累计 373 次调用 / 1,210,295 token。
- 自动推进已暂时关闭，避免反复 402。
- 充值或更换有效 key 后：先更新 `.env`，再执行
  `python experiments/reverse_prompt_engineering/run.py --mode live --authorize-spend --resume --run-id live-haizi-compact-01`
  并重新开启 `.pi/goal-state.json` 的 `enabled: true`。
- 不要用 Mock 结果替代真实调用，也不要在 402 时伪造进展。
