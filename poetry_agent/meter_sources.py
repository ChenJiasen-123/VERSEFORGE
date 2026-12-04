"""Bounded primary-source discovery for missing meter/rhyme references."""
import hashlib,json,re,time,threading
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode,quote,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
CACHE=ROOT/'var/meter-sources'
HOSTS={'zh.wikisource.org','ccddb.net'}
LOCK=threading.Lock()
TRANSLATE=str.maketrans('净鹧鸪忆渔满临风蝶鹊桥兰浣声慢黄钟吕调双宫','淨鷓鴣憶漁滿臨風蝶鵲橋蘭浣聲慢黃鐘呂調雙宮')
class Redirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if urlsplit(newurl).scheme!='https' or urlsplit(newurl).hostname not in HOSTS:raise ValueError('谱源重定向超出资料站点')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
class Text(HTMLParser):
 def __init__(self):super().__init__();self.parts=[];self.skip=0
 def handle_starttag(self,tag,attrs):
  if tag in ('script','style'):self.skip+=1
  if tag in ('p','div','br','li','h1','h2','h3','h4','tr'):self.parts.append('\n')
 def handle_endtag(self,tag):
  if tag in ('script','style') and self.skip:self.skip-=1
 def handle_data(self,data):
  if not self.skip:self.parts.append(data)
 def value(self):return re.sub(r'\n[ \t]*\n+','\n',''.join(self.parts)).strip()
def http_json(url,timeout=7):
 parsed=urlsplit(url)
 if parsed.scheme!='https' or parsed.hostname not in HOSTS or parsed.username or parsed.port not in (None,443):raise ValueError('无效谱源')
 req=Request(url,headers={'User-Agent':'Verseforge-Meter-Reference/1.0','Accept':'application/json'})
 with build_opener(Redirect()).open(req,timeout=timeout) as r:
  data=r.read(2500001)
  if len(data)>2500000:raise ValueError('谱源页面过大')
  return json.loads(data)
def form_name(poem,request='',task_data=None):
 data=task_data or {};query=poem.get('title','')+' '+request
 from .classical_learning import library
 names={'天净沙','鹧鸪天','忆江南','水调歌头','浣溪沙','念奴娇','一剪梅','蝶恋花','清平乐','满江红','水龙吟','如梦令','临江仙'}
 for row in library():
  pieces=row['title'].split('·')
  if len(pieces)>1:
   name=pieces[1] if any(x in pieces[0] for x in ('双调','仙吕','南吕','中吕','越调','黄钟','正宫','商调')) else pieces[0]
   if 2<=len(name)<=10 and not any(x in name for x in ('二首','三首','题','（')):names.add(name)
 for name in sorted(names,key=len,reverse=True):
  if name in query or name.translate(TRANSLATE) in query:return name
 genre=data.get('genre')
 return {'wujue':'五言绝句','qijue':'七言绝句','wulv':'五言律诗','qilv':'七言律诗'}.get(genre)
def discover(poem,task_data=None,request='',fetch=http_json,cache_dir=CACHE,force=False):
 name=form_name(poem,request,task_data)
 if not name:return {'status':'form_unresolved','sources':[],'queries':[],'message':'尚不能从题目与作品确定牌名；没有把正文发送到搜索站点。'}
 key=hashlib.sha256(name.encode()).hexdigest()[:24];cache=Path(cache_dir)/key
 with LOCK:
  manifest=cache/'manifest.json'
  seeds_path=ROOT/'poetry_agent/data/meter-source-seeds.json'
  if fetch is http_json and not force and seeds_path.exists():
   seed=json.loads(seeds_path.read_text(encoding='utf-8')).get(name)
   if seed:
    snap=ROOT/seed['snapshot']
    if snap.exists() and hashlib.sha256(snap.read_bytes()).hexdigest()==seed['sha256']:
     return {'form':name,'status':'sources_found','sources':[seed],'queries':[],
             'cache_hit':True,'retrieved_via':'previously_inspected_primary_source',
             'scope':'使用已有实际谱源缓存，尚不等于作品全部合律'}
  if manifest.exists() and not force:
   saved=json.loads(manifest.read_text(encoding='utf-8'))
   ttl=86400*7 if saved.get('sources') else 300
   if time.time()-saved.get('timestamp',0)<ttl:return {**saved,'cache_hit':True}
  cache.mkdir(parents=True,exist_ok=True)
  traditional=name.translate(TRANSLATE);deadline=time.monotonic()+30
  result={'form':name,'status':'not_found','queries':[],'sources':[],'errors':[],
          'timestamp':time.time(),'retrieved_at':datetime.now(timezone.utc).isoformat(),
          'scope':'实际资料检索结果，不代表全部谱式规则已经程序化或当前作品已合律'}
  candidates=[]
  # Known catalog entry is a lookup seed, not an assumed verified profile.
  if name=='天净沙':candidates.append(('ccddb.net','欽定曲譜/卷四/北越調/天淨沙'))
  for host,query in [('ccddb.net',traditional+' 曲譜'),('zh.wikisource.org',traditional+' 詞譜')]:
   if time.monotonic()>=deadline:break
   result['queries'].append({'site':host,'query':query})
   endpoint='/w/api.php' if host=='zh.wikisource.org' else '/api.php'
   try:
    data=fetch('https://'+host+endpoint+'?'+urlencode({'action':'query','list':'search','srsearch':query,'srlimit':3,'format':'json','utf8':1}),timeout=min(7,max(1,deadline-time.monotonic())))
    for r in data.get('query',{}).get('search',[]):
     title=r.get('title','')
     if isinstance(title,str) and any(x in title for x in ('譜','谱','韻','韵')):candidates.append((host,title))
   except Exception as e:result['errors'].append({'site':host,'error':type(e).__name__,'reason':str(getattr(e,'reason',e))[:240]})
  seen=set()
  for host,title in candidates:
   if (host,title) in seen or time.monotonic()>=deadline or len(result['sources'])>=2:continue
   seen.add((host,title));endpoint='/w/api.php' if host=='zh.wikisource.org' else '/api.php'
   try:
    data=fetch('https://'+host+endpoint+'?'+urlencode({'action':'parse','page':title,'prop':'text|revid','format':'json','utf8':1}),timeout=min(7,max(1,deadline-time.monotonic())))
    page=data.get('parse',{});markup=page.get('text',{}).get('*','')
    if not markup:continue
    parser=Text();parser.feed(markup);plain=parser.value()
    positions=[i for token in (name,traditional) for i in [plain.find(token)] if i>=0]
    if not positions:continue
    start=max(0,min(positions)-150);excerpt=plain[start:start+6500]
    if not any(x in excerpt for x in ('平','仄','上','去','韻','韵','○','●')):continue
    digest=hashlib.sha256(markup.encode()).hexdigest();snap=cache/(digest+'.html');snap.write_text(markup,encoding='utf-8')
    url='https://'+host+('/wiki/' if host=='zh.wikisource.org' else '/')+quote(title,safe='/')
    if page.get('revid'):url='https://'+host+('/w/index.php' if host=='zh.wikisource.org' else '/index.php')+'?'+urlencode({'title':title,'oldid':page['revid']})
    result['sources'].append({'title':title,'url':url,'revision':page.get('revid'),'sha256':digest,'text':excerpt,'snapshot':str(snap.relative_to(ROOT)) if snap.is_relative_to(ROOT) else str(snap)})
   except Exception as e:result['errors'].append({'site':host,'page':title,'error':type(e).__name__,'reason':str(getattr(e,'reason',e))[:240]})
  if result['sources']:result['status']='sources_found'
  elif result['errors']:result['status']='lookup_failed'
  manifest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  return result
