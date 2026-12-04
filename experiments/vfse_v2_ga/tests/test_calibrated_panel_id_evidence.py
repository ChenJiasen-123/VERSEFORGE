import unittest
from experiments.vfse_v2_ga.calibrated_panel_id_evidence import (
 attach_candidate_evidence, bind_id_evidence, validate_id_evidence,
)

class EvidenceTests(unittest.TestCase):
 def test_positions_do_not_renumber_across_stanzas(self):
  p=attach_candidate_evidence({},'题名','短句\n\n结尾')
  self.assertEqual(p['candidate_evidence_spans'],{'T':'题名','L1':'短句','L3':'结尾'})

 def test_ids_roundtrip_and_value_not_mutated(self):
  val={'dimensions':{'insight':{'evidence':['T','L3']}}}
  out=bind_id_evidence(val,lambda v:[],{'T':'原题','L3':'原行'})
  self.assertEqual(out['dimensions']['insight']['evidence'],['原题','原行'])
  self.assertEqual(out['dimensions']['insight']['evidence_ids'],['T','L3'])
  self.assertEqual(val['dimensions']['insight']['evidence'],['T','L3'])

 def test_fake_ids_repeated_ids_and_quotes_rejected(self):
  for example in (['L99'],['L1','L1'],['我编了另一行']):
   model={'dimensions':{'insight':{'evidence':example}}}
   self.assertTrue(validate_id_evidence(model,lambda v:[],{'L1':'原行'}))
 def test_existing_rubric_validation_preserved(self):
  model={'dimensions':{'insight':{'evidence':['L1']}}}
  self.assertEqual(validate_id_evidence(model,lambda v:['bad score'],{'L1':'原行'}),['bad score'])

