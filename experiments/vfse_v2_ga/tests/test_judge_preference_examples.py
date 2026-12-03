import unittest

from experiments.vfse_v2_ga.judge_preference_examples import select_examples, validate_comparison


class PreferenceExamplesTests(unittest.TestCase):
    def setUp(self):
        self.anchors = [
            dict(title="同题", text="目标诗", user_rating=5, explanation="开发者解读"),
            dict(title="同题", text="另一首失败写法", user_rating=1),
            dict(title="高分", text="另一首成功写法", user_rating=5),
            dict(title="原作", text="受控改写原作", user_rating=5),
        ]

    def test_self_and_controlled_original_excluded_but_same_title_contrast_retained(self):
        examples = select_examples(self.anchors, dict(text="目标诗"), ["受控改写原作"])
        self.assertEqual([a["label"] for a in examples], ["A02", "A03"])
        self.assertNotIn("explanation", examples[0])
        self.assertIn("developer_interpretation", examples[0])

    def test_missing_fabricated_or_reversed_comparisons_fail(self):
        examples = select_examples(self.anchors, dict(text="目标诗"))
        self.assertTrue(validate_comparison({}, examples))
        for high, low in (("A99", "A02"), ("A02", "A03")):
            self.assertTrue(validate_comparison(dict(preference_comparison=dict(
                high_anchor=high, low_anchor=low, explanation="关系不同")), examples))
        self.assertEqual(validate_comparison(dict(preference_comparison=dict(
            high_anchor="A03", low_anchor="A02", explanation="比较有效关系")), examples), [])
