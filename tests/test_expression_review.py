import copy,json,unittest
from poetry_agent.expression_review import validate_expression,review_expression
from poetry_agent.classical_revision_loop import revision_target

POEM={'title':'test','lines':['起句','承句','转句','结句']}
def report():
    return {'status':'pass','experience':'贯穿的体验','problem':'无',
        'line_functions':[{'passage_id':f'p{i}','function':'参与关系'} for i in range(1,5)],
        'closure':{'status':'integrated','evidence_ids':['p2','p4'],'reading':'相互承接','basis':'实际词句'}}

class ExpressionTests(unittest.TestCase):
    def test_one_bounded_report_repair_preserves_fixed_poem_and_both_responses(self):
        saved=[]
        class Client:
            calls=0
            def complete(self,system,user,**kw):
                self.calls+=1
                if self.calls==1:return {'content':'{}\n{}'}
                self.payload=json.loads(user)
                value=report();value['task_alignment']=[]
                return {'content':json.dumps(value)}
        c=Client();review_expression('自由题',POEM,{},c,save_response=saved.append)
        self.assertEqual(c.calls,2);self.assertEqual(len(saved),2)
        self.assertEqual(c.payload['original_input']['passages']['p4'],'结句')
        class Broken:
            calls=0
            def complete(self,*a,**kw):self.calls+=1;return {'content':'{'}
        c=Broken()
        with self.assertRaises(ValueError):review_expression('自由题',POEM,{},c)
        self.assertEqual(c.calls,2)

    def test_fresh_task_alignment_binds_source_and_blocks_swapped_roles(self):
        r=report()
        with self.assertRaises(ValueError):validate_expression(r,POEM,prompt='病中友人寄画')
        r['task_alignment']=[{'source_quote':'病中友人','poem_reading':'收画者病中',
            'evidence_ids':['p2'],'status':'contradicted','reason':'病况归给了收画者'}]
        with self.assertRaises(ValueError):validate_expression(r,POEM,prompt='病中友人寄画')
        r['status']='revise'
        resolved=validate_expression(r,POEM,prompt='病中友人寄画')
        self.assertEqual(resolved['status'],'revise')
        self.assertEqual(resolved['closure']['evidence'],['承句','结句'])
        r['task_alignment'][0]['source_quote']='收画者病中'
        with self.assertRaises(ValueError):validate_expression(r,POEM,prompt='病中友人寄画')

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
        from tests.test_classical_delivery import DeliveryTests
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
