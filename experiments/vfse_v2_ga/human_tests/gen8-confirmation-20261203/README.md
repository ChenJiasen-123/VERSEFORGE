# G08 最终复验：人工测试数据

对应 [GEN8_REVIEW 第 5 节](https://github.com/Linza527o/VERSEFORGE/blob/d6551c57fc1c9c3e4b76c989309610ba8e267e9f/experiments/vfse_v2_ga/GEN8_REVIEW.md#5-实时生成样诗与逐首诊断)。本目录只收录 2026-12-03 的四题最终复验，不混入措辞对比、开放批改或仍未揭盲的实验。

- `protocol.json`：题目、候选版本和场景扩写提示词的校验值，以及事前判读条件。
- `drafts.json`：盲评使用的八首原稿，保留分行，附格式检查结果。
- `review_key.json`：逐题 A/B 对照。`core` 为 G08 原版，`parent` 为 G07。
- `ballot.json`：一份去身份的人类盲票，保留整首选项、保留项和未填的审题偏好；不包含自由文本或账户信息。
- `tally.json`：按 A/B 映射复算的结果。两首都不选不计为任何一方胜场；格式合格不等于人工保留。

复算：按题用 `review_key.json` 映射 `ballot.json` 的 `vote` 和 `keep`，分别累计整体偏好和保留数；`neither` 单列。这份数据只有四道题和一份盲票，不能用来估计评审者间一致性。
