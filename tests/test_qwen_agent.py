import json
import unittest
from poetry_agent.duel import QwenAgentClient, run_duel


class Transport:
    def __init__(self, text='{"title":"题","lines":["正文"]}', finish='stop'):
        self.text, self.finish = text, finish
        self.requests = []

    def request(self, path, data=None, **kwargs):
        if path == '/health':
            return {'model': 'Qwen-L3', 'adapter_sha256': '123'}
        self.requests.append(data)
        return {'text': self.text, 'model': 'Qwen-L3', 'finish_reason': self.finish,
                'adapter_sha256': '123', 'seed': data['seed']}


class AgentTests(unittest.TestCase):
    def test_complete_uses_qwen_and_keeps_raw_step(self):
        t = Transport()
        c = QwenAgentClient(t)
        r = c.complete('返回JSON', '题目', timeout=10)
        self.assertEqual(json.loads(r['content'])['title'], '题')
        self.assertEqual(len(t.requests), 1)
        self.assertEqual(c.calls[0]['response']['adapter_sha256'], '123')

    def test_embedded_verse_breaks_are_split_and_raw_is_retained(self):
        raw = json.dumps({'title': '题', 'lines': ['第一行\n第二行', '第三行\\n第四行']}, ensure_ascii=False)
        c = QwenAgentClient(Transport(raw))
        result = json.loads(c.complete('JSON', '题')['content'])
        self.assertEqual(result['lines'], ['第一行', '第二行', '第三行', '第四行'])
        self.assertEqual(c.calls[0]['response']['text'], raw)

    def test_invalid_json_and_truncation_are_not_hidden(self):
        for t in (Transport('不是JSON'), Transport(finish='length')):
            with self.assertRaises(RuntimeError):
                QwenAgentClient(t).complete('JSON', '题目')

    def test_both_sides_use_same_agent_but_qwen_client_is_injected(self):
        seen = []
        def runner(*args, **kwargs):
            c = kwargs.get('client')
            seen.append(kwargs)
            return {'model': c.model if c else 'api', 'poem': {'title': '题', 'lines': ['正文']}}
        r = run_duel('春天', 'modern', '', qwen=Transport(), original_runner=runner,
                     progress=lambda *args: None, style_mode='g08_original')
        self.assertEqual(r['sides']['qwen']['qwen_mode'], 'agent')
        self.assertTrue(any(isinstance(x.get('client'), QwenAgentClient) for x in seen))
        self.assertTrue(all(x['style_mode'] == 'g08_original' for x in seen))
        self.assertTrue(all(x['allow_revision'] is False for x in seen))


if __name__ == '__main__':
    unittest.main()
