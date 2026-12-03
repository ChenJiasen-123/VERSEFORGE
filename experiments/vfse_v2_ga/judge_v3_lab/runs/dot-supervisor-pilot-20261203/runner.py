"""Bounded continuation of the existing calibrated_v2 supervisor pilot."""
from pathlib import Path
import shutil,sys
root=Path(r'C:\Users\Linza\Documents\workspace\VERSEFORGE')
sys.path.insert(0,str(root))
from experiments.vfse_v2_ga import judge_v3_calibration as mod
original=mod.LAB
mod.LAB=original/'runs'/'dot-supervisor-pilot-20261203'
mod.LAB.mkdir(parents=True,exist_ok=True)
shutil.copy2(original/'dataset.json',mod.LAB/'dataset.json')
# Only reuse exact-signature existing decisions. Preserve prior experiments and reports.
from experiments.vfse_v2_ga.discovery_judge import rubric_hash
cfg=mod.load_config(mod.CONFIG)
sig=mod.judge_signature(cfg)
rh=rubric_hash()
scores=mod.LAB/'scores';scores.mkdir(exist_ok=True)
for p in (original/'scores').glob('*.json'):
 x=mod.read(p)
 if (x.get('judge_signature'),x.get('rubric_hash'))==(sig,rh):
  shutil.copy2(p,scores/p.name)
load=mod.load_config
def capped(path):
 c=load(path)
 c['budget'].update(max_api_calls=32,max_total_tokens=450000,request_timeout=70,max_parse_retries=1)
 return c
mod.load_config=capped
print('STARTED CALIBRATED V2: 8 CASES, 32 CALLS, 450000 TOKENS MAX',flush=True)
status=mod.score(limit=8,workers=4)
mod.report()
print('PILOT_COMPLETE' if status else 'PILOT_INCOMPLETE',flush=True)
raise SystemExit(0 if status else 2)

