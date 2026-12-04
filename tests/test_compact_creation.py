import copy,json,unittest
from poetry_agent.compact_creation import writer_input
from poetry_agent.qijue_profiles import specification
from tests.test_classical_concepts import PLAN


class CompactCreationTests(unittest.TestCase):
    def test_projection_keeps_expression_and_verified_sources_without_fixed_scene_outline(self):
        topic={'prompt':'送友求学，正文不得出现故乡','requirements':['正文不得出现故乡'],
            'task':{'genre':'qijue'}}
        plan=copy.deepcopy(PLAN);plan['movement']='OUTLINE-SENTINEL'
        sources={'a':{'text':'已核典源原文'}}
        original=copy.deepcopy(plan)
        payload=writer_input(topic,plan,sources,specification('ping_rhyme'))
        self.assertEqual(payload['original_prompt'],topic['prompt'])
        self.assertEqual(payload['requirements'],topic['requirements'])
        self.assertEqual(payload['sources'],sources)
        self.assertEqual(payload['prewriting']['expression_center'],plan['method_layout']['expression_center'])
        self.assertEqual(payload['prewriting']['allusion_load'],plan['allusion_load'])
        self.assertNotIn('OUTLINE-SENTINEL',json.dumps(payload))
        self.assertEqual(plan,original)

if __name__=='__main__':unittest.main()
