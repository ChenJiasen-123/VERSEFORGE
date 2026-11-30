import copy,unittest
from poetry_agent.context_review import body_hash
from poetry_agent.qijue_forms import review_forms


class QijueFormTests(unittest.TestCase):
    def setUp(self):
        self.poem={'lines':['手递残编认未真','墨痕浓淡少年人','分明旧我随书到','翻对君颜似客身']}
        self.ledger={'body_sha256':body_hash(self.poem['lines']),'status':'pass','decisions':[],'source_cards':{}}
        # Synthetic, explicitly sourced fixture readings, not a lexical audit.
        for i,(line,tones) in enumerate(zip(self.poem['lines'],['ZZPPZZP','ZPPZZPP','PPZZPPZ','PZPPZZP']),1):
            for j,(char,tone) in enumerate(zip(line,tones),1):
                key=f'{i}-{j}';card={'character':char,'pinyin':'fixture','sense':'fixture','tone':tone,
                    'rhyme':'真','source':'fixture','source_quote':'fixture quotation','verified':True}
                self.ledger['source_cards'][key]=card
                self.ledger['decisions'].append({**card,'line':i,'position':j,'card_id':key,'source_verified':True})
    def test_form_can_differ_from_internal_hint_but_not_from_explicit_lock(self):
        self.assertEqual(review_forms(self.poem,self.ledger)['matches'],['ze_rhyme'])
        self.assertNotEqual(review_forms(self.poem,self.ledger,locked_profile='ping_rhyme')['status'],'pass')
    def test_flexible_first_character_still_requires_a_reading(self):
        self.ledger['decisions'].pop()
        self.assertEqual(review_forms(self.poem,self.ledger)['status'],'unknown')
    def test_third_character_is_not_unconditionally_free_and_rhyme_is_checked(self):
        r=self.ledger['decisions'][2];r['tone']='Z';self.ledger['source_cards'][r['card_id']]['tone']='Z'
        self.assertNotEqual(review_forms(self.poem,self.ledger)['status'],'pass')
        self.setUp();r=self.ledger['decisions'][-1];r['rhyme']='文';self.ledger['source_cards'][r['card_id']]['rhyme']='文'
        self.assertNotEqual(review_forms(self.poem,self.ledger)['status'],'pass')
    def test_changed_body_cannot_reuse_old_readings(self):
        self.poem['lines'][0]='新改七字诗句中'
        with self.assertRaises(ValueError):review_forms(self.poem,self.ledger)

    def test_eight_line_review_needs_all_56_positions_and_nonrhyming_fifth_line(self):
        from poetry_agent.lushi import specification
        poem={'lines':['甲'*7]*8};ledger={'status':'pass','body_sha256':body_hash(poem['lines']),
            'decisions':[],'source_cards':{}}
        for i,pattern in enumerate(specification('qilv','ping_rhyme')['tones'],1):
            for j,tone in enumerate(pattern,1):
                key=f'{i}-{j}';card={'character':'甲','pinyin':'fixture','sense':'fixture','tone':tone,
                    'rhyme':'庚','source':'fixture','source_quote':'fixture','verified':True}
                ledger['source_cards'][key]=card
                ledger['decisions'].append({**card,'line':i,'position':j,'card_id':key,'source_verified':True})
        self.assertEqual(review_forms(poem,ledger,genre='qilv')['matches'],['ping_rhyme'])
        ledger['decisions'].pop()
        self.assertEqual(review_forms(poem,ledger,genre='qilv')['status'],'unknown')


if __name__=='__main__':unittest.main()
