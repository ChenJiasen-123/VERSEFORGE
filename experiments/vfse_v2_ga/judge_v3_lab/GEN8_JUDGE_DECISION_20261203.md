# Gen 8 judge decision — 2026-12-03

Keep frozen Gen 7. No live Gen 8 run or promotion.

The staged DeepSeek Pro comparison reused the six existing blind drafts, hid
identities/ballots from the model, and judged AB and BA independently. All six
responses validated (including evidence line IDs), but only one of the three
pairs was stable and none had a stable verdict that agreed with the human ballot.
On the recording topic the human rejected both; the model passed both, then
favored whichever poem was first. The one stable choice disagreed with the ballot.
Six calls, 11,590 tokens (10,758 input + 832 output); no draft regeneration/retries.

The offline canary gate explicitly distinguishes unresolved (including a flip or
invalid response) from a genuine tie and from neither. No live code paths changed.
These three reviewed cases are diagnostics, not an untouched acceptance set.

Next evaluation: assess each poem's adequacy alone, using grounded line IDs.
Stop if both fail; give a pairwise judge only two passing poems, and withhold any
preference on order disagreement. Compare that against the legacy judge on the
same human-labelled cases. Before tuning again, reserve an untouched holdout
grouped by prompt topic/source family. Require at least 80% human agreement and
80% order consistency on the blind holdout, with both-fail detection reported
separately and no credit for unresolved cases. Also recheck the existing
human-score correlation and controlled-degradation thresholds. Do not infer
style equivalence or start live evolution from the three-case canary.

