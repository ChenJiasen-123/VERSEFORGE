import json
import unittest
from poetry_agent.source_context_choice import choose_section


class ContextChoiceTests(unittest.TestCase):
    def test_persistent_disagreement_stops_after_one_reconsideration(self):
        class Client:
            calls=0
            def complete(self,*args,**kwargs):
                self.calls+=1
                value=({'entry_index':0,'sense_quote':'无物','basis':'空手','reason':'依据'}
                    if self.calls%2 else {'verdict':'contradicted','reason':'义项不符'})
                return {'content':json.dumps(value,ensure_ascii=False)}
        c=Client();m={'character':'空','url':'fixture','sha256':'fixture','sections':[{'source_quote':'无物','pinyin':'kōng','rhyme_label':'东'}]}
        r=choose_section('空手',1,m,c)
        self.assertEqual(c.calls,4);self.assertEqual(r['status'],'unknown');self.assertEqual(len(r['previous_attempts']),1)
    def test_wrong_character_never_calls_model(self):
        with self.assertRaises(ValueError):choose_section('手',1,{'character':'空'},None)


if __name__=='__main__':unittest.main()
