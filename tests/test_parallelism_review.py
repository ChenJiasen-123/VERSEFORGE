import copy
import unittest
from poetry_agent.parallelism_review import validate_parallelism,review_parallelism
from poetry_agent.context_review import body_hash
from poetry_agent.classical_delivery import submission_gate


POEM={'title':'fixture','lines':['山中春水向东流']*8}
def report():
    return {'status':'pass','reason':'fixture only','couplets':[{
        'lines':pair,'upper':POEM['lines'][pair[0]-1],'lower':POEM['lines'][pair[1]-1],
        'verdict':'supported','syntax':'fixture','meaning':'fixture','problem':'无',
        'evidence':[{'upper_quote':'山中','lower_quote':'春水','relation':'fixture'}]}
        for pair in ([3,4],[5,6])]}


class ParallelismTests(unittest.TestCase):
    def test_incomplete_or_fabricated_evidence_rejected(self):
        value=report();value['couplets'].pop()
        with self.assertRaises(ValueError):validate_parallelism(value,POEM)
        value=report();value['couplets'][0]['evidence'][0]['upper_quote']='海上'
        with self.assertRaises(ValueError):validate_parallelism(value,POEM)

    def test_pass_cannot_hide_unresolved_pair(self):
        value=report();value['couplets'][1]['verdict']='partial'
        checked=validate_parallelism(value,POEM)
        self.assertEqual(checked['status'],'revise')
        self.assertEqual(checked['reported_status'],'pass')

    def test_contradictory_header_does_not_erase_two_complete_positive_judgments(self):
        value=report();value['status']='revise'
        checked=validate_parallelism(value,POEM)
        self.assertEqual(checked['status'],'pass')
        self.assertEqual(checked['reported_status'],'revise')
        self.assertEqual(checked['couplets'],value['couplets'])

    def test_explicit_negative_judgment_is_preserved_as_usable_feedback(self):
        value=report();value['status']='revise';value['couplets'][1]['verdict']='unsupported'
        checked=validate_parallelism(value,POEM)
        self.assertEqual(checked['couplets'][1]['verdict'],'unsupported')
        self.assertEqual(checked['status'],'revise')

    def test_reader_gets_body_without_plan_or_original_topic(self):
        import json
        class Client:
            def complete(self,system,user,**kw):
                self.payload=json.loads(user);return {'content':json.dumps(report())}
        client=Client();value=review_parallelism(POEM,client)
        self.assertEqual(set(client.payload),{'passages'})
        self.assertEqual(value['body_sha256'],body_hash(POEM['lines']))

    def test_delivery_rejects_stale_parallelism_even_when_meter_passes(self):
        sha=body_hash(POEM['lines'])
        parallelism=validate_parallelism(report(),POEM);parallelism['body_sha256']='old'
        other={'status':'pass','body_sha256':sha}
        result=submission_gate(POEM,content_review=other,technique_review={**other,'methods':['fixture'],'evidence':['fixture']},
            reading_review={**other,'decisions':[]},meter_review={**other,'genre':'qilv','parallelism_review':parallelism})
        self.assertIn('meter:missing_or_stale_parallelism_review',result['issues'])


if __name__=='__main__':unittest.main()
