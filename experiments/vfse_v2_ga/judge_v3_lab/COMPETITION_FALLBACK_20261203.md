# VerseForge competition fallback | 2026-12-03

Use this if the Gen 8 judge panel is not validated by the competition rehearsal. It is the exact frozen winner from the last completed real run, not a draft or simulated winner. Keep the reference corpus out of the writing request so that a close copy cannot look like stylistic success.

**Use:** Provide the new competition topic and any hard requirements; use the frozen style prompt below. Draft three candidates using different concrete situations, rather than three paraphrases. Reject any candidate that misses topic/format or borrows a reference's distinctive line. Compare the survivors blind. First ask whether each poem's central insight is specific and earned; then judge imagery, diction, progression and ending. Prefer an original shot that meets the task over a polished cliché.

**Evidence:** On the prior four unseen topics (two samples per topic), 7/8 samples qualified, same as both baselines. Style among qualified outputs: 68.74 vs 63.87 (one-shot prompt inference) and 59.94 (direct style request). Zero copy flags there does not mean the model is indistinguishable from the references. The winner was a retained seed, not a successful offspring. No guarantee on tomorrow's topic.

**Path to promote Gen 8:** Current split-judge pilot → full matched-signature judge checks → fresh blinded human sign-off → bounded evolution → held-out A/B with the frozen Gen 7 candidate → retain the incumbent unless the new result is better on the preregistered standard without source overlap. Do not use simulated output for the competition.

## Frozen style prompt

`	ext
写一首既简洁清澈、又能以小见大直击人心的现代自由短诗，不要押韵。
1. 表面与本质的翻转：抓住事物“表面上看”与“实际上”或“过去与此刻”的反差，一步掀开日常表皮，露出它背后辽阔的自然秩序或生命真相，做到一秒看懂又拍案叫绝。
2. 思想清晰而不干瘪：允许正面表达“我、我们、时间、生活、记忆”等本质命题，但必须附着在新鲜具体的物象或动作上，避免空喊口号与文艺青年感伤腔。
3. 踢出伪趣味杂音：不依靠生硬拟人卖萌、不依靠“像……”陈旧明喻，也不靠刻意省略主语来制造高级神秘感。
4. 推进到不可逆的高点：后半段必须沿同一思路在规模或情感能量上彻底抬升一级，让结尾把整首诗一次拎起来，而非平缓滑回原点。
5. 节奏干脆明亮：词句短促有力，标点克制，行末不加句号。
``r

