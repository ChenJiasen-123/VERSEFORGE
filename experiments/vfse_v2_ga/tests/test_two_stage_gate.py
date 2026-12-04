import unittest
from experiments.vfse_v2_ga.judge_v3_lab.two_stage_gate import absolute_payload,parse_absolute,select,CRITERIA
class TwoStageJudgeTest(unittest.TestCase):
    def setUp(self):
        self.payload=absolute_payload("题目","题名","第一行\n第二行")
        self.response={"criteria":{k:{"evidence":["L1"],"reason":"grounded","verdict":"pass"} for k in CRITERIA}}
    def test_all_pass(self): self.assertEqual(parse_absolute(self.response,self.payload)["status"],"pass")
    def test_non_compensatory_fail(self):
        self.response["criteria"]["specific_insight"]["verdict"]="fail"
        self.assertEqual(parse_absolute(self.response,self.payload)["status"],"fail")
    def test_uncertain(self):
        self.response["criteria"]["ending"]["verdict"]="uncertain"
        self.assertEqual(parse_absolute(self.response,self.payload)["status"],"uncertain")
    def test_invalid_evidence(self):
        self.response["criteria"]["ending"]["evidence"]=["L99"]
        with self.assertRaises(ValueError): parse_absolute(self.response,self.payload)
    def test_selection(self):
        for args,v in [(("fail","fail"),"neither"),(("pass","fail"),"A"),(("fail","pass"),"B"),
                       (("uncertain","pass"),"unresolved"),(("pass","pass"),"compare"),
                       (("pass","pass","A","B"),"unresolved"),
                       (("pass","pass","tie","tie"),"tie"),(("pass","pass","B","B"),"B")]:
            with self.subTest(args=args): self.assertEqual(select(*args),v)

