import unittest
from unittest.mock import patch
from classical_agent import KernelClient
from classical_methods_agent import MethodsEvolution
from poetry_agent.classical_creation import SYSTEM
from poetry_agent.core import Task
from experiments.classical_evolution.engine import task_target
from tests.test_classical_concepts import PLAN
from tests.test_classical_concepts import ConceptClient, MemoryStore, DIMENSIONS
from poetry_agent.expressive_routes import ROUTES


class CreationRoutingTests(unittest.TestCase):
    def test_user_approved_fragments_teach_writer_without_biasing_blind_reader(self):
        from poetry_agent.method_examples import instruction
        writer=instruction('writer',compact=True);reader=instruction('reader')
        for phrase in ('雁去衡陽無寄字','欲寄寒衣裁又止','燈前細字不成行'):
            self.assertIn(phrase,writer)
            self.assertNotIn(phrase,reader)
        self.assertIn('生成来源未核',writer)
        self.assertIn('助手原创，不是API产出',writer)
        self.assertNotIn('仍朝旧座唱从前',writer)
        self.assertNotIn('收摊我与我周旋',reader)

    def test_method_routes_reach_seed_and_both_evolution_generations(self):
        class Client(ConceptClient):
            def __init__(self):
                super().__init__();self.systems={}
            def json(self,action,system,payload,validate,**kwargs):
                self.systems[action]=system
                return super().json(action,system,payload,validate,**kwargs)
        class Engine(MethodsEvolution):
            def _concept_read(self,action,population,dimensions):
                for p in population:
                    p['review']={'score':3,'checks':[{'status':'supported'}]}
                return population
        e=Engine.__new__(Engine);e.store=MemoryStore();e.store.save('content-contract.json',DIMENSIONS)
        e.topic={'prompt':'街坊搬书','requirements':['搬书']};e.sources={};e.client=Client()
        e._plans()
        for action in ('concept-seeds','concept-offspring-01','concept-offspring-02'):
            self.assertIn(ROUTES,e.client.systems[action])
        self.assertEqual(e.store.load('concept-result.json')['completed_generations'],2)

    def test_creation_override_does_not_replace_concept_material(self):
        class API:
            model='fixture';mock=True
            def call(self,action,system,payload,**kwargs):
                self.system=system
                return {'content':'{}'}
        api=API();proxy=KernelClient(api,'ADVISORY-MATERIAL',creation_poetics='CREATION-MATERIAL')
        proxy.action='write-fixture';proxy.complete('writer','{}')
        self.assertIn('CREATION-MATERIAL',api.system)
        self.assertNotIn('ADVISORY-MATERIAL',api.system)
        proxy.action='concept-seeds';proxy.complete('planner','{}')
        self.assertIn('ADVISORY-MATERIAL',api.system)
        self.assertNotIn('CREATION-MATERIAL',api.system)

    def test_existing_kernel_default_retains_its_poetics(self):
        class API:
            model='fixture';mock=True
            def call(self,action,system,payload,**kwargs):
                self.system=system;return {'content':'{}'}
        api=API();proxy=KernelClient(api,'ADVISORY-MATERIAL')
        proxy.action='write-fixture';proxy.complete('writer','{}')
        self.assertIn('ADVISORY-MATERIAL',api.system)

    def test_methods_writer_uses_creation_policy_and_keeps_task_contract(self):
        engine=MethodsEvolution.__new__(MethodsEvolution)
        engine.topic={'prompt':'原题：七绝一首','requirements':['七绝一首']}
        engine.task=Task('原题：七绝一首',genre='qijue',qijue_pattern='ping_no_rhyme')
        engine.target=task_target(engine.task);engine.sources={};engine.config={'generation_tokens':6000}
        class Client:
            def json(self,action,system,payload,validator,**kwargs):
                self.system,self.payload=system,payload
                return validator({'plan':PLAN,'poem':{'title':'fixture','lines':['春山春水春风里']*4},
                    'change':dict.fromkeys(('problem_addressed','preserved','changed','tradeoff'),'fixture')})
        engine.client=Client()
        with patch('experiments.classical_evolution.engine.known_checks',return_value={'hard_issues':[]}):
            engine._write('fixture',0,PLAN)
        self.assertEqual(engine.client.system,SYSTEM)
        self.assertEqual(engine.client.payload['original_prompt'],engine.topic['prompt'])
        self.assertEqual(engine.client.payload['requirements'],engine.topic['requirements'])
        self.assertEqual(engine.client.payload['metrical_target'],engine.target)


if __name__=='__main__':unittest.main()
