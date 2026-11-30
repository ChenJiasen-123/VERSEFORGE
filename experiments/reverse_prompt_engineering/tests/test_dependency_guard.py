"""Regression tests for the reference-dependency guard.

`前文`/`上文`/`上述` alone do not make a prompt non-standalone: a writing
instruction that says "结尾承接前文的动作" refers to the poem being written.
Only when such a word sits next to an external-material marker ("参考", "作品",
"示例", "所给", ...) is it a real dependency. The guard must stay strict for
unambiguous phrases such as "参考作品" and "所给作品".
"""
from __future__ import annotations

import unittest

from experiments.reverse_prompt_engineering.config import DEFAULTS
from experiments.reverse_prompt_engineering.validation import validate_prompt

RULES = dict(DEFAULTS["prompt_rules"])

BODY = (
    "让声音从一个具体的现场出发，把重量交还给大地与时间。\n"
    "1. 起句落在题目现场的一个具体动作或器物上，第二行起视线跃向更辽阔的尺度。\n"
    "2. 以无标点的自然断行为主，长句与短行交替，单节三到五行。\n"
    "3. 让朴素直陈与一个具象动作并置，由动作承担情绪。\n"
)


def check(extra: str) -> dict:
    return validate_prompt(
        BODY + extra,
        rules=RULES,
        references=[],
        target_name="海子",
        min_chars=120,
        max_chars=1400,
    )


class DependencyGuardTests(unittest.TestCase):
    def test_in_poem_reference_is_allowed(self):
        result = check("4. 结尾承接前文的动作或物象自然落地，留出空白。")
        self.assertTrue(result["ok"], result["errors"])

    def test_above_mentioned_action_is_allowed(self):
        result = check("4. 结尾回收上述动作，不改语义只改重量。")
        self.assertTrue(result["ok"], result["errors"])

    def test_external_reference_near_qianwen_is_rejected(self):
        result = check("4. 参考前文的示例，仿写其用词与断行。")
        self.assertFalse(result["ok"])
        self.assertTrue(any("前文" in e for e in result["errors"]))

    def test_plain_dependency_phrase_still_rejected(self):
        for phrase in ("参考作品", "所给作品", "上面这些", "原作"):
            result = check(f"4. {phrase}的句法与分行可直接照搬。")
            self.assertFalse(result["ok"], phrase)
            self.assertTrue(any(phrase in e for e in result["errors"]), phrase)


if __name__ == "__main__":
    unittest.main()
