import unittest
from poetry_agent.technique_review import validate_technique,source_passages


class TechniqueTests(unittest.TestCase):
    def test_source_references_retrieve_exact_text_for_each_allusion(self):
        sources={'a':{'text':'第一句。第二句。'},'b':{'text':'乙原文；乙次句。'}}
        r={**self.row(),'allusion_used':True,'source_id':'a','source_quote':'',
           'source_evidence_id':'a:s2','anchor_ids':['p1']}
        r['allusion_uses']=[{'source_id':s,'source_evidence_id':q,'anchor_ids':['p1'],
            'relation':'实际关系','compression':'省去背景'} for s,q in [('a','a:s2'),('b','b:s1')]]
        result=validate_technique(r,{'lines':['诗句']},sources)
        self.assertEqual(result['source_quote'],'第二句。')
        self.assertEqual(result['allusion_uses'][1]['source_quote'],'乙原文；')
        self.assertNotIn('source_quote',r['allusion_uses'][1])  # No mutation of raw report.
        r['source_evidence_id']='b:s1'
        with self.assertRaises(ValueError):validate_technique(r,{'lines':['诗句']},sources)

    def test_reference_cannot_launder_fabricated_or_ellipsis_quote(self):
        r={**self.row(),'allusion_used':True,'source_id':'a','source_evidence_id':'a:s1',
           'source_quote':'原文……甲','anchor_ids':['p1']}
        with self.assertRaises(ValueError):validate_technique(r,{'lines':['诗句']},{'a':{'text':'原文甲。'}})
    def test_each_of_multiple_allusions_needs_its_own_source_and_body_anchor(self):
        r={**self.row(),'allusion_used':True,'source_id':'a','source_quote':'原文甲','anchor_ids':['p1']}
        r['allusion_uses']=[{'source_id':s,'source_quote':q,'anchor_ids':[p],
            'relation':'承担不同关系','compression':'省去背景'} for s,q,p in
            [('a','原文甲','p1'),('b','原文乙','p2')]]
        poem={'lines':['第一句','第二句']};sources={'a':{'text':'原文甲'},'b':{'text':'原文乙'}}
        self.assertEqual(len(validate_technique(r,poem,sources)['allusion_uses']),2)
        r['allusion_uses'][1]['source_quote']='假引文'
        with self.assertRaises(ValueError):validate_technique(r,poem,sources)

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
