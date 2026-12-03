# VFSE-V2 style evolution and judge calibration

This experiment infers reusable writing instructions from the supplied corpus,
generates independent poems, evaluates them, and evolves the instructions.
Generated text, model judgments, human ratings, and mock results are distinct
forms of evidence. A successful software test does not establish literary quality.

## Judge development

`config_judge_v3.yaml` is a candidate configuration, not an accepted production
judge. Its two independent reviews use actual human preference examples and
candidate-only line IDs, resolved back to exact source text. General polish
cannot compensate for a failed insight gate. Failed and incomplete experiments
are retained rather than reported as improvements.

See [the calibration protocol](judge_v3_lab/README.md) for the frozen dataset,
known limitations, budgeted phases, AB/BA comparisons, and fresh human review.
Live evolution with the new judge modes requires explicit human acceptance
bound to the current rubric, corpus, configuration, and validation evidence.
The review page does not start training.

## Generation profiles

Existing configurations retain their original prompts. The optional
`generation.poetics_profile: source_led` replaces the fixed daylight and zoom
recipe across initialization, writing, analysis, mutation, and crossover with
relations grounded in the supplied material. It currently requires
`generation.expansion_mode: none`, so an older expansion prompt cannot silently
restore the fixed recipe. This profile is experimental and does not by itself
demonstrate an improvement.

## Offline checks

```powershell
python -m unittest discover -s experiments/vfse_v2_ga/tests -t .
python -m unittest tests.test_vfse_v2_integration
```

Run histories include caches, ledgers, checkpoints, and failures for inspection.
Mock runs are labeled and must not be used as evidence of writing quality.
Local authentication, account-balance snapshots, and process-control files are
not needed to reproduce the source code or validation protocol.
