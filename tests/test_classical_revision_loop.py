import unittest
from unittest.mock import patch
from poetry_agent.classical_revision_loop import run_revision_loop,revision_target,IncompleteReview


class RevisionLoopTests(unittest.TestCase):
    def test_late_reading_failure_keeps_actual_failed_technique_for_revision(self):
        feedback=[]
        completed={'content_review':{'status':'pass'},
            'technique_review':{'status':'revise','problem':'典故与当下没有建立联系'}}
        def review(poem):raise IncompleteReview('reading',completed)
        def revise(poem,**kwargs):feedback.append(kwargs);return poem
        result=run_revision_loop({'title':'待核','lines':['旧稿']},review=review,revise=revise,max_rounds=2)
        self.assertIsNone(result['poem'])
        self.assertEqual(feedback[0]['target'],'rebuild_expression')
        self.assertEqual(feedback[0]['feedback']['review_feedback'],completed)
        self.assertIn('reading:review_incomplete',feedback[0]['feedback']['issues'])
        self.assertIn('technique:not_passed',feedback[0]['feedback']['issues'])
        self.assertNotIn('meter:not_passed',feedback[0]['feedback']['issues'])
        completed['technique_review']['problem']='later mutation'
        self.assertEqual(result['history'][0]['gate']['review_feedback']['technique_review']['problem'],
                         '典故与当下没有建立联系')

    def test_clear_shape_error_gets_minimal_repair_before_concept_rebuild(self):
        self.assertEqual(revision_target(['content:not_passed','technique:not_passed'],
            {'content_review':{'structural_errors':[{'actual_line_lengths':[7,7,7,8]}]}}),'repair_structure')
    def test_failed_technique_rebuilds_then_rechecks_new_body(self):
        seen=[];revisions=[]
        def review(poem):seen.append(poem['lines'][0]);return {}
        def revise(poem,**kw):revisions.append(kw['target']);return {'title':'新','lines':['新稿']}
        gates=[{'status':'internal_revision_required','issues':['technique:not_passed']},
               {'status':'ready_to_submit','issues':[]}]
        with patch('poetry_agent.classical_revision_loop.submission_gate',side_effect=gates):
            r=run_revision_loop({'title':'旧','lines':['旧稿']},review=review,revise=revise)
        self.assertEqual(seen,['旧稿','新稿']);self.assertEqual(revisions,['rebuild_expression'])
        self.assertEqual(r['poem']['lines'],['新稿'])

    def test_review_failure_never_submits_unreviewed_poem(self):
        def fail(_):raise RuntimeError('service error')
        r=run_revision_loop({'title':'','lines':['未核稿']},review=fail,
                            revise=lambda poem,**kw:poem,max_rounds=2)
        self.assertIsNone(r['poem']);self.assertEqual(len(r['history']),2)

    def test_readings_are_not_silently_treated_as_meter_errors(self):
        self.assertEqual(revision_target(['reading:incomplete_or_duplicate_positions']),
                         'resolve_readings_or_rephrase')

    def test_title_change_does_not_reroll_review_of_unchanged_failed_body(self):
        calls=[]
        def review(poem):calls.append(poem);return {}
        with patch('poetry_agent.classical_revision_loop.submission_gate',return_value={
                'status':'internal_revision_required','issues':['technique:not_passed']}):
            result=run_revision_loop({'title':'旧','lines':['旧稿']},review=review,
                revise=lambda p,**kw:{'title':'新标题','lines':p['lines']},max_rounds=4)
        self.assertEqual(len(calls),1)
        self.assertEqual(result['changed_body_revisions'],0)
        self.assertEqual(result['stop_reason'],'revision_returned_unchanged_failed_body')
        self.assertIsNone(result['poem'])

    def test_deadline_stops_before_request(self):
        ticks=iter([0,20,20]);calls=[]
        r=run_revision_loop({'lines':['诗']},review=lambda p:calls.append(p),revise=None,
                            budget_seconds=10,clock=lambda:next(ticks))
        self.assertEqual(calls,[]);self.assertIsNone(r['poem'])


if __name__=='__main__':unittest.main()
