import unittest
from poetry_agent.reading_sources import bind_reading_sources,select_registered_readings
import json


class ReadingSourceTests(unittest.TestCase):
    def test_independent_disagreement_withholds_the_position_without_reselecting(self):
        card={'character':'中','pinyin':'zhōng','sense':'里面','tone':'P','rhyme':'东',
            'source':'fixture','source_quote':'fixture text','verified':True}
        class Client:
            calls=0
            def complete(self,*a,**kw):
                self.calls+=1
                value=({'choices':[{'id':'1-1','card_id':'c','basis':'中','rationale':'方位'}]}
                    if self.calls==1 else {'checks':[{'id':'1-1','character':'中',
                        'verdict':'uncertain','reason':'词组语义不足'}]})
                self.payload=json.loads(a[1])
                return {'content':json.dumps(value)}
        c=Client();r=select_registered_readings({'lines':['中']},{'c':card},c,verify_context=True)
        self.assertEqual(c.calls,2);self.assertEqual(r['status'],'unknown')
        self.assertEqual(r['decisions'],[])
        self.assertEqual(r['unresolved'][0]['context_reason'],'词组语义不足')
        self.assertNotIn('tone',c.payload['proposals'][0])
        self.assertNotIn('rhyme',c.payload['proposals'][0])

    def test_verification_cannot_shift_a_duplicate_character_position(self):
        card={'character':'叶','pinyin':'yè','sense':'叶片','tone':'Z','rhyme':'叶',
            'source':'fixture','source_quote':'fixture text','verified':True}
        class Client:
            calls=0
            def complete(self,*a,**kw):
                self.calls+=1
                value=({'choices':[{'id':'1-1','card_id':'c','basis':'叶','rationale':'叶片'}]}
                    if self.calls==1 else {'checks':[{'id':'1-1','character':'见',
                        'verdict':'supported','reason':'错位'}]})
                return {'content':json.dumps(value)}
        with self.assertRaises(ValueError):
            select_registered_readings({'lines':['叶']},{'c':card},Client(),verify_context=True)

    def test_broken_json_gets_one_retry_and_both_responses_are_saved(self):
        saved=[]
        class Client:
            calls=0
            def complete(self,*a,**kw):
                self.calls+=1
                return {'content':'{"choices":[' if self.calls==1 else json.dumps({'choices':[{'id':'1-1','card_id':None,'basis':'中','rationale':'材料不足'}]})}
        c=Client();r=select_registered_readings({'lines':['中']},{},c,save_response=saved.append)
        self.assertEqual(c.calls,2);self.assertEqual(len(saved),2);self.assertEqual(r['status'],'unknown')
    def test_repeated_broken_json_is_not_retried_without_bound(self):
        class Client:
            calls=0
            def complete(self,*a,**kw):self.calls+=1;return {'content':'{'}
        c=Client()
        with self.assertRaises(ValueError):select_registered_readings({'lines':['中']},{},c)
        self.assertEqual(c.calls,2)
    def setUp(self):
        self.poem={'lines':['中']}
        self.card={'character':'中','pinyin':'zhōng','sense':'里面','tone':'P','rhyme':'东',
                   'source':'dictionary-fixture','source_quote':'字书实际材料测试占位','verified':True}
        self.row={**{k:self.card[k] for k in ('character','pinyin','sense','tone','rhyme')},
                  'line':1,'position':1,'card_id':'inside','basis':'中','rationale':'方位内部义'}
    def test_arbitrary_verified_flag_cannot_replace_registry(self):
        r=bind_reading_sources(self.poem,[{**self.row,'source_verified':True}],{})
        self.assertEqual(r['status'],'unknown')
    def test_tone_cannot_be_selected_to_fit_target(self):
        r=bind_reading_sources(self.poem,[{**self.row,'tone':'Z'}],{'inside':self.card})
        self.assertEqual(r['status'],'unknown')
    def test_complete_source_bound_position_passes(self):
        self.assertEqual(bind_reading_sources(self.poem,[self.row],{'inside':self.card})['status'],'pass')
    def test_missing_contextual_character_remains_unknown(self):
        self.assertEqual(bind_reading_sources({'lines':['中山']},[self.row],{'inside':self.card})['status'],'unknown')


if __name__=='__main__':unittest.main()
