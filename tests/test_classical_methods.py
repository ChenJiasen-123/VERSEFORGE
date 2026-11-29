import copy
import unittest
from unittest.mock import patch
from classical_methods_agent import MethodsEvolution
from tests.test_classical_concepts import MemoryStore

CLEAR={k:True for k in ('known_hard_clear','requirements_confirmed','allusion_goal_met','parallelism_confirmed')}


class MethodsTests(unittest.TestCase):
    def test_widespread_meter_conflicts_recompose_without_copying_parent_verse(self):
        e=self.setup_engine();p=self.candidate();p['technique_review']={'status':'pass'}
        p['poem']['lines']=['OLD-VERSE-SENTINEL']
        p['review'].update(central_relation={'status':'clear','reading':'退场仍有牵挂'},
            experience='罢渡不是决绝',allusion={'source_id':'juexian','relation':'反用绝弦','compression':'失去回应后的选择'})
        p['review']['scores']['diction']=2
        p['checks']={'meter':{'findings':[{'kind':'tone','status':'failed','line':i//2+1} for i in range(4)]}}
        with patch('classical_methods_agent.gates',return_value={**CLEAR,'known_hard_clear':False}):
            self.assertEqual(e._operator(p,1),'prosodic_recompose')
        e.sources={'juexian':{'text':'典源'}}
        with patch.object(e.client,'json',return_value={'allusion_load':'反用绝弦'}) as replan,patch('classical_concept_agent.ConceptEvolution._write',return_value={}) as write:
            child=e._write('new',1,{},parents=[p],operator='prosodic_recompose',problem='OLD-VERSE-SENTINEL')
        self.assertEqual(write.call_args.kwargs['parents'],())
        self.assertNotIn('OLD-VERSE-SENTINEL',write.call_args.kwargs['problem'])
        self.assertEqual(write.call_args.args[2],{'allusion_load':'反用绝弦'})
        self.assertEqual(replan.call_args.args[2]['supported_relation']['source_relation'],'反用绝弦')
        self.assertEqual(child['parent_ids'],[p['id']])
        from tests.test_classical_concepts import PLAN
        valid={**PLAN,'source_id':'juexian'}
        validate=replan.call_args.args[3]
        self.assertEqual(validate({'plan':valid})['source_id'],'juexian')
        with self.assertRaises(ValueError):validate({'plan':{**valid,'source_id':None}})
        p['checks']['meter']['findings']=[{'kind':'tone','status':'unknown','line':1}]*8
        with patch('classical_methods_agent.gates',return_value={**CLEAR,'known_hard_clear':False}),patch(
                'classical_agent.IndividualEvolution._operator',return_value='meter_repair'):
            self.assertEqual(e._operator(p,1),'meter_repair')

    def test_expressive_parent_gets_repair_opportunity_but_never_bypasses_final_gate(self):
        from experiments.classical_evolution.engine import eligible, rank_key
        e=self.setup_engine();e.topic.update(requirements=['用典'],task={'genre':'qijue'})
        expressive={'id':'expression','poem':{'title':'','lines':['试作']},
            'checks':{'hard_issues':['meter conflict'],'meter':{'status':'failed'}},
            'technique_review':{'status':'pass'},'review':{
                'requirements':[{'id':'r1','status':'satisfied'}],
                'central_relation':{'status':'clear'},'allusion':{'supported':True},
                'scores':{'expression':3,'progression':3,'diction':2,'allusion':3}}}
        tidy=copy.deepcopy(expressive);tidy['id']='tidy'
        tidy['checks']={'hard_issues':[],'meter':{'status':'unknown'}}
        tidy['technique_review']['status']='revise'
        tidy['review']['allusion']['supported']=False
        tidy['review']['scores']['expression']=1
        self.assertGreater(rank_key(tidy,e.topic),rank_key(expressive,e.topic))
        self.assertGreater(e._rank_key(expressive),e._rank_key(tidy))
        self.assertFalse(eligible(expressive,e.topic))
        cleared=copy.deepcopy(expressive);cleared['id']='cleared';cleared['checks']=tidy['checks']
        self.assertTrue(eligible(cleared,e.topic))
        self.assertGreater(e._rank_key(cleared),e._rank_key(expressive))

    def test_whole_rebuild_hides_parent_verse_but_preserves_lineage(self):
        e=self.setup_engine();parent=self.candidate()
        with patch('classical_concept_agent.ConceptEvolution._write',return_value={'parent_ids':[]}) as write:
            child=e._write('g01-m0',1,{},parents=[parent],operator='allusion_rebuild',problem='典语重复')
        self.assertEqual(write.call_args.kwargs['parents'],())
        self.assertEqual(child['parent_ids'],['g00-i0'])
    def setup_engine(self,fail=False):
        e=MethodsEvolution.__new__(MethodsEvolution);e.topic={'prompt':'新题','allusion_required':True};e.sources={};e.store=MemoryStore()
        class Client:
            def json(self,action,system,payload,validator,**kwargs):
                self.payload=payload
                if fail:raise RuntimeError('failed reader')
                return {'status':'revise','problem':'典名后又重复解释背景'}
        e.client=Client();return e
    def candidate(self):return {'id':'g00-i0','poem':{'title':'标题解释','lines':['故友遗琴久不弹']},
        'plan':{'experience':'作者声称很好'},'review':{'scores':{'expression':4,'diction':4,'progression':4},
        'central_relation':{'status':'clear'},'problem':'原评无问题','decision':'keep'}}
    def test_method_failure_changes_selection_scores_and_operator(self):
        e=self.setup_engine();p=self.candidate()
        with patch('classical_agent.IndividualEvolution._read',return_value=[p]):r=e._read('read-g00',[p])[0]
        self.assertEqual(r['review']['scores']['expression'],1)
        self.assertEqual(r['review']['scores']['diction'],1)
        self.assertEqual(e._operator(r,1),'allusion_rebuild')
        self.assertNotIn('plan',e.client.payload);self.assertNotIn('title',e.client.payload)
    def test_failed_method_reader_is_not_optimistic_pass(self):
        e=self.setup_engine(fail=True);p=self.candidate()
        with patch('classical_agent.IndividualEvolution._read',return_value=[p]):r=e._read('read-g00',[p])[0]
        self.assertIsNone(r['technique_review']);self.assertEqual(r['review']['decision'],'revise')

    def test_planning_dimensions_do_not_become_a_second_body_veto(self):
        e=self.setup_engine();p=self.candidate()
        with patch('classical_agent.IndividualEvolution._read',return_value=[p]) as original,patch(
            'classical_concept_agent.ConceptEvolution._read',side_effect=AssertionError('advisory FIT must not gate verse')) as advisory:
            e._read('read-g00',[p])
        original.assert_called_once();advisory.assert_not_called()

    def test_valid_method_does_not_force_rebuild_for_missing_advisory_fit(self):
        e=self.setup_engine();p=self.candidate();p['technique_review']={'status':'pass'}
        p['review']['decision']='revise'
        with patch('classical_methods_agent.gates',return_value=CLEAR),patch('classical_agent.IndividualEvolution._operator',return_value='diction_revision') as original:
            operator=e._operator(p,1)
        self.assertEqual(operator,'diction_revision');original.assert_called_once_with(e,p,1)

    def test_coherent_parent_with_positive_review_is_not_rebuilt_for_lower_scores(self):
        e=self.setup_engine();p=self.candidate();p['technique_review']={'status':'pass'}
        p['review']['scores'].update(expression=3,diction=2)
        with patch('classical_methods_agent.gates',return_value=CLEAR):
            self.assertEqual(e._operator(p,1),'conservative_revision')
        self.assertEqual(p['review']['decision'],'keep')

    def test_conservative_revision_keeps_parent_verse_and_requires_actual_gain(self):
        e=self.setup_engine();p=self.candidate()
        with patch('classical_concept_agent.ConceptEvolution._write',return_value={}) as write:
            e._write('child',1,{},parents=[p],operator='conservative_revision',problem='局部待核')
        self.assertEqual(write.call_args.kwargs['parents'],[p])
        self.assertIn('可以保持原文',write.call_args.kwargs['problem'])
        self.assertIn('局部待核',write.call_args.kwargs['problem'])

    def test_new_priority_does_not_hide_hard_failures_or_broken_language(self):
        e=self.setup_engine();p=self.candidate();p['technique_review']={'status':'pass'}
        p['review']['scores'].update(expression=2,diction=1)
        with patch('classical_methods_agent.gates',return_value=CLEAR),patch(
            'classical_agent.IndividualEvolution._operator',return_value='diction_revision'):
            self.assertEqual(e._operator(p,1),'diction_revision')
        p['review']['scores']['diction']=3
        with patch('classical_methods_agent.gates',return_value={**CLEAR,'known_hard_clear':False}),patch(
            'classical_agent.IndividualEvolution._operator',return_value='meter_repair'):
            self.assertEqual(e._operator(p,1),'meter_repair')


if __name__=='__main__':unittest.main()
