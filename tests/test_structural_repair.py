import unittest
from poetry_agent.structural_repair import duplicated_terminal_proposal


class StructuralRepairTests(unittest.TestCase):
    def test_extra_terminal_duplicate_is_only_proposed_then_needs_review(self):
        poem={'lines':['一笑同呵十指寒寒。']}
        r=duplicated_terminal_proposal(poem,[7])
        self.assertEqual(r['poem']['lines'],['一笑同呵十指寒。'])
        self.assertEqual(poem['lines'],['一笑同呵十指寒寒。'])
        self.assertTrue(r['requires_fresh_review'])
    def test_valid_repetition_is_untouched(self):
        self.assertIsNone(duplicated_terminal_proposal({'lines':['山山']},[2]))
    def test_ambiguous_extra_character_is_not_deleted(self):
        self.assertIsNone(duplicated_terminal_proposal({'lines':['山川月']},[2]))
    def test_mixed_other_errors_prevent_partial_unjustified_repair(self):
        self.assertIsNone(duplicated_terminal_proposal({'lines':['山山','川川月']},[1,1]))


if __name__=='__main__':unittest.main()
