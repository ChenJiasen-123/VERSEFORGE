import copy
import unittest
from unittest.mock import patch

from classical_concept_agent import ConceptEvolution, concept_rank
from classical_methods_agent import MethodsEvolution
from poetry_agent.concept_methods import validate_method_plans
from tests.test_classical_concepts import MemoryStore, PLAN


class MethodPlanTests(unittest.TestCase):
    def test_multiple_sources_can_use_given_references_without_mutating_raw_report(self):
        self.sources['other']={'text':'次典原文。'}
        plan={**self.plan,'source_ids':['juexian','other']}
        row={**self.row,'source_evidence_id':'juexian:s1','source_quote':'',
            'source_checks':[{'source_id':sid,'source_evidence_id':sid+':s1',
                'status':'supported','role':'各典分担关系'} for sid in ('juexian','other')]}
        raw=copy.deepcopy(row)
        result=validate_method_plans({'reviews':[row]},[{'id':'a','plan':plan}],self.sources)['a']
        self.assertEqual(result['source_checks'][1]['source_quote'],'次典原文。')
        self.assertEqual(row,raw)
        row['source_checks'][0]['source_evidence_id']='other:s1'
        with self.assertRaises(ValueError):
            validate_method_plans({'reviews':[row]},[{'id':'a','plan':plan}],self.sources)

    def test_layout_quote_is_checked_at_the_actual_nested_string(self):
        self.row.update(plan_field='method_layout.opportunities.0.gain',
            plan_quote=self.plan['method_layout']['opportunities'][0]['gain'])
        self.assertEqual(validate_method_plans({'reviews':[self.row]},self.candidates,self.sources)['a']['status'],'supported')
        self.row['plan_field']='method_layout.opportunities.7.gain'
        with self.assertRaises(ValueError):validate_method_plans({'reviews':[self.row]},self.candidates,self.sources)

    def test_multi_source_plan_survives_validation_and_requires_each_source_review(self):
        from experiments.classical_evolution.protocol import validate_plan
        self.sources['other']={'text':'次典原文'}
        plan=validate_plan({**self.plan,'source_ids':['juexian','other']},self.sources)
        self.assertEqual(plan['source_ids'],['juexian','other'])
        candidates=[{'id':'a','plan':plan}]
        with self.assertRaises(ValueError):validate_method_plans({'reviews':[self.row]},candidates,self.sources)
        self.row['source_checks']=[{'source_id':sid,'source_quote':text,'status':'supported','role':'分担背景与关系'}
            for sid,text in [('juexian','伯牙破琴絕弦'),('other','次典原文')]]
        self.assertEqual(validate_method_plans({'reviews':[self.row]},candidates,self.sources)['a']['status'],'supported')
        with self.assertRaises(ValueError):validate_plan({**plan,'source_ids':['other','juexian']},self.sources)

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
