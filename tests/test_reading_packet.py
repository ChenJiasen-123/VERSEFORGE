import unittest
import json
from poetry_agent.reading_packet import build_reading_packet,choose_contextual_entries
from poetry_agent.prosody import Reading


class ReadingPacketTests(unittest.TestCase):
    def test_selected_definition_is_copied_from_source_not_model_paraphrase(self):
        packet=build_reading_packet({'lines':['山']},dictionary={'山':[{'definitions':['mountain'],'pinyin_numbered':'shan1'}]},lexicon={})
        class Client:
            def complete(self,*a,**kw):return {'content':json.dumps({'choices':[{'id':'1-1','entry_index':0,'definition_index':0,'sense':'invented','rationale':'山体'}]})}
        r=choose_contextual_entries(packet,Client())
        self.assertEqual(r['choices'][0]['sense'],'mountain')
    def test_provider_response_saved_even_when_index_validation_fails(self):
        packet=build_reading_packet({'lines':['山']},dictionary={},lexicon={});saved=[]
        class Client:
            def complete(self,*a,**kw):return {'content':json.dumps({'choices':[{'id':'1-1','entry_index':0,'definition_index':0,'rationale':'无材料'}]})}
        with self.assertRaises(ValueError):choose_contextual_entries(packet,Client(),save_response=saved.append)
        self.assertEqual(len(saved),1)
    def test_punctuation_does_not_shift_character_positions(self):
        r=build_reading_packet({'lines':['山，中。']},dictionary={'中':[{'pinyin_numbered':'zhong1'}]},lexicon={})
        self.assertEqual([(c['id'],c['character']) for c in r['cases']],[('1-1','山'),('1-2','中')])
        self.assertEqual(r['missing_modern_positions'],['1-1'])
    def test_multiple_historical_readings_not_silently_resolved(self):
        r=build_reading_packet({'lines':['中']},dictionary={'中':[{'pinyin_numbered':'zhong1'}]},
            lexicon={'中':[Reading('P','东','source'),Reading('Z','送','source')]})
        self.assertEqual(len(r['cases'][0]['historical_memberships']),2)
        self.assertFalse(r['reading_verified']);self.assertNotIn('expected_tone',r['cases'][0])


if __name__=='__main__':unittest.main()
