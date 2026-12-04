import json
import unittest
from poetry_agent.duel import parse_poem, run_duel


class Qwen:
    def request(self, path):
        return {'model': 'test-L3', 'adapter_sha256': 'abc123'}

    def generate(self, prompt, seed=42):
        return {'text': '测试题\n\n一行正文\n另一行正文', 'seed': seed}


class Api:
    def complete(self, system, user, **kwargs):
        data = json.loads(user)
        value = {'title': '改稿', 'lines': ['保留好句'], 'revision_note': '只改一处'} if 'peer_review' in data else {'strengths': ['好句'], 'issues': [], 'suggestions': []}
        return {'content': json.dumps(value)}


def original(*args, **kwargs):
    return {'model': 'test-api', 'poem': {'title': '原题', 'lines': ['原稿']}}


class DuelTests(unittest.TestCase):
    def test_no_silent_first_line_loss(self):
        self.assertEqual(parse_poem('第一句\n第二句')['lines'], ['第一句', '第二句'])
        self.assertEqual(parse_poem('**标题**\n\n正文')['title'], '标题')

    def test_direct_comparison_does_not_review_or_revise(self):
        stages = []
        r = run_duel('春天', 'modern', '', qwen_mode='direct', original_runner=original,
            qwen=Qwen(), api_client=Api(), progress=lambda phase, *args: stages.append(phase))
        self.assertEqual(r['sides']['original']['draft']['lines'], ['原稿'])
        self.assertEqual(r['sides']['original']['final']['title'], '原题')
        self.assertNotIn('peer_review', r['sides']['qwen'])
        self.assertNotIn('peer_review', r['sides']['original'])
        self.assertIsNone(r['selected'])
        self.assertNotIn('dual_revising', stages)

    def test_one_side_failure_preserves_other(self):
        def failed(*args, **kwargs):
            raise RuntimeError('API不可用')
        r = run_duel('春天', 'modern', '', qwen_mode='direct', original_runner=failed,
            qwen=Qwen(), api_client=Api(), progress=lambda *args: None)
        self.assertIn('qwen', r['sides'])
        self.assertIn('original', r['errors'])

    def test_review_failure_preserves_draft(self):
        class FailedApi:
            def complete(self, *args, **kwargs):
                raise RuntimeError('审核失败')
        r = run_duel('春天', 'modern', '', qwen_mode='direct', original_runner=original,
            qwen=Qwen(), api_client=FailedApi(), progress=lambda *args: None)
        self.assertEqual(r['sides']['original']['final'], r['sides']['original']['draft'])
        self.assertEqual(r['errors'], {})


if __name__ == '__main__':
    unittest.main()
