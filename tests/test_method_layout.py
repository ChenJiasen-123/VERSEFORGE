import copy,json,unittest
from unittest.mock import patch
from classical_methods_agent import MethodsEvolution
from experiments.classical_evolution.engine import blind_payload
from poetry_agent.method_layout import validate_layout
from tests.test_classical_concepts import MemoryStore,PLAN


class MethodLayoutTests(unittest.TestCase):
    def test_poem_only_writer_does_not_invent_a_retrospective_layout(self):
        from poetry_agent.core import Task
        from experiments.classical_evolution.engine import task_target
        e=MethodsEvolution.__new__(MethodsEvolution);e.store=MemoryStore();e.sources={}
        e.topic={'prompt':'七绝归书','requirements':['归书']}
        e.task=Task('七绝归书',genre='qijue',qijue_pattern='ping_rhyme')
        e.target=task_target(e.task);e.config={'generation_tokens':6000}
        class Client:
            def json(self,action,system,payload,validate,**kw):
                assert e.store.load('prewriting-child.json')['stage']=='before_verse_call'
                return validate({'title':'fixture','lines':['春山春水春风里']*4})
        e.client=Client()
        with patch('experiments.classical_evolution.engine.known_checks',return_value={'hard_issues':[]}):
            child=e._write('child',0,copy.deepcopy(PLAN))
        self.assertFalse(child['writer_plan_reported'])
        self.assertIsNone(child['layout_adjustment_reported'])
        self.assertEqual(child['plan'],PLAN)
        self.assertEqual(child['change']['status'],'not_requested')
    def test_advanced_methods_are_optional_and_the_list_is_open(self):
        layout=copy.deepcopy(PLAN['method_layout'])
        self.assertEqual(validate_layout(layout,{})['selected'],[])
        layout['opportunities']=[{'method':'新探索的组织方式','fit':'此题的人物关系','gain':'压缩说明'}]
        layout['selected']=[{'method':'新探索的组织方式','role':'使关系更深','organization':'从此人移向彼人','source_ids':[]}]
        self.assertTrue(validate_layout(layout,{})['selected'])
        layout['selected'][0]['source_ids']=['invented']
        with self.assertRaises(ValueError):validate_layout(layout,{})

    def test_later_discovery_need_not_rewrite_the_earlier_opportunity_list(self):
        layout=copy.deepcopy(PLAN['method_layout'])
        layout['selected']=[{'method':'后来想到的虚实相生','gain':'让旧批语进入眼前',
            'organization':'由现在转入旧日，又回到读字的人'}]
        normalized=validate_layout(layout,{})
        self.assertEqual(normalized['selected'][0]['source_ids'],[])
        self.assertEqual(normalized['selected'][0]['role'],'让旧批语进入眼前')
        self.assertEqual(normalized['opportunities'],layout['opportunities'])

    def test_layout_is_saved_before_verse_and_later_method_changes_are_allowed(self):
        e=MethodsEvolution.__new__(MethodsEvolution);e.store=MemoryStore();e.sources={}
        e.topic={'prompt':'旧友归书','task':{'genre':'qijue'},'requirements':['归书']}
        original=copy.deepcopy(PLAN);changed=copy.deepcopy(original)
        changed['method_layout']['opportunities'].append({'method':'虚实相生','fit':'旧批语与眼前重叠','gain':'多一层时间体验'})
        changed['method_layout']['selected']=[{'method':'虚实相生','role':'回看年轻时的自己','organization':'由眼前读字转入旧日发话','source_ids':[]}]
        def write(ident,generation,plan,**kw):
            saved=e.store.load('prewriting-'+ident+'.json')
            self.assertEqual(saved['stage'],'before_verse_call')
            self.assertEqual(saved['plan'],original)
            return {'id':ident,'plan':changed,'poem':{'title':'题','lines':['诗句']}}
        with patch('classical_concept_agent.ConceptEvolution._write',side_effect=write):
            child=e._write('child',0,original)
        self.assertTrue(child['layout_adjustment_reported'])
        self.assertEqual(e.store.load('prewriting-child.json')['plan'],original)
        self.assertNotIn('method_layout',json.dumps(blind_payload(e.topic,[child],{})))

    def test_missing_layout_cannot_be_filled_retrospectively_by_the_writer(self):
        e=MethodsEvolution.__new__(MethodsEvolution);e.sources={};e.topic={'prompt':'归书'};e.store=MemoryStore()
        legacy={k:v for k,v in PLAN.items() if k!='method_layout'}
        with self.assertRaises(ValueError):e._validate_concept_plan(legacy)
        self.assertNotIn('method_layout',e._validate_written_plan(legacy))
        with patch('classical_concept_agent.ConceptEvolution._write') as write:
            with self.assertRaises(ValueError):e._write('child',0,legacy)
        write.assert_not_called()

    def test_informal_later_report_does_not_block_or_fabricate_a_layout(self):
        e=MethodsEvolution.__new__(MethodsEvolution);e.sources={}
        value={**PLAN,'method_layout':{**PLAN['method_layout'],'selected':['虚实相生']}}
        result=e._validate_written_plan(value)
        self.assertNotIn('method_layout',result)
        self.assertEqual(result['layout_adjustment_report']['raw']['selected'],['虚实相生'])


if __name__=='__main__':unittest.main()
