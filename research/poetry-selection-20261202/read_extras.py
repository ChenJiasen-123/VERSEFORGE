import json,pathlib,urllib.request,urllib.parse,concurrent.futures,hashlib
r=pathlib.Path('var/datasets/poetry-public-2000');src=r/'sources';out=r/'selected-modern';ats=json.loads((src/'modern-authors-tree.json').read_text())['tree']
plan={'胡适':['牵牛','你','小诗','艺术','八月四夜','中央公园作','无心肝的月亮','扔了？','怎么好?','蔚蓝的天上','醉与爱'],'刘半农':['歌','母亲','敲冰','案头','我们俩'],'朱湘':['答梦','还乡'],'冯雪峰':['有水下山来','伊在']}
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

