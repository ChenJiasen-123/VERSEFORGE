import copy
import unittest
from poetry_agent.classical_delivery import submission_gate
from poetry_agent.context_review import body_hash


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.poem={'title':'测试','lines':['山中']}
        self.review={'body_sha256':body_hash(self.poem['lines']),'status':'pass'}
        self.reading={**self.review,'decisions':[{'line':1,'position':i,'character':c,
            'pinyin':p,'sense':'字义','source':'registered-card','rationale':'语境依据',
            'tone':'P','rhyme':'测试韵','source_verified':True}
            for i,c,p in [(1,'山','shān'),(2,'中','zhōng')]]}
        self.technique={**self.review,'methods':['直抒'],'evidence':['山中'],'allusion_used':False}
        self.reading['source_cards']={}
        for row in self.reading['decisions']:
            row['card_id']=row['character']
            self.reading['source_cards'][row['card_id']]={**row,'verified':True,'source_quote':'测试材料'}
    def gate(self,**kwargs):
        return submission_gate(self.poem,content_review=self.review,technique_review=self.technique,
                               reading_review=kwargs.get('reading',self.reading),meter_review=kwargs.get('meter',self.review))
    def test_incomplete_reading_cannot_be_submitted(self):
        r=copy.deepcopy(self.reading);r['decisions'].pop()
        self.assertIsNone(self.gate(reading=r)['poem'])
    def test_unknown_meter_cannot_be_submitted(self):
        self.assertEqual(self.gate(meter={**self.review,'status':'unknown'})['status'],'internal_revision_required')
    def test_modified_poem_invalidates_all_old_reviews(self):
        self.poem['lines']=['山前']
        self.assertIsNone(self.gate()['poem'])
    def test_changed_title_invalidates_a_title_bound_reading(self):
        self.reading['context_title']='旧题'
        self.assertIn('reading:stale_title_context',self.gate()['issues'])
    def test_unverified_source_cannot_be_submitted(self):
        r=copy.deepcopy(self.reading);r['decisions'][0]['source_verified']=False
        self.assertIsNone(self.gate(reading=r)['poem'])
    def test_complete_fixture_is_allowed_but_not_literary_certification(self):
        self.assertEqual(self.gate()['status'],'ready_to_submit')


if __name__=='__main__':unittest.main()
