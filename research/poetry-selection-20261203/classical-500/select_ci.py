import json,re
from build import *
f=ROOT/'var/datasets/poetry-public-2000/sources/classical-宋词--宋词三百首.json'
data=json.loads(f.read_text('utf-8'))
def batch(spec):
 rows=load();seen={norm(''.join(x['lines']))[:14] for x in old()+rows}
 for line in spec.strip().splitlines():
  idx,note=line.split('|',1);idx=int(idx);x=data[idx]
  key=norm(''.join(x['paragraphs']))[:14]
  if key in seen:print('skip duplicate',idx);continue
  text=''.join(x['paragraphs'])
  if any(c in text for c in ['□','�']):print('skip dirty',idx);continue
  r=source_row(x,f,idx,'词',note)
  tune=r['title'].split('・')[-1]
  r['title']=tune+'·'+re.sub(r'[^\u3400-\u9fff]','',r['lines'][0])[:9]
  rows.append(r);seen.add(key)
  if len(rows)%10==0:save(rows)
 save(rows);print('SAVED',len(rows))
