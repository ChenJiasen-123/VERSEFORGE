import json,pathlib,urllib.request,urllib.parse,concurrent.futures,hashlib
r=pathlib.Path('var/datasets/poetry-public-2000');src=r/'sources';out=r/'selected-modern';ats=json.loads((src/'modern-authors-tree.json').read_text())['tree']
plan={'废名':['掐花','街头','十二月十九日夜','镜','花盆','琴','荡舟','人间','偶成'],'朱自清':['赠友','灯光','北河沿的路灯','光明'],'俞平伯':['小伴','安静的绵羊','腊梅和山茶','春水船','儿语','晚风','愿你','假如你愿意','乐谱中之一行'],'康白情':['草儿','江南']}
jobs=[]
for a,titles in plan.items():
 tree=json.loads((src/('modern-'+a+'.json')).read_text())['tree'];folder=next(z['path'] for z in ats if z['path'].split('_')[0]==a)
 for title in titles:
  x=next((z for z in tree if z['path']==title+'.pt'),None)
  if x:jobs.append((a,title,folder,x))
def f(j):
 a,t,folder,x=j;p=out/(a+'--'+x['path'].replace('?','？'));u='https://raw.githubusercontent.com/sheepzh/poetry/a40636aeb393cb1a34817a6f1b4855e29ef78504/'+urllib.parse.quote('data/'+folder+'/'+x['path'])
 if not p.exists():p.write_bytes(urllib.request.urlopen(u,timeout=35).read())
 b=p.read_bytes();assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==x['sha'];return a,t,b.decode('utf8')
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
 for a,t,b in ex.map(f,jobs):print(a,t,b,flush=True)

