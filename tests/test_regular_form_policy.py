import unittest
from poetry_agent.core import Task
from poetry_agent.qijue_policy import unrestricted_regular_policy
from experiments.classical_evolution.engine import known_checks


POEM={'title':'teaching regression','lines':['榕阴送客海云平','负笈东溟趁晓晴',
    '鲲岛青灯参旧说','闽江短烛候新声','嘤鸣不必同栖树','丽泽何曾限一城',
    '异日归来休笑我','重开旧卷待君评']}


class RegularPolicyTests(unittest.TestCase):
    def test_writer_receives_complete_consistent_alternatives_not_only_profile_names(self):
        from poetry_agent.qijue_forms import writing_target
        from poetry_agent.lushi import specification
        reference=specification('qilv','ping_rhyme')
        result=writing_target(reference,genre='qilv',allowed_profiles=['ping_rhyme','ze_rhyme'])
        self.assertNotIn('whole_poem_alternatives',reference)
        self.assertEqual(len(result['whole_poem_alternatives']),2)
        for row in result['whole_poem_alternatives']:
            self.assertEqual(len(row['covered_tones']),8)
            self.assertEqual(row['basic_tones'],specification('qilv',row['id'])['tones'])
            self.assertNotIn(5,row['rhyme_lines_1based'])
        with self.assertRaises(ValueError):writing_target(reference,genre='qilv',allowed_profiles=['unknown'])

    def test_explicit_or_special_form_restrictions_do_not_get_discarded(self):
        for prompt in ('七律平起首句入韵','七律必须押青韵','七律严格基本谱',
                       '七律按PPZZZPP写','七律采用ze_rhyme'):
            self.assertIsNone(unrestricted_regular_policy(prompt,'qilv'))

    def test_unrestricted_prompt_does_not_turn_an_internal_hint_into_a_requirement(self):
        task=Task('七律送友',genre='qilv',lushi_pattern='ping_rhyme')
        strict=known_checks(POEM,task)
        self.assertTrue(strict['hard_issues'])
        self.assertEqual(strict['content_issues'],[])  # A meter repair must not trigger expression rebuilding.
        result=known_checks(POEM,task,meter_policy=unrestricted_regular_policy(task.topic,task.genre))
        self.assertEqual(result['hard_issues'],[])
        self.assertEqual(result['meter']['status'],'unknown')  # Table is never a reading certificate.
        task.forbidden_words=['嘤鸣']
        forbidden=known_checks(POEM,task,meter_policy=unrestricted_regular_policy(task.topic,task.genre))
        self.assertTrue(forbidden['hard_issues']);self.assertTrue(forbidden['content_issues'])


if __name__=='__main__':unittest.main()
