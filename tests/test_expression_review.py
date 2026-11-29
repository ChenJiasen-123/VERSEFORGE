import copy,unittest
from poetry_agent.expression_review import validate_expression
from poetry_agent.classical_revision_loop import revision_target
from tests.test_classical_delivery import DeliveryTests

POEM={'title':'test','lines':['起句','承句','转句','结句']}
def report():
    return {'status':'pass','experience':'贯穿的体验','problem':'无',
        'line_functions':[{'passage_id':f'p{i}','function':'参与关系'} for i in range(1,5)],
        'closure':{'status':'integrated','evidence_ids':['p2','p4'],'reading':'相互承接','basis':'实际词句'}}

class ExpressionTests(unittest.TestCase):
    def test_bound_reading_covers_every_line_and_links_ending(self):
        self.assertEqual(validate_expression(report(),POEM)['closure']['evidence'],['承句','结句'])
        for ids in (['p4'],['p0','p4'],['p1','p3']):
            r=report();r['closure']['evidence_ids']=ids
            with self.assertRaises(ValueError):validate_expression(r,POEM)
        r=report();r['line_functions'].pop()
        with self.assertRaises(ValueError):validate_expression(r,POEM)

    def test_unconnected_closure_cannot_be_declared_pass(self):
        r=report();r['closure']['status']='unconnected'
        with self.assertRaises(ValueError):validate_expression(r,POEM)
        r['status']='revise'
        self.assertEqual(validate_expression(r,POEM)['status'],'revise')
        self.assertEqual(revision_target(['content:not_passed'],{'content_review':{'expression_review':r}}),
            'repair_expression_connection')

    def test_final_gate_requires_fresh_expression_when_finalizer_requests_it(self):
        fixture=DeliveryTests();fixture.setUp();fixture.review['require_expression_review']=True
        self.assertIn('content:missing_or_stale_expression_review',fixture.gate()['issues'])
        r={'status':'pass','experience':'山中之景','problem':'无',
            'line_functions':[{'passage_id':'p1','function':'呈景'}],
            'closure':{'status':'integrated','evidence_ids':['p1'],'reading':'一行自足','basis':'本句'}}
        fixture.review['expression_review']=validate_expression(r,fixture.poem)
        self.assertEqual(fixture.gate()['status'],'ready_to_submit')
        fixture.review['expression_review']['body_sha256']='old'
        self.assertIn('content:missing_or_stale_expression_review',fixture.gate()['issues'])

if __name__=='__main__':unittest.main()
