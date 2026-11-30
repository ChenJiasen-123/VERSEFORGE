import copy
import unittest
from unittest.mock import patch
from classical_methods_agent import MethodsEvolution
from tests.test_classical_concepts import MemoryStore,PLAN

CLEAR={k:True for k in ('known_hard_clear','requirements_confirmed','allusion_goal_met','parallelism_confirmed')}


class MethodsTests(unittest.TestCase):
    def test_unchanged_revision_keeps_review_body_binding_for_actual_cache_reuse(self):
        from experiments.classical_evolution.store import digest
        e=self.setup_engine();parent=self.candidate()
        parent.update(review_body_sha256=digest(parent['poem']),review_context_sha256='context')
        child={'id':'next','poem':copy.deepcopy(parent['poem']),'plan':copy.deepcopy(PLAN)}
        with patch('classical_concept_agent.ConceptEvolution._write',return_value=child):
            result=e._write('next',1,PLAN,parents=[parent],operator='conservative_revision')
        self.assertEqual(result['review_body_sha256'],digest(result['poem']))
        self.assertEqual(result['review_context_sha256'],'context')
        self.assertEqual(result['review']['id'],'next')

    def test_local_syntax_review_preserves_expression_instead_of_rebuilding_it(self):
        e=self.setup_engine();parent=self.candidate()
        parent['technique_review']={'status':'revise','revision_target':'syntax','problem':'尾联措辞衔接偏直'}
        self.assertEqual(e._operator(parent,1),'diction_revision')
        parent['technique_review']['revision_target']='whole_concept'
        self.assertEqual(e._operator(parent,1),'allusion_rebuild')

    def test_incomplete_method_review_blocks_selection_without_corrupting_art_scores(self):
        from experiments.classical_evolution.engine import gates
        e=self.setup_engine();candidate=self.candidate()
        before=copy.deepcopy(candidate['review'])
        with patch('classical_agent.IndividualEvolution._read',return_value=[candidate]),patch.object(
                e.client,'json',side_effect=ValueError('incomplete citation')):
            result=e._read('read-incomplete',[candidate])[0]
        self.assertEqual(result['review'],{**before,'id':candidate['id']})
        self.assertIsNone(result['technique_review'])
        self.assertFalse(gates(result,{**e.topic,'requirements':[],'task':{'genre':'qijue'}})['technique_confirmed'])

    def test_identical_candidate_texts_share_one_review_not_two_random_scores(self):
        e=self.setup_engine();first=self.candidate();second=copy.deepcopy(first);second['id']='copy'
        first['review_body_sha256']='bound-body'
        with patch('classical_agent.IndividualEvolution._read',return_value=[first]) as whole,patch.object(
                e.client,'json',wraps=e.client.json) as technique:
            result=e._read('read-g01',[first,second])
        self.assertEqual(len(whole.call_args.args[2]),1)
        self.assertEqual(technique.call_count,1)
        self.assertEqual(result[0]['review']['scores'],result[1]['review']['scores'])
        self.assertEqual(result[1]['exact_text_review_shared_from'],first['id'])
        self.assertEqual(result[0]['review_body_sha256'],'bound-body')
        self.assertEqual(result[1]['review_body_sha256'],'bound-body')

    def test_duplicate_phenotypes_do_not_fill_the_survivor_population(self):
        e=self.setup_engine();first=self.candidate();second=copy.deepcopy(first);second['id']='copy'
        different=copy.deepcopy(first);different['id']='different';different['poem']['lines']=['新的诗句']
        with patch('classical_concept_agent.ConceptEvolution._select',side_effect=lambda pool:pool):
            selected=e._select([first,second,different])
        self.assertEqual([p['id'] for p in selected],[first['id'],'different'])

    def test_ineffective_meter_revision_changes_the_next_strategy(self):
        e=self.setup_engine();parent=self.candidate()
        e.store.save('variation-attempts.json',[{'operator':'meter_repair','exact_parent_duplicate':parent['id']}])
        with patch.object(e,'_proposed_operator',return_value='meter_repair'):
            self.assertEqual(e._operator(parent,2),'prosodic_recompose')

    def test_recomposition_of_a_poem_without_allusion_can_add_one_later(self):
        e=self.setup_engine();e.sources={'a':{'text':'典甲'}};p=self.candidate()
        p['review'].update(experience='旧页接续',central_relation={'reading':'纸上与眼前'},
            allusion={'source_id':None,'relation':'未用典','compression':'以动作省略说明'})
        p['technique_review']={'status':'pass','allusion_uses':[]}
        with patch.object(e.client,'json',return_value=PLAN) as replan,patch(
                'classical_concept_agent.ConceptEvolution._write',return_value={}):
            e._write('new',1,PLAN,parents=[p],operator='prosodic_recompose')
        self.assertEqual(replan.call_args.args[2]['supported_relation']['source_ids'],[])
        self.assertNotIn(None,replan.call_args.args[2]['sources'])
        validator=replan.call_args.args[3]
        self.assertIsNone(validator({'plan':PLAN})['source_id'])
        self.assertEqual(validator({'plan':{**PLAN,'source_id':'a','source_ids':['a']}})['source_id'],'a')

    def test_prosodic_recomposition_does_not_discard_the_second_supported_allusion(self):
        from tests.test_classical_concepts import PLAN
        e=self.setup_engine();e.sources={'a':{'text':'典甲'},'b':{'text':'典乙'}}
        p=self.candidate();p['review'].update(experience='相见',central_relation={'reading':'由画及人'},
            allusion={'source_id':'a','relation':'关系甲','compression':'省去甲背景'})
        p['technique_review']={'status':'pass','allusion_uses':[
            {'source_id':'a','relation':'关系甲'},{'source_id':'b','relation':'关系乙'}]}
        with patch.object(e.client,'json',return_value=PLAN) as replan,patch(
                'classical_concept_agent.ConceptEvolution._write',return_value={}):
            e._write('new',1,PLAN,parents=[p],operator='prosodic_recompose')
        self.assertEqual(set(replan.call_args.args[2]['sources']),{'a','b'})
        validator=replan.call_args.args[3]
        with self.assertRaises(ValueError):validator({'plan':{**PLAN,'source_id':'a'}})
        accepted=validator({'plan':{**PLAN,'source_id':'b','source_ids':['b','a']}})
        self.assertEqual(accepted['source_ids'],['b','a'])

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
        rebuilt={**PLAN,'allusion_load':'反用绝弦'}
        with patch.object(e.client,'json',return_value=rebuilt) as replan,patch('classical_concept_agent.ConceptEvolution._write',return_value={}) as write:
            child=e._write('new',1,{},parents=[p],operator='prosodic_recompose',problem='OLD-VERSE-SENTINEL')
        self.assertEqual(write.call_args.kwargs['parents'],())
        self.assertNotIn('OLD-VERSE-SENTINEL',write.call_args.kwargs['problem'])
        self.assertEqual(write.call_args.args[2],rebuilt)
        self.assertEqual(replan.call_args.args[2]['supported_relation']['source_relation'],'反用绝弦')
        self.assertEqual(child['parent_ids'],[p['id']])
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
            child=e._write('g01-m0',1,PLAN,parents=[parent],operator='allusion_rebuild',problem='典语重复')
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
    def test_method_failure_keeps_scores_and_changes_revision_operator(self):
        e=self.setup_engine();p=self.candidate()
        with patch('classical_agent.IndividualEvolution._read',return_value=[p]):r=e._read('read-g00',[p])[0]
        self.assertEqual(r['review']['scores']['expression'],4)
        self.assertEqual(r['review']['scores']['diction'],4)
        self.assertEqual(r['technique_review']['status'],'revise')
        self.assertEqual(e._operator(r,1),'allusion_rebuild')
        self.assertNotIn('plan',e.client.payload);self.assertNotIn('title',e.client.payload)
    def test_failed_method_reader_is_not_optimistic_pass(self):
        e=self.setup_engine(fail=True);p=self.candidate()
        with patch('classical_agent.IndividualEvolution._read',return_value=[p]):r=e._read('read-g00',[p])[0]
        from experiments.classical_evolution.engine import gates
        self.assertIsNone(r['technique_review'])
        self.assertFalse(gates(r,{**e.topic,'requirements':[],'task':{'genre':'qijue'}})['technique_confirmed'])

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
        with patch('classical_concept_agent.ConceptEvolution._write',return_value={'poem':p['poem']}) as write:
            e._write('child',1,PLAN,parents=[p],operator='conservative_revision',problem='局部待核')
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
