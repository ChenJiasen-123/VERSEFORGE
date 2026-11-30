import unittest
from poetry_agent.classical_creation import SYSTEM,poem_system,BRIEF,EXAMPLES


class PoemModeTests(unittest.TestCase):
    def test_single_contract_preserves_actual_creative_materials(self):
        value=poem_system(genre='qilv')
        self.assertTrue(value.startswith(BRIEF))
        self.assertIn(EXAMPLES,value)
        self.assertNotIn('"plan":',value)
        self.assertNotIn('"change":',value)
        self.assertIn('八句、每句七字',value)
        self.assertIn('写作、改稿可增加、替换或撤掉手法',value)
        self.assertIn('颔联与颈联',value)
        self.assertIn('"plan":',SYSTEM)  # Existing evolutionary writer contract retained.


if __name__=='__main__':unittest.main()
