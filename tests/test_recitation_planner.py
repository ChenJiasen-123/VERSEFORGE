import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('recitation_planner', ROOT / 'recitation/scripts/plan_recitation.py')
import sys
sys.path.insert(0, str(ROOT / 'recitation/scripts'))
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)


class RecitationPlannerTests(unittest.TestCase):
    def setUp(self):
        self.poem = {'title': '夜读', 'display_lines': ['摊书夜半眼昏黄'], 'lines': ['摊书夜半眼昏黄']}
        self.plan = {'title': '夜读', 'voice': 'xiamu-poetry', 'lines': [{
            'text': '摊书夜半眼昏黄', 'spoken': '摊书夜半，眼昏黄。',
            'phrasing': ['摊书夜半', '眼昏黄'], 'stress': ['夜半'],
            'role': '低稳进入夜读', 'ending': '韵脚自然收束',
            'register': 'low', 'expression': 'opening'}]}

    def test_rejects_changed_spoken_text_and_spoken_stage_directions(self):
        for spoken in ['摊书夜半，眼昏花。', '摊书／夜半／眼昏黄。']:
            plan = copy.deepcopy(self.plan)
            plan['lines'][0]['spoken'] = spoken
            with self.assertRaises(ValueError):
                planner.check_plan(plan, self.poem)

    def test_rejects_old_take_reuse_and_missing_semantic_group(self):
        for patch in [{'reuse_approved': True}, {'phrasing': ['摊书夜半']}]:
            plan = copy.deepcopy(self.plan)
            plan['lines'][0].update(patch)
            with self.assertRaises(ValueError):
                planner.check_plan(plan, self.poem)

    def test_reads_all_sources_and_requires_review_before_saving(self):
        calls = []
        plan = self.plan
        class Client:
            def complete(self, system, user, **kwargs):
                calls.append(json.loads(user))
                return {'content': json.dumps({'learning_summary': ['语义停连不等于每组换气'], 'plan': plan})}
        with tempfile.TemporaryDirectory() as folder:
            poem = Path(folder) / 'poem.json'
            poem.write_text(json.dumps(self.poem), encoding='utf-8')
            out = Path(folder) / 'delivery.json'
            planner.create_plan(poem, Client(), out)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[1]['stage'], 'review_and_revise')
            self.assertEqual({m['path'] for m in calls[0]['learning_materials']}, set(planner.SOURCES))
            self.assertTrue(all(m['text'] for m in calls[0]['learning_materials']))
            audit = json.loads(out.with_suffix('.learning.json').read_text(encoding='utf-8'))
            self.assertEqual(len(audit['sources']), 5)
            self.assertFalse(audit['audio_listened'])
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                planner.create_plan(poem, Client(), out)


if __name__ == '__main__':
    unittest.main()
