import json,sys
from pathlib import Path
from build import *
f=ROOT/'var/datasets/poetry-public-2000/sources/classical-全唐诗--唐诗三百首.json'
data=json.loads(f.read_text('utf-8'))
def batch(spec):
 rows=load(); seen={norm(''.join(x['lines']))[:14] for x in old()+rows}
 for line in spec.strip().splitlines():
  idx,note=line.split('|',1);idx=int(idx);x=data[idx]
  key=norm(''.join(x['paragraphs']))[:14]
  if key in seen:print('skip duplicate',idx);continue
  if any('[' in v or '□' in v or '�' in v for v in x['paragraphs']):print('skip dirty',idx);continue
  r=source_row(x,f,idx,'诗',note)
  # Curated anthology contains known misattributions; prefer explicit corrections.
  if idx==185:r['author']='温庭筠'
  rows.append(r);seen.add(key)
  if len(rows)%10==0:save(rows)
 save(rows);print('SAVED',len(rows))
