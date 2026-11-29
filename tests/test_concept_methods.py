import copy
import unittest
from unittest.mock import patch

from classical_concept_agent import ConceptEvolution, concept_rank
from classical_methods_agent import MethodsEvolution
from poetry_agent.concept_methods import validate_method_plans
from tests.test_classical_concepts import MemoryStore, PLAN


class MethodPlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = {**PLAN,'source_id':'juexian'}
        self.candidates = [{'id':'a','plan':self.plan}]
        self.sources = {'juexian':{'text':'伯牙破琴絕弦，終身不復鼓琴'}}
        self.row = {'id':'a','status':'supported','plan_field':'movement',
            'plan_quote':self.plan['movement'],'mechanism':'绝弦关系反用',
            'source_id':'juexian','source_quote':'伯牙破琴絕弦',
            'compression':'知音死亡后停奏','present_increment':'眼前交给初学者',
            'problem':'无','next_move':'试写并让正文证明'}

    def test_source_and_plan_cannot_be_invented_by_critic(self):
        for changed in ({'source_quote':'伯牙赠琴给女儿'}, {'plan_quote':'计划没有的声响'},
                        {'source_id':None}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_method_plans({'reviews':[{**self.row,**changed}]},self.candidates,self.sources)

    def test_no_allusion_is_allowed_unless_required(self):
        candidates = [{'id':'a','plan':{**self.plan,'source_id':None}}]
        row = {**self.row,'source_id':None,'source_quote':''}
        self.assertEqual(validate_method_plans({'reviews':[row]},candidates,{},False)['a']['status'],'supported')
        self.assertEqual(validate_method_plans({'reviews':[row]},candidates,{},True)['a']['status'],'revise')

    def test_content_supported_but_decorative_method_cannot_survive(self):
        engine = MethodsEvolution.__new__(MethodsEvolution)
        engine.topic = {'prompt':'修琴师赠琴'}; engine.sources = self.sources; engine.store = MemoryStore()
        population = [{'id':'g0','plan':self.plan,'review':{'score':4,
            'checks':[{'dimension_id':'d1','status':'supported','reason':'切题'}],
            'problem':'无','suggestion':'保留'}}]
        row = self.row
        class Client:
            def json(self,action,system,payload,validate,**kwargs):
                return validate({'reviews':[{**row,'id':payload['candidates'][0]['id'],
                    'status':'revise','problem':'重讲原故事，无当下增量','next_move':'改变关系'}]})
        engine.client = Client()
        with patch.object(ConceptEvolution,'_concept_read',return_value=copy.deepcopy(population)):
            result = engine._concept_read('read',population,[])
        self.assertFalse(concept_rank(result[0])[0])
        self.assertEqual(result[0]['review']['score'],1)
        self.assertIn('改变关系',result[0]['review']['suggestion'])
        self.assertIn('method-plans-read.json',engine.store.records)


if __name__ == '__main__': unittest.main()
