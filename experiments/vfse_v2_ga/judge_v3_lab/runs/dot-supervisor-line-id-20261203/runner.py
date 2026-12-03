"""Isolated two-case check of line-ID evidence, not a judge acceptance run."""
from pathlib import Path
import hashlib, json, sys
root=Path(r'C:\Users\Linza\Documents\workspace\VERSEFORGE')
sys.path.insert(0,str(root))
from experiments.vfse_v2_ga import judge_v3_calibration as m
from experiments.vfse_v2_ga.calibrated_panel import PROMPTS, validate_grounded
from experiments.vfse_v2_ga.calibrated_panel_id_evidence import EVIDENCE_CONTRACT, attach_candidate_evidence, validate_id_evidence, bind_id_evidence
from experiments.vfse_v2_ga.validation import validate_panel_v2_substance, validate_panel_v2_craft
from experiments.vfse_v2_ga.corpus import anonymous_references
original=m.LAB
out=Path(__file__).parent
cfg=m.load_config(m.CONFIG)
prior=m.read(original/'runs'/'dot-supervisor-pilot-20261203'/'live'/'budget.json')
if (prior['calls'],prior['total_tokens'])!=(21,85913):
 raise RuntimeError('shared budget snapshot changed; stop')
cfg['budget'].update(max_api_calls=4,max_total_tokens=120000,request_timeout=70,max_parse_retries=0)
cfg['evaluation']['rubric_version']+='-staged-id-transport-v1'
_, llm, _ = m.make_live_llms(cfg,out/'live',project_root=m.ROOT)
selection=m.load_selection(cfg,m.ROOT)
cases={c['id']:c for c in m.read(original/'dataset.json')['cases']}
sig=hashlib.sha256((m.judge_signature(cfg)+m.rubric_hash()+EVIDENCE_CONTRACT).encode()).hexdigest()
checks={}
print('STARTED: 2 cases x 2 supervisor roles; no intentional retries or repeats',flush=True)
for caseid in ('J008','J010'):
 case=cases[caseid]
 refs=[r for r in selection['references'] if r['poem_id']!=case.get('family') and r['text'].strip()!=case['text'].strip()]
 poem={'title':case.get('title') or '', 'text':case['text'],'lines':case['text'].splitlines()}
 data=attach_candidate_evidence(dict(reference_poems=anonymous_references(refs,include_title=True),
   task={'topic':case['topic'],'requirements':'现代短诗。评估标题与正文组成的完整作品。'},
   generated_poem=poem),poem['title'],poem['text'])
 cat=data['candidate_evidence_spans']
 roles={}
 for label,key,test in [('substance','PANEL_V2_SUBSTANCE_SYSTEM',validate_panel_v2_substance),('craft','PANEL_V2_CRAFT_SYSTEM',validate_panel_v2_craft)]:
  try:
   val,meta=llm.call_json(purpose='staged_line_id_'+label,system=PROMPTS[key]+'\n\n'+EVIDENCE_CONTRACT,
    user=json.dumps({**data,'kind':'vfse_v2_judge_'+label},ensure_ascii=False),max_tokens=cfg['evaluation']['judge_max_tokens'],
    temperature=cfg['evaluation']['judge_temperature'],thinking=cfg['evaluation'].get('judge_thinking'),
    validator=lambda v:validate_id_evidence(v,test,cat),cache_variant=caseid+':'+sig)
   bound=bind_id_evidence(val,test,cat)
   assert not validate_grounded(bound,test,poem)
   roles[label]={'passed':True,'graded_dimensions':len(bound['dimensions']),'result':bound}
   print('PASS',caseid,label,flush=True)
  except Exception as exc:
   roles[label]={'passed':False,'error':type(exc).__name__,'message':str(exc)[:220]}
   print('FAIL',caseid,label,type(exc).__name__,str(exc)[:150],flush=True)
 checks[caseid]=roles
 m.write(out/'result.json',dict(signature=sig,checks=checks,prior=prior,usage=llm.budget.summary(),accepted=False))
print('DONE',flush=True)

