import unittest
from poetry_agent.technique_review import validate_technique


class TechniqueTests(unittest.TestCase):
    def row(self):return {'status':'pass','methods':['直抒'],'evidence_ids':['p1'],'allusion_used':False,
        'source_id':None,'source_quote':'','anchor_ids':[],'relation':'未用典','compression':'未用典','problem':'无'}
    def test_required_allusion_cannot_be_replaced_by_pretty_description(self):
        r=validate_technique(self.row(),{'lines':['江风灯影满']},{},True)
        self.assertEqual(r['status'],'revise')
    def test_title_cannot_be_evidence(self):
        r=self.row();r['evidence_ids']=['p0']
        with self.assertRaises(ValueError):validate_technique(r,{'lines':['诗']},{})
    def test_invented_source_quote_is_rejected(self):
        r={**self.row(),'allusion_used':True,'source_id':'a','source_quote':'假引文','anchor_ids':['p1']}
        with self.assertRaises(ValueError):validate_technique(r,{'lines':['诗']},{'a':{'text':'真引文'}})


if __name__=='__main__':unittest.main()
