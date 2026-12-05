import json,difflib
from build import *
rows=load();targets={norm(''.join(x['lines']))[:6] for x in rows if x['genre']=='词'};idx={}
for f in sorted((ROOT/'var/datasets/poetry-public-2000/sources').glob('classical-宋词--ci.song.*.json')):
 for i,x in enumerate(json.loads(f.read_text('utf-8'))):
  key=norm(''.join(x['paragraphs'])[:24])[:6]
  if key in targets:idx.setdefault(key,[]).append((f.name,i,x))
changes=[]
for row in rows:
 if row['genre']!='词':continue
 key=norm(''.join(row['lines']))[:6];a=norm(''.join(row['lines']));c=[]
 for f,i,x in idx.get(key,[]):
  if cc.convert(x['author'])!=row['author']:continue
  b=norm(''.join(x['paragraphs']));sim=difflib.SequenceMatcher(None,a,b,autojunk=False).ratio()
  if sim>.88:c.append((len(b),sim,f,i,x))
 if not c:print('NO_MATCH',row['title']);continue
 n,sim,f,i,x=max(c,key=lambda v:(v[0],v[1]));b=norm(''.join(x['paragraphs']))
 if len(b)>len(a):
  diffs=[(a[aa:ab],b[ba:bb]) for op,aa,ab,ba,bb in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if op!='equal']
  print('MAIN_LONGER',row['title'],diffs)
  changes.append({'title':row['title'],'file':f,'index':i,'lines':[cc.convert(v) for v in x['paragraphs']],'diffs':diffs})
(HERE/'ci-main-comparison.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),'utf-8')
print('longer',len(changes))
