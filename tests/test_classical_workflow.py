import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from poetry_agent.classical_workflow import run_classical_workflow
from poetry_agent.core import Task
from poetry_agent.runtime_budget import BudgetedClient
from poetry_agent.studio import run_studio
from tests.test_studio import Client,brief
from web_server import Studio

POEM={'title':'fixture','lines':['测试内部诗稿']}


class ClassicalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        self.task=Task('写一首七绝',genre='qijue',qijue_pattern='ze_rhyme')
        self.client=BudgetedClient(Client([]),360,36)

    def invoke(self):
        return run_classical_workflow('原题',self.task,{},self.client,
            directory=self.directory,preference='诙谐自然')

    def raw_result(self,*args,**kw):
        folder=Path(args[1]);folder.mkdir(parents=True,exist_ok=True)
        (folder/'source-selection.json').write_text(json.dumps({'source_ids':[]}),encoding='utf-8')
        return {'poem':POEM,'status':'candidate_ready','effective_topic':{}}

    def test_internal_candidate_is_withheld_after_failed_delivery(self):
        with patch('classical_agent.run_raw',side_effect=self.raw_result),patch(
            'classical_submission.finalize_classical',return_value={'status':'system_failure_no_verified_submission','poem':POEM}):
            result=self.invoke()
        self.assertIsNone(result['poem']);self.assertEqual(result['drafts'],[])
        self.assertEqual(result['status'],'incomplete')

    def test_methods_engine_preferences_and_one_outer_budget_are_used(self):
        from classical_methods_agent import MethodsEvolution
        with patch('classical_agent.run_raw',side_effect=self.raw_result) as raw,patch(
            'classical_submission.finalize_classical',return_value={'status':'ready_to_submit','poem':POEM}) as final:
            result=self.invoke()
        self.assertIs(raw.call_args.kwargs['evolution_class'],MethodsEvolution)
        self.assertEqual(raw.call_args.kwargs['aesthetic_preferences'],'诙谐自然')
        self.assertIs(raw.call_args.args[2],self.client)
        self.assertIs(final.call_args.args[4],self.client)
        self.assertLess(raw.call_args.kwargs['config']['max_calls'],self.client.max_calls)
        self.assertEqual(result['poem'],POEM)

    def test_failed_creation_does_not_start_final_review(self):
        with patch('classical_agent.run_raw',return_value={'status':'incomplete','poem':None}),patch(
            'classical_submission.finalize_classical') as final:
            result=self.invoke()
        final.assert_not_called();self.assertIsNone(result['poem'])

    def test_lushi_is_not_exported_without_fresh_parallelism_review(self):
        self.task=Task('七律',genre='qilv',lushi_pattern='ze_rhyme')
        with patch('classical_agent.run_raw',side_effect=self.raw_result),patch(
            'classical_submission.finalize_classical',return_value={'status':'ready_to_submit','poem':POEM}):
            result=self.invoke()
        self.assertIsNone(result['poem'])
        self.assertEqual(result['delivery_status'],'parallelism_review_missing')

    def test_final_lushi_review_is_exposed_in_web_result(self):
        self.task=Task('七律',genre='qilv',lushi_pattern='ze_rhyme')
        meter={'parallelism_status':'pass','parallelism_review':{'status':'pass','fixture':'final'},
               'basic_target_check':{'status':'pass'},'body_sha256':'fixture'}
        final={'status':'ready_to_submit','poem':POEM,
               'verified_submission':{'reviews':{'meter_review':meter,'content_review':{}}}}
        with patch('classical_agent.run_raw',side_effect=self.raw_result),patch(
                'classical_submission.finalize_classical',return_value=final):
            result=self.invoke()
        self.assertEqual(result['checks']['parallelism_status'],'pass')
        self.assertEqual(result['checks']['final_parallelism_review'],meter['parallelism_review'])

    def test_studio_routes_classical_task_after_interpretation(self):
        fixture=Client([brief(genre='qijue',pattern='ze_rhyme',requirements=[])])
        with patch('poetry_agent.classical_workflow.run_classical_workflow',return_value={'poem':None}) as route:
            run_studio('七绝',client=fixture,classical_mode='methods_evolution')
        self.assertEqual(route.call_args.args[1].genre,'qijue')
        self.assertIsInstance(route.call_args.args[3],BudgetedClient)
        self.assertEqual(len(fixture.requests),1)

    def test_web_default_worker_requests_method_evolution(self):
        with patch('web_server.run_studio',return_value={'status':'incomplete','poem':None}) as runner:
            studio=Studio(self.directory/'web.sqlite',runner=runner)
            self.addCleanup(studio.pool.shutdown,wait=True)
            studio.work('fixture-id',{'prompt':'古诗','genre':'qijue','preference':''})
        self.assertEqual(runner.call_args.kwargs['classical_mode'],'methods_evolution')


if __name__=='__main__':unittest.main()
