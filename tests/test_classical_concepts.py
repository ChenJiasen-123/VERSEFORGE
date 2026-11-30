import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from classical_concept_agent import (ConceptEvolution, validate_contract,
    validate_judgments, restrict_fit)
from experiments.classical_evolution.store import digest

DIMENSIONS=[{'id':'d1','quote':'搬书','role':'书在人之间传递','replacement_applicable':True}]
PLAN={k:'书在人之间递过，小店的搬迁成为共同劳动。'+k for k in
      ('experience','movement','perspective','allusion_load','omit','present_detail','risk')}
PLAN['source_id']=None
PLAN['method_layout']={'expression_center':'共同搬书中的关系',
    'opportunities':[{'method':'对面落笔','fit':'从接书者感知出发','gain':'让共同劳动中的关系可感'}],
    'selected':[],'choice_reason':'先以递书动作承载关系，手法作为可用路径不强配'}


class MemoryStore:
    def __init__(self):self.records={}
    def load(self,key):return copy.deepcopy(self.records.get(key))
    def save(self,key,value):self.records[key]=copy.deepcopy(value)


class ConceptClient:
    def __init__(self):self.actions=[]
    def json(self,action,system,payload,validate,**kwargs):
        self.actions.append((action,copy.deepcopy(payload)))
        if action=='concept-seeds':
            value={'plans':[{**PLAN,'experience':str(i)+PLAN['experience']} for i in range(3)]}
        elif action.startswith('concept-offspring'):
            value={'children':[{'id':o['id'],'plan':{**PLAN,'experience':o['id']+'另一路径'}} for o in payload['operations']]}
        else:
            # Reject one seed; rejected paths must not reach writing merely to fill3.
            value={'reviews':[{'id':c['id'],'score':1 if i==0 else 3,
                'checks':[{'dimension_id':'d1','status':'partial' if i==0 else 'supported','reason':'实际方案判断'}],
                'problem':'缺口或无','suggestion':'改变路径'} for i,c in enumerate(payload['candidates'])]}
        return validate(value)


class ConceptTests(unittest.TestCase):
    def test_explicit_no_problem_is_allowed_only_for_supported_body_review(self):
        row={'id':'a','checks':[{'dimension_id':'d1','status':'supported',
            'evidence_ids':['p1'],'reason':'关系相容'}],'experience':'搬书','problem':''}
        args=([{'id':'a'}],DIMENSIONS)
        self.assertEqual(validate_judgments({'reviews':[row]},*args,bodies={'a':{'p1':'递书'}})['a']['problem'],'')
        row['checks'][0]['status']='partial'
        with self.assertRaises(ValueError):
            validate_judgments({'reviews':[row]},*args,bodies={'a':{'p1':'递书'}})
        row['checks'][0]['status']='supported';del row['problem']
        with self.assertRaises(ValueError):
            validate_judgments({'reviews':[row]},*args,bodies={'a':{'p1':'递书'}})

    def test_contract_cannot_invent_requirements_without_prompt_quote(self):
        self.assertEqual(validate_contract({'dimensions':DIMENSIONS},'街坊搬书。'),DIMENSIONS)
        with self.assertRaises(ValueError):validate_contract({'dimensions':DIMENSIONS},'迎宾')

    def test_title_or_other_poem_cannot_supply_content_evidence(self):
        row={'id':'a','checks':[{'dimension_id':'d1','status':'supported','evidence_ids':['p0'],'reason':'标题有苏州'}],
             'experience':'看见搬迁','problem':'无'}
        with self.assertRaises(ValueError):
            validate_judgments({'reviews':[row]},[{'id':'a'}],DIMENSIONS,bodies={'a':{'p1':'街坊递书'}})

    def test_supported_claim_needs_actual_body_evidence(self):
        row={'id':'a','checks':[{'dimension_id':'d1','status':'supported','evidence_ids':[],'reason':'补想搬迁'}],
             'experience':'搬迁','problem':'无'}
        with self.assertRaises(ValueError):
            validate_judgments({'reviews':[row]},[{'id':'a'}],DIMENSIONS,bodies={'a':{'p1':'江风酒盏'}})

    def test_absent_content_blocks_otherwise_high_scores(self):
        p={'poem':{'title':'苏州搬书','lines':['江风酒盏']},'review':{'scores':{'expression':4},'problem':'无','decision':'keep'}}
        fit={'checks':[{'status':'absent'}],'problem':'只写酒席'}
        restrict_fit(p,fit)
        self.assertEqual(p['review']['scores']['expression'],1)
        self.assertEqual(p['review']['decision'],'revise')
        self.assertEqual(p['content_fit_poem_sha256'],digest(p['poem']))

    def test_failed_content_reader_does_not_leave_optimistic_acceptance(self):
        p={'poem':{'title':'','lines':['句']},'review':{'scores':{'expression':4},'problem':'无'}}
        restrict_fit(p,None)
        self.assertEqual(p['review']['scores']['expression'],1)

    def test_two_concept_generations_preserve_lineage_and_only_write_supported_paths(self):
        e=ConceptEvolution.__new__(ConceptEvolution);e.store=MemoryStore();e.store.save('content-contract.json',DIMENSIONS)
        e.topic={'prompt':'街坊搬书','requirements':['搬书']};e.sources={};e.client=ConceptClient()
        plans=e._plans();state=e.store.load('concept-state.json');result=e.store.load('concept-result.json')
        self.assertEqual(state['generation'],2)
        self.assertEqual(len(state['archive']),9)
        self.assertTrue(any(p['operator']=='crossover' for p in state['archive']))
        all_ids={p['id'] for p in state['archive']}
        self.assertTrue(all(parent in all_ids for p in state['archive'] for parent in p['parents']))
        chosen=[p for p in state['population'] if p['id'] in result['selected_ids']]
        self.assertTrue(chosen)
        self.assertTrue(all(all(c['status']=='supported' for c in p['review']['checks']) for p in chosen))
        count=len(e.client.actions);self.assertEqual(e._plans(),plans);self.assertEqual(len(e.client.actions),count)

    def test_content_fit_input_hides_plan_title_and_previous_judgment(self):
        e=ConceptEvolution.__new__(ConceptEvolution);e.store=MemoryStore();e.store.save('content-contract.json',DIMENSIONS)
        e.topic={'prompt':'街坊搬书'}
        class Reader:
            def json(self,action,system,payload,validate,**kwargs):
                self.payload=payload
                p=payload['poems'][0]
                return validate({'reviews':[{'id':p['id'],'checks':[{'dimension_id':'d1','status':'supported','evidence_ids':['p1'],'reason':'实际递书'}],'experience':'递书','problem':'无'}]})
        e.client=Reader()
        poem={'id':'g00-i0','plan':PLAN,'poem':{'title':'作者题解','lines':['街坊接手递书来']},
              'review':{'scores':{'expression':3},'problem':'无'}}
        with patch('classical_agent.IndividualEvolution._read',return_value=[poem]):
            r=e._read('read-g00',[poem])
        self.assertEqual(set(e.client.payload),{'original_prompt','dimensions','poems'})
        self.assertEqual(set(e.client.payload['poems'][0]),{'id','passages'})
        self.assertEqual(r[0]['content_fit']['checks'][0]['evidence'],['街坊接手递书来'])


if __name__=='__main__':unittest.main()
