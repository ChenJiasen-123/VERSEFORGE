import unittest
from poetry_agent.core import Task, Poem, check
from poetry_agent.studio import interpret, interpret_modular, final_meter
from tests.test_studio import Client, brief


class OpenCiTests(unittest.TestCase):
    def test_open_ci_keeps_other_forms_and_skips_wrong_yijiangnan_shape(self):
        task = Task('琵琶声', genre='ci', ci_open=True)
        poem = Poem('鹧鸪天·听琵琶', ['弦上春声到小楼，', '灯前旧事逐江流。'] * 4)
        self.assertEqual(check(poem, task), [])
        self.assertIsNone(final_meter({'title': poem.title, 'lines': poem.lines}, task))

    def test_standard_interpreter_allows_self_selected_ci(self):
        prompt = '填一首词，词牌自选，写琵琶声。'
        client = Client([brief(genre='ci', topic='琵琶声', pattern=None)])
        _, task = interpret(prompt, 'auto', '', None, client)
        self.assertEqual(task.genre, 'ci')
        self.assertTrue(task.ci_open)
        self.assertIsNone(task.ci_profile)
        self.assertIn(prompt, task.extra_requirements)

    def test_modular_interpreter_does_not_bind_other_cipai_to_yijiangnan(self):
        client = Client([brief(genre='ci', topic='听琵琶', pattern=None)])
        _, task = interpret_modular('填一首水调歌头，写琵琶声。', 'auto', '', None,
                                   client, expansion_mode='native_studio', style_mode='rpe_v6')
        self.assertTrue(task.ci_open)
        self.assertIsNone(task.ci_profile)

    def test_exact_named_profile_still_checked(self):
        prompt = '按白香词谱李煜例作填忆江南。'
        client = Client([brief(genre='ci', topic='春景', pattern=None)])
        _, task = interpret(prompt, 'auto', '', None, client)
        self.assertFalse(task.ci_open)
        self.assertEqual(task.ci_profile, 'baixiang_yijiangnan_liyu')
        self.assertTrue(check(Poem('忆江南', ['春风'] * 5), task))

    def test_open_ci_cannot_disable_other_genre_checks(self):
        with self.assertRaises(ValueError):
            Task('题', genre='modern', ci_open=True)


if __name__ == '__main__':
    unittest.main()
