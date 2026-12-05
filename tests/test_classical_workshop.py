import json,tempfile,unittest
from pathlib import Path
from poetry_agent.classical_workshop import run_workshop,canonical_poem,checks,Calls,rhythm_transition,decode_panel_json,restore_quote_breaks
ORIGINAL={'title':'雨夜故园','lines':['月落云山静','风归夜雨寒','春江花影乱','独客故乡安']}
REVISED={'title':'雨歇未归','lines':['月落云山静','风归夜雨寒','春江花影乱','坐久故人安']}
PLAN={'genre':'wujue','topic':'夜雨故园','max_lines':4,'requirements':['五言绝句'],'required_words':[],'forbidden_words':[],'directions':['夜雨','故园','归人'],'selected_direction':0,'pattern':'ze_no_rhyme','usage_scene':{'scene':'羁旅夜宿','audience':'故人','goal':'传达夜雨思归情味'}}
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
  if callable(value):value=value(data)
  if 'dimensions' in value and 'tool_observations' in data:
   value={**value,'rhythm_review':{'status':data['tool_observations']['rhythm']['status'],'basis':['核对工具报告；只代表基本谱范围'],'revision_constraints':['保护韵脚及已通过字位']},'technique_review':[], 'acceptance_review':value.get('acceptance_review',{k:{'status':'revise' if k=='clarity' and value['decision']=='revise' else 'pass','quote':data['generated_poem']['lines'][-1],'rationale':'固定验收结果'} for k in ('meter','clarity','naturalness','requirements')}), 'improvement_suggestions':value.get('improvement_suggestions',[]), 'scene_review':value.get('scene_review',{'status':'fit','scene':data['tool_observations']['usage_scene']['scene'],'audience':'邻友','quote':data['generated_poem']['lines'][-1],'rationale':'依本题判断适合酬赠，无须预设舞台用途'}), 'feedback_resolution':value.get('feedback_resolution',[{'id':r['id'],'resolved':True,'quote':data['generated_poem']['lines'][-1],'rationale':'本版已处理该意见'} for r in data['tool_observations']['required_feedback']])}
  return {'content':json.dumps(value,ensure_ascii=False)}
THIRD={'title':'第三份固定测试稿','lines':['月落云山静','风归夜雨寒','春江花影乱','夜半一灯安']}
FOURTH={'title':'第四份固定测试稿','lines':['月落云山静','风归夜雨寒','春江花影乱','独坐小窗寒']}
def edit(poem,decline=False):
 def response(data):
  return {'poem':poem,'accepted_suggestions':[{'id':r['id'],'action':'落实到末句，保留原有情味'} for r in data['editor_suggestions']],
          'declined_suggestions':['拒绝评审意见'] if decline else [],'change_notes':'固定测试修订'}
 return response
def accepted(poem):return [panel('substance',poem,False),panel('craft',poem,False)]
def outputs():
 return [PLAN,ORIGINAL,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,True),edit(REVISED),*accepted(REVISED),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)]
class WorkshopTests(unittest.TestCase):
 def test_default_live_transport_has_no_call_or_elapsed_time_cutoff(self):
  class LiveFixture(Client):mock=False
  with tempfile.TemporaryDirectory() as d:
   c=LiveFixture([{'v':0}]*181+[{'v':1}]);transport=Calls(c,Path(d));transport.started-=7200
   v,_=transport.call_json(purpose='test',system='s',user={},validator=lambda r:[] if r['v']==1 else ['继续修复'])
   self.assertEqual(v,{'v':1});self.assertEqual(transport.count,182)
   self.assertIsNone(transport.limit);self.assertIsNone(transport.seconds)

 def test_resume_preserves_accepted_works_and_pending_version_without_regenerating_them(self):
  with tempfile.TemporaryDirectory() as d:
   first=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,*accepted(ORIGINAL),THIRD]),directory=d,max_calls=5)
   c=Client([*accepted(THIRD),FOURTH,*accepted(FOURTH)])
   resumed=run_workshop('五言绝句',client=c,resume_record=first)
   self.assertEqual(resumed['status'],'completed');self.assertEqual(resumed['accepted_count'],3)
   self.assertEqual([v['poem'] for v in resumed['versions']],[ORIGINAL,THIRD,FOURTH])
   self.assertEqual(resumed['accepted_indices'],[0,1,2]);self.assertEqual(resumed['budget'],{'max_calls':None,'seconds':None})
   self.assertEqual(len(c.requests),5);self.assertNotIn('panel_error',resumed)

 def test_optional_improvements_do_not_block_acceptance_or_trigger_edits(self):
  seats=accepted(ORIGINAL)
  for seat in seats:seat['improvement_suggestions']=[{'quote':ORIGINAL['lines'][-1],'problem':'仍可增强余味','suggestion':'可尝试另一种收束','preserve':'清楚自然'}]
  with tempfile.TemporaryDirectory() as d:
   c=Client([PLAN,ORIGINAL,*seats,THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)])
   r=run_workshop('五言绝句',client=c,directory=d)
   self.assertEqual(r['accepted_count'],3);self.assertEqual(r['rounds'],[])
   self.assertTrue(r['versions'][0]['panel_accepted'])

 def test_selected_improvement_generates_a_new_version_and_retries_until_priorities_pass(self):
  chosen={'id':'craft-improve-0','reviewer':'craft','quote':ORIGINAL['lines'][-1],'problem':'可提升余味','suggestion':'换结尾','preserve':'平仄清晰自然'}
  previous={'poem':ORIGINAL,'selected_improvements':[chosen],'feedback':{'decision':'selected_improvements'}}
  sequence=[PLAN,*accepted(ORIGINAL),edit(REVISED),panel('substance',REVISED,True),panel('craft',REVISED,True),edit(THIRD),*accepted(THIRD)]
  with tempfile.TemporaryDirectory() as d:
   c=Client(sequence);r=run_workshop('五言绝句',client=c,directory=d,previous_round=previous)
   self.assertEqual(r['target_accepted_count'],1);self.assertEqual(r['accepted_indices'],[2])
   self.assertEqual(r['poem'],THIRD);self.assertEqual(len(r['rounds']),2)
   self.assertEqual(c.requests[3][1]['editor_suggestions'],[chosen])
   self.assertFalse(r['versions'][1]['panel_accepted'])

 def test_keep_is_rejected_if_any_priority_remains_pending(self):
  bad=panel('substance',ORIGINAL,False)
  bad['acceptance_review']={k:{'status':'pending' if k=='meter' else 'pass','quote':ORIGINAL['lines'][0],'rationale':'读音待核'} for k in ('meter','clarity','naturalness','requirements')}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,bad,bad]),directory=d)
   self.assertEqual(r['accepted_count'],0);self.assertIn('优先验收未通过',r['panel_error'])

 def test_adjacent_quote_restores_only_line_breaks_never_changed_or_skipped_words(self):
  value={'quote':'甲，乙。','evidence':['甲，乙。','甲乙。','甲，丙。']}
  changes=restore_quote_breaks(value,'题\n甲，\n乙。')
  self.assertEqual(value,{'quote':'甲，\n乙。','evidence':['甲，\n乙。','甲乙。','甲，丙。']})
  self.assertEqual(len(changes),2)

 def test_live_protocol_recovery_does_not_stop_after_two_failures(self):
  class LiveFixture(Client):mock=False
  with tempfile.TemporaryDirectory() as d:
   client=LiveFixture([{'v':0},{'v':0},{'v':1}]);transport=Calls(client,Path(d),max_calls=5)
   value,_=transport.call_json(purpose='test',system='s',user={},validator=lambda v:[] if v['v']==1 else ['协议错误'])
   self.assertEqual(value,{'v':1});self.assertEqual(transport.count,3)

 def test_truncated_live_review_retries_with_more_output_space(self):
  from unittest.mock import patch
  class Truncated(Client):
   mock=False
   def complete(self,*args,**kwargs):
    self.requests.append(kwargs)
    if len(self.requests)==1:raise RuntimeError('模型输出未正常结束（length）')
    return {'content':'{}'}
  with tempfile.TemporaryDirectory() as d,patch('poetry_agent.classical_workshop.time.sleep'):
   c=Truncated([]);Calls(c,Path(d)).call_json(purpose='test',system='s',user={},max_tokens=3200)
   self.assertEqual([r['max_tokens'] for r in c.requests],[3200,6400])

 def test_first_seat_is_visible_even_when_second_seat_has_not_returned(self):
  bad=panel('craft',ORIGINAL,False);bad['scene_review']=None
  with tempfile.TemporaryDirectory() as d:
   snapshots=[]
   r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,panel('substance',ORIGINAL,True),bad,bad]),directory=d,
      progress=lambda phase,record:snapshots.append(json.loads(json.dumps(record))))
   self.assertEqual(r['accepted_count'],0)
   self.assertEqual(r['versions'][0]['panel']['review']['split_raw']['substance']['decision'],'revise')
   self.assertTrue(any(v.get('versions') and 'substance' in v['versions'][0].get('panel',{}).get('review',{}).get('split_raw',{}) for v in snapshots))

 def test_revises_until_both_seats_accepts_then_delivers_three_distinct_works(self):
  with tempfile.TemporaryDirectory() as d:
   snapshots=[];c=Client(outputs());r=run_workshop('写五言绝句，夜雨故园',client=c,directory=d,progress=lambda phase,record:snapshots.append((phase,json.loads(json.dumps(record)))))
   self.assertEqual(r['status'],'completed');self.assertEqual(r['accepted_count'],3)
   self.assertEqual(r['original'],ORIGINAL);self.assertEqual(r['poem'],REVISED)
   self.assertEqual(r['accepted_indices'],[1,2,3]);self.assertEqual(r['recommended_index'],1)
   self.assertEqual([v['poem'] for v in r['versions']],[ORIGINAL,REVISED,THIRD,FOURTH])
   self.assertIsNone(r['human_review']);self.assertFalse(r['await_user_before_next_round'])
   self.assertEqual(r['rounds'][0]['parent_index'],0)
   self.assertTrue(any(phase=='checking' and len(row['versions'])==2 and 'panel' not in row['versions'][1] for phase,row in snapshots))
   self.assertEqual(json.loads(Path(d,'record.json').read_text(encoding='utf8'))['accepted_count'],3)
   requirements=c.requests[4][1]['editor_suggestions'];self.assertEqual(len(requirements),2)
   self.assertEqual(c.requests[5][1]['tool_observations']['required_feedback'],requirements)
   self.assertEqual(c.requests[8][1]['tool_observations']['existing_accepted_works'],[REVISED])
   self.assertNotIn('你是最终裁决者',c.requests[4][0])
   self.assertIn('实际用途',c.requests[2][0]);self.assertIn('过度雕琢',c.requests[3][0])

 def test_unverified_allusion_stays_pending_without_discarding_review(self):
  class UnverifiedClient(Client):
   def complete(self,system,user,**kwargs):
    response=super().complete(system,user,**kwargs);value=json.loads(response['content'])
    if 'technique_review' in value:
     value['technique_review']=[{'name':'用典','quote':ORIGINAL['lines'][0],'mechanism':'以雨声带出人情','effect':'将叙事落到声响','source_status':'verified','source_basis':'未经工具核实的模型推断'}]
    return {'content':json.dumps(value,ensure_ascii=False)}
  with tempfile.TemporaryDirectory() as d:
   client=UnverifiedClient([PLAN,ORIGINAL,*accepted(ORIGINAL),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)])
   result=run_workshop('写五言绝句',client=client,directory=d,max_rounds=0)
   self.assertEqual(result['status'],'completed');self.assertEqual(result['poem'],ORIGINAL)
   for seat in result['versions'][0]['panel']['review']['split_raw'].values():
    self.assertEqual(seat['technique_review'][0]['source_status'],'pending')
   rows=[json.loads(line) for line in Path(d,'api-calls.jsonl').read_text(encoding='utf8').splitlines()]
   self.assertEqual(rows[-1]['allusion_status_normalization']['to'],'pending')
   self.assertEqual(json.loads(rows[-1]['response']['content'])['technique_review'][0]['source_status'],'verified')

 def test_three_rounds_do_not_stop_after_one_and_keep_full_feedback_history(self):
  sequence=[PLAN,ORIGINAL,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,False),edit(REVISED),
   panel('substance',REVISED,False),panel('craft',REVISED,True),edit(THIRD),*accepted(THIRD),
   FOURTH,*accepted(FOURTH),ORIGINAL,*accepted(ORIGINAL)]
  with tempfile.TemporaryDirectory() as d:
   c=Client(sequence);r=run_workshop('写五言绝句',client=c,directory=d)
   self.assertEqual(r['accepted_count'],3);self.assertEqual(len(r['rounds']),2)
   self.assertEqual([v['revision'] for v in r['versions'][:3]],[0,1,2])
   self.assertEqual(len(r['versions'][2]['required_feedback']),1)
   self.assertEqual(len(r['works'][0]['resolved_feedback']),2)
   self.assertEqual(r['versions'][2]['parent_index'],1)

 def test_clause_count_is_based_on_punctuation_not_array_entries(self):
  p=canonical_poem({'title':'诗','lines':['一二三四五，六七八九十。']*8})
  self.assertEqual(len(p['lines']),16)
  r=checks(p,{'genre':'gushi','topic':'试验'},'五言古诗，八至十二句')
  self.assertTrue(any('实际16句' in x for x in r['shape_issues']))
 def test_bad_evidence_never_becomes_a_valid_review(self):
  bad=panel('substance',ORIGINAL,True);bad['suggestions'][0]['quote']='不在原诗'
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句',client=Client([PLAN,ORIGINAL,bad,bad]),directory=d)
   self.assertEqual(r['status'],'incomplete');self.assertIsNone(r['poem']);self.assertEqual(r['versions'][0]['poem'],ORIGINAL)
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

 def test_continuation_preserves_selected_poem_and_user_feedback(self):
  previous={'parent_job_id':'prior','iteration_number':2,'poem':ORIGINAL,'feedback':{'decision':'candidate','comment':'减少意象重复'}}
  sequence=[PLAN,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,True),*outputs()[4:]]
  with tempfile.TemporaryDirectory() as d:
   c=Client(sequence);r=run_workshop('写五言绝句',client=c,directory=d,previous_round=previous)
   self.assertEqual(r['iteration_number'],2);self.assertEqual(r['parent_job_id'],'prior')
   self.assertEqual(r['accepted_count'],1);self.assertEqual(r['original'],ORIGINAL)
   self.assertEqual(r['incoming_user_review']['comment'],'减少意象重复')
   self.assertFalse(r['await_user_before_next_round'])
   self.assertEqual(c.requests[0][1]['previous_poem'],ORIGINAL)
   self.assertEqual(r['versions'][0]['required_feedback'][0]['id'],'user-feedback')
   self.assertIn('user-feedback',r['versions'][1]['resolved_feedback_ids'])

 def test_budget_exhaustion_retains_accepted_work_and_unreviewed_latest_version(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client([PLAN,ORIGINAL,*accepted(ORIGINAL),THIRD])
   r=run_workshop('五言绝句',client=c,directory=d,max_calls=5)
   self.assertEqual(r['status'],'incomplete');self.assertEqual(r['accepted_count'],1)
   self.assertEqual(r['stop_reason'],'budget_exhausted');self.assertEqual(r['calls'],5)
   self.assertEqual(r['poem'],ORIGINAL);self.assertEqual(r['versions'][-1]['poem'],THIRD)
   self.assertNotIn('panel',r['versions'][-1]);self.assertFalse(r['versions'][-1]['panel_accepted'])

 def test_duplicate_body_and_title_changes_do_not_count_as_another_work(self):
  duplicate={**ORIGINAL,'title':'只是换标题'}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,*accepted(ORIGINAL),duplicate,*accepted(duplicate),THIRD,*accepted(THIRD)]),directory=d,max_rounds=0)
   self.assertEqual(r['accepted_count'],2);self.assertEqual(r['status'],'incomplete')
   self.assertFalse(r['versions'][1]['panel_accepted'])

 def test_writer_cannot_decline_panel_advice_or_hide_unchanged_body(self):
  for bad_edit in (edit(REVISED,True),edit({**ORIGINAL,'title':'仅换标题'})):
   with self.subTest(bad_edit=bad_edit),tempfile.TemporaryDirectory() as d:
    r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,True),bad_edit,bad_edit]),directory=d)
    self.assertEqual(r['status'],'incomplete');self.assertEqual(r['accepted_count'],0)
    self.assertEqual(r['versions'][0]['poem'],ORIGINAL)

 def test_one_seat_cannot_accept_unresolved_advice(self):
  bad=panel('substance',REVISED,False);bad['feedback_resolution']=[]
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,panel('substance',ORIGINAL,True),panel('craft',ORIGINAL,True),edit(REVISED),bad,bad]),directory=d)
   self.assertEqual(r['accepted_count'],0);self.assertIn('全部历史意见',r['panel_error'])
   self.assertEqual(len(r['versions']),2)

 def test_scene_review_is_mandatory_and_cannot_say_keep_while_requesting_scene_repair(self):
  for scene in (None,{'status':'revise','scene':'咏唱','audience':'听众','quote':ORIGINAL['lines'][0],'rationale':'本句难以听懂'}):
   bad=panel('substance',ORIGINAL,False);bad['scene_review']=scene
   with self.subTest(scene=scene),tempfile.TemporaryDirectory() as d:
    r=run_workshop('五言绝句',client=Client([PLAN,ORIGINAL,bad,bad]),directory=d)
    self.assertEqual(r['accepted_count'],0);self.assertEqual(r['status'],'incomplete')

 def test_default_requires_regulated_verse_and_explicit_other_form_is_allowed(self):
  from poetry_agent.classical_workshop import allows_non_regulated
  self.assertFalse(allows_non_regulated('写古代诗歌'));self.assertFalse(allows_non_regulated('不要写古风'))
  for prompt in ('写古体诗','填一首宋词','写一支散曲','词牌：如梦令'):
   self.assertTrue(allows_non_regulated(prompt),prompt)
  bad={**PLAN,'genre':'gushi'}
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'必须选择近体诗'):
    run_workshop('写古代诗歌',client=Client([bad,bad]),directory=d)
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写古体诗',client=Client([bad,ORIGINAL,*accepted(ORIGINAL),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)]),directory=d)
   self.assertEqual(r['task']['genre'],'gushi');self.assertEqual(r['accepted_count'],3)

 def test_explicit_named_form_uses_exact_user_evidence_without_requiring_a_fixed_name_list(self):
  plan={**PLAN,'genre':'ci','explicit_form_request':{'genre':'ci','form_name':'减字木兰花','quote':'写一首减字木兰花'}}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写一首减字木兰花',client=Client([plan,ORIGINAL,*accepted(ORIGINAL),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)]),directory=d)
   self.assertEqual(r['task']['genre'],'ci');self.assertEqual(r['accepted_count'],3)
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'必须选择近体诗'):
    run_workshop('写古代诗歌',client=Client([plan,plan]),directory=d)

 def test_literary_decision_belongs_to_panel_and_tool_findings_remain_visible(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client([PLAN,ORIGINAL,*accepted(ORIGINAL),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)])
   r=run_workshop('五言绝句',client=c,directory=d)
   self.assertEqual(r['accepted_count'],3)
   self.assertFalse(r['quality_verified'])
   self.assertIn('shape_issues',c.requests[2][1]['tool_observations'])
   self.assertIn('你是最终裁决者',c.requests[2][0]);self.assertIn('不统一要求一次听懂',c.requests[2][0])

 def test_exact_premature_root_closure_is_repaired_without_losing_fields(self):
  text='{"dimensions":{"x":1}},"rhythm_review":{"status":"failed"},"technique_review":[]}'
  value,repair=decode_panel_json(text)
  self.assertEqual(value,{'dimensions':{'x':1},'rhythm_review':{'status':'failed'},'technique_review':[]})
  self.assertIsNotNone(repair)
  for bad in ('{"x":1}{"x":2}','{"x":1},"arbitrary":2}','{"x":1},"x":2,"technique_review":[]}'):
   with self.assertRaises(ValueError):decode_panel_json(bad)

 def test_tool_meter_failure_cannot_be_passed_by_panel(self):
  failed={'title':'按韵表出律的固定测试稿','lines':['檐雨敲空盏','邻翁劝客尝','归途鞋尚湿','灯下坐偏长']}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句',client=Client([PLAN,failed,*accepted(failed)]),directory=d)
   self.assertEqual(r['status'],'incomplete');self.assertEqual(r['accepted_count'],0)
   self.assertIn('平仄',r['panel_error'])

 def test_missing_required_word_blocks_requirements_acceptance(self):
  plan={**PLAN,'requirements':['五言绝句','必用词：茶'],'required_words':['茶']}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句，夜雨故园',client=Client([plan,ORIGINAL,*accepted(ORIGINAL)]),directory=d)
   self.assertEqual(r['status'],'incomplete');self.assertEqual(r['accepted_count'],0)
   self.assertIn('扣题',r['panel_error'])

 def test_pending_tone_reading_does_not_block_acceptance(self):
  pending={**ORIGINAL,'lines':['月落云山静','风归夜雨寒','春深花影乱','独客故乡安']}
  with tempfile.TemporaryDirectory() as d:
   r=run_workshop('写五言绝句，夜雨故园',client=Client([PLAN,pending,*accepted(pending),THIRD,*accepted(THIRD),FOURTH,*accepted(FOURTH)]),directory=d)
   self.assertEqual(r['status'],'completed');self.assertEqual(r['accepted_count'],3)
   hard=r['versions'][0]['checks']['rhythm']['hard_requirements']
   self.assertEqual([x['id'] for x in hard],['tone','rhyme'])
   self.assertEqual(hard[0]['status'],'unknown')
   self.assertIn('待核',r['versions'][0]['checks']['rhythm']['summary'])

 def test_ping_rhyme_couplet_check_verifies_contrast_adhesion_and_rhyme(self):
  from poetry_agent.qijue_profiles import specification
  from poetry_agent.qijue_forms import couplet_check
  target=specification('ping_rhyme')
  rows=[{'line':n+1,'character':i+1,'kind':'tone','status':'pass','actual_tone':tone}
        for n,pattern in enumerate(target['tones']) for i,tone in enumerate(pattern)]
  rows.append({'kind':'rhyme','status':'pass','groups':['寒','寒','寒']})
  self.assertEqual(couplet_check({'findings':rows})['status'],'pass')
  broken=[dict(r) for r in rows]
  line1=[r for r in broken if r.get('line')==1 and r.get('kind')=='tone']
  line2=[r for r in broken if r.get('line')==2 and r.get('kind')=='tone']
  line2[1]['actual_tone']=line1[1]['actual_tone']
  self.assertEqual(couplet_check({'findings':broken})['status'],'failed')

 def test_qijue_defaults_to_ping_rhyme_first_line_rhyme_unless_stated(self):
  from poetry_agent.classical_workshop import normalize_plan
  plan={**PLAN,'genre':'qijue','pattern':'ze_no_rhyme'}
  self.assertEqual(normalize_plan(dict(plan),'写七言绝句')['pattern'],'ping_rhyme')
  self.assertEqual(normalize_plan(dict(plan),'写仄起七绝')['pattern'],'ze_no_rhyme')
