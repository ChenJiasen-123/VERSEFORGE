import json,tempfile,unittest
from pathlib import Path
from poetry_agent.classical_workshop import run_workshop,canonical_poem,checks,Calls,rhythm_transition,decode_panel_json
ORIGINAL={'title':'小巷茶','lines':['檐雨敲空盏','邻翁劝客尝','归途鞋尚湿','灯下坐偏长']}
REVISED={'title':'雨歇未归','lines':['檐雨敲空盏','邻翁劝客尝','归途鞋尚湿','灯下话偏长']}
PLAN={'genre':'wujue','topic':'邻家留茶','max_lines':4,'requirements':['五言绝句'],'required_words':[],'forbidden_words':[],'directions':['留茶','借伞','候雨'],'selected_direction':0,'pattern':'ze_no_rhyme'}
def panel(kind,poem,revise):
 dims=('original_macro_insight','topic_adherence','originality') if kind=='substance' else ('audacious_vividness','anti_cliche_clarity','literary_quality')
 r={'dimensions':{d:{'score':3.5,'evidence':[poem['lines'][-1]],'rationale':'收束值得细读','uncertainty':'medium'} for d in dims},'overall_notes':'保留留茶的温暖','confidence':'medium','decision':'revise' if revise else 'keep','suggestions':[{'quote':poem['lines'][-1],'problem':'情味偏泛','suggestion':'加入袖暖动作','preserve':'不舍离开的意味'}] if revise else []}
 if kind=='substance':r['clarity_depth_gap_flag']=False
 return r
class Client:
 model='original-fixture';mock=True
 def __init__(self,outputs):self.outputs=iter(outputs);self.requests=[]
 def complete(self,system,user,**kw):
  data=json.loads(user);self.requests.append((system,data));value=next(self.outputs)
  if 'dimensions' in value and 'tool_observations' in data:
   value={**value,'rhythm_review':{'status':data['tool_observations']['rhythm']['status'],'basis':['核对工具报告；只代表基本谱范围'],'revision_constraints':['保护韵脚及已通过字位']},'technique_review':[]}
  return {'content':json.dumps(value,ensure_ascii=False)}
def outputs(ba='1'):
 return [PLAN,ORIGINAL,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,True),{'poem':REVISED,'accepted_suggestions':['补动作'],'declined_suggestions':[],'change_notes':'保留情味'},panel('substance',REVISED,False),panel('craft',REVISED,False),{'winner':'2','evidence_1':ORIGINAL['lines'][-1],'evidence_2':REVISED['lines'][-1],'rationale':'新版有动作','confidence':'high'},{'winner':ba,'evidence_1':REVISED['lines'][-1],'evidence_2':ORIGINAL['lines'][-1],'rationale':'比较收束','confidence':'high'}]
class WorkshopTests(unittest.TestCase):
 def test_real_gen8_panel_and_swapped_comparison_keep_all_versions(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client(outputs());r=run_workshop('写五言绝句，邻家留茶',client=c,directory=d)
   self.assertEqual(r['original'],ORIGINAL);self.assertEqual(r['poem'],REVISED)
   self.assertEqual(r['recommended_index'],1);self.assertIsNone(r['human_review'])
   self.assertEqual(r['rounds'][0]['comparison']['consistent_wins_b'],1)
   self.assertEqual(len(r['versions']),2);self.assertTrue(Path(d,'api-calls.jsonl').exists())
   self.assertIn('你负责情味',c.requests[2][0]);self.assertNotIn('平淡温和的日常抒情小品',c.requests[3][0])
 def test_unverified_allusion_stays_pending_without_discarding_review(self):
  class UnverifiedClient(Client):
   def complete(self,system,user,**kwargs):
    response=super().complete(system,user,**kwargs)
    value=json.loads(response['content'])
    if 'technique_review' in value:
     value['technique_review']=[{'name':'用典','quote':ORIGINAL['lines'][0],
       'mechanism':'以雨声带出人情','effect':'将叙事落到声响',
       'source_status':'verified','source_basis':'未经工具核实的模型推断'}]
    return {'content':json.dumps(value,ensure_ascii=False)}
  with tempfile.TemporaryDirectory() as d:
   client=UnverifiedClient([PLAN,ORIGINAL,panel('substance',ORIGINAL,False),panel('craft',ORIGINAL,False)])
   result=run_workshop('写五言绝句',client=client,directory=d,max_rounds=0)
   self.assertNotEqual(result['status'],'partial')
   self.assertEqual(result['poem'],ORIGINAL)
   self.assertEqual(len(client.requests),4)
   passes=result['versions'][0]['panel']['review']['split_raw']
   for seat in passes.values():
    self.assertEqual(seat['technique_review'][0]['source_status'],'pending')
    self.assertIn('出处待核',seat['technique_review'][0]['source_basis'])
   rows=[json.loads(line) for line in Path(d,'api-calls.jsonl').read_text(encoding='utf8').splitlines()]
   self.assertEqual(rows[-1]['allusion_status_normalization']['to'],'pending')
   self.assertEqual(json.loads(rows[-1]['response']['content'])['technique_review'][0]['source_status'],'verified')

 def test_position_flip_retains_original_but_keeps_rejected_draft(self):
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句',client=Client(outputs('2')),directory=d)
   self.assertEqual(r['poem'],ORIGINAL);self.assertEqual(len(r['versions']),2)
   self.assertEqual(r['stop_reason'],'no_clear_improvement')
 def test_clause_count_is_based_on_punctuation_not_array_entries(self):
  p=canonical_poem({'title':'诗','lines':['一二三四五，六七八九十。']*8})
  self.assertEqual(len(p['lines']),16)
  r=checks(p,{'genre':'gushi','topic':'试验'},'五言古诗，八至十二句')
  self.assertTrue(any('实际16句' in x for x in r['shape_issues']))
 def test_bad_evidence_never_becomes_a_valid_review(self):
  bad=panel('substance',ORIGINAL,True);bad['suggestions'][0]['quote']='不在原诗'
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句',client=Client([PLAN,ORIGINAL,bad,bad]),directory=d)
   self.assertEqual(r['status'],'partial');self.assertEqual(r['poem'],ORIGINAL)
   self.assertIn('引文',r['panel_error'])

 def test_protocol_retry_contains_failed_output_and_keeps_exact_grounding(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client([{'quote':'错引'}, {'quote':'原句'}]);t=Calls(c,Path(d))
   v,_=t.call_json(purpose='repair-test',system='s',user={'poem':{'text':'原句'}},validator=lambda v: [] if v['quote']=='原句' else ['引文不在原文'])
   self.assertEqual(v['quote'],'原句')
   repair=c.requests[1][1]['protocol_repair']
   self.assertEqual(repair['previous_output'],{'quote':'错引'})
   self.assertIn('不拼接跨行',repair['instruction'])

 def test_regression_guard_compares_each_position_even_if_both_failed(self):
  def report(statuses):
   return {'rule_source':'same','lexicon_provenance':{'v':1},'findings':[{'kind':'tone','line':1,'character':i+1,'text':c,'expected_tone':'P','status':v} for i,(c,v) in enumerate(zip('甲乙',statuses))]}
  def check(statuses):
   return {'rhythm':{'status':'failed','body_sha256':'test','meter':{'target':{'id':'same'},'report':report(statuses)}}}
  poem={'title':'试','lines':['甲乙']};before={'poem':poem,'checks':check(['failed','pass'])}
  worse=rhythm_transition(before,check(['failed','failed']),poem)
  self.assertEqual(worse['status'],'blocked');self.assertFalse(worse['allow_recommendation'])
  uncertain=rhythm_transition(before,check(['unknown','pass']),poem)
  self.assertEqual(uncertain['status'],'pending');self.assertFalse(uncertain['allow_recommendation'])
  stable=rhythm_transition(before,check(['failed','pass']),poem)
  self.assertTrue(stable['allow_recommendation']);self.assertFalse(stable['overall_meter_certified'])
 def test_missing_meter_cannot_be_promoted_as_preserved_rhythm(self):
  before={'poem':ORIGINAL,'checks':{'rhythm':{'status':'pending','body_sha256':'old'}}}
  result=rhythm_transition(before,{'rhythm':{'status':'pending','body_sha256':'new'}},REVISED)
  self.assertEqual(result['status'],'pending');self.assertFalse(result['allow_recommendation'])

 def test_continuation_uses_saved_user_poem_and_feedback_then_pauses(self):
  previous={'parent_job_id':'prior','iteration_number':2,'poem':ORIGINAL,'feedback':{'decision':'original','comment':'减少同一意象重复，加大用典'}}
  with tempfile.TemporaryDirectory() as d:
   c=Client([PLAN,*outputs()[2:]])
   r=run_workshop('写五言绝句',client=c,directory=d,previous_round=previous)
   self.assertEqual(r['iteration_number'],2);self.assertEqual(r['parent_job_id'],'prior')
   self.assertEqual(r['incoming_user_review']['comment'],previous['feedback']['comment'])
   self.assertEqual(r['original'],ORIGINAL);self.assertEqual(len(r['rounds']),1)
   self.assertTrue(r['await_user_before_next_round']);self.assertIsNone(r['human_review'])
   self.assertEqual(c.requests[0][1]['previous_poem'],ORIGINAL)
   edit=c.requests[3][1]
   self.assertEqual(edit['previous_user_round']['feedback']['comment'],previous['feedback']['comment'])
   self.assertIn('加大用典力度',c.requests[3][0])
 def test_rejects_automatic_multi_round_run(self):
  with self.assertRaises(ValueError):run_workshop('诗',max_rounds=2)

 def test_exact_premature_root_closure_is_repaired_without_losing_fields(self):
  text='{"dimensions":{"x":1}},"rhythm_review":{"status":"failed"},"technique_review":[]}'
  value,repair=decode_panel_json(text)
  self.assertEqual(value,{'dimensions':{'x':1},'rhythm_review':{'status':'failed'},'technique_review':[]})
  self.assertIsNotNone(repair)
  for bad in ('{"x":1}{"x":2}','{"x":1},"arbitrary":2}','{"x":1},"x":2,"technique_review":[]}'):
   with self.assertRaises(ValueError):decode_panel_json(bad)
