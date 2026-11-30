import json,tempfile,unittest
from pathlib import Path
from poetry_agent.context_review import body_hash
from poetry_agent.reviewed_registry import collect_packets


class ReviewedRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.folder=self.root/'packet';self.folder.mkdir()
        sha=body_hash(['山'])
        self.card={'character':'山','pinyin':'shān','sense':'山岳','tone':'P','rhyme':'删',
            'source':'dictionary-fixture','source_quote':'fixture actual quotation','verified':True}
        self.gate={'status':'ready_to_submit','body_sha256':sha,'poem':{'lines':['山']}}
        self.ledger={'status':'pass','body_sha256':sha,'reviewer_kind':'assistant',
            'decisions':[{**self.card,'line':1,'position':1,'card_id':'c','source_verified':True}],
            'source_cards':{'c':self.card}}
    def save(self):
        for name,value in [('submission-review.json',self.gate),('reading-review.json',self.ledger)]:
            (self.folder/name).write_text(json.dumps(value),encoding='utf-8')
    def test_reused_sense_preserves_origin_but_requires_new_context_selection(self):
        self.save();r=collect_packets(self.root,['packet'])
        c=next(iter(r['cards'].values()))
        self.assertEqual(c['review_origins'][0]['original_card_id'],'c')
        self.assertNotIn('basis',c)
        self.assertEqual(r['packets'][0]['positions'],1)
    def test_changed_body_missing_position_or_changed_quote_is_rejected(self):
        self.gate['poem']['lines']=['水'];self.save()
        with self.assertRaises(ValueError):collect_packets(self.root,['packet'])
        self.gate['poem']['lines']=['山'];self.ledger['decisions']=[];self.save()
        with self.assertRaises(ValueError):collect_packets(self.root,['packet'])
    def test_verified_flag_does_not_override_changed_source_quote(self):
        self.ledger['decisions'][0]['source_quote']='invented';self.save()
        with self.assertRaises(ValueError):collect_packets(self.root,['packet'])


if __name__=='__main__':unittest.main()
