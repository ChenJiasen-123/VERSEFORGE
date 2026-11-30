import tempfile,unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from classical_submission import finalize_classical
from poetry_agent.classical_creation import poem_system
from poetry_agent.core import Task


class SubmissionWriterTests(unittest.TestCase):
    def test_reading_repair_keeps_classical_writer_and_actual_disagreement(self):
        poem={'title':'测试','lines':['春山春水春风里']*4}
        task=Task('七绝至少一处用典',genre='qijue',qijue_pattern='ping_rhyme')
        topic={'prompt':task.topic,'task':asdict(task),'requirements':['至少一处用典']}
        class Client:
            model='fixture';mock=True
        class API:
            def __init__(self,*a,**kw):self.request=None
            def json(self,action,system,payload,validator,**kw):
                self.request=(system,payload,kw)
                return validator({'poem':poem})
            def summary(self):return {'calls':1}
        api=API()
        def loop(initial,*,review,revise,save,**kw):
            save({'history':[]})
            revise(initial,target='resolve_readings_or_rephrase',remaining_seconds=30,
                feedback={'issues':['reading:not_passed'],'review_feedback':{'reading_review':{
                    'unresolved':[{'position':[4,7,'真'],'context_reason':'本真义与句法贴合存疑'}]}}})
            return {'status':'system_failure_no_verified_submission','history':[]}
        with tempfile.TemporaryDirectory() as directory,patch('classical_submission.RecordedClient',return_value=api),patch(
                'classical_submission.run_revision_loop',side_effect=loop):
            finalize_classical(topic,poem,{}, {},Client(),Path(directory),max_rounds=2,seconds=60)
        system,payload,settings=api.request
        self.assertTrue(system.startswith(poem_system(genre='qijue')))
        self.assertNotIn('"plan":',system)
        self.assertEqual(payload['original_prompt'],task.topic)
        self.assertEqual(payload['feedback']['unresolved_readings'][0]['context_reason'],'本真义与句法贴合存疑')
        self.assertEqual(settings['reasoning_effort'],'low')
        self.assertEqual(settings['max_tokens'],12000)


if __name__=='__main__':unittest.main()
