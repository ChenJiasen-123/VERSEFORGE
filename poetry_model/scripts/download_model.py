from pathlib import Path
import json, hashlib, urllib.request, urllib.parse, time, concurrent.futures
ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'models'/'Qwen3.5-9B';DEST.mkdir(parents=True,exist_ok=True)
lock=ROOT/'configs/model.lock.json'
if lock.exists():
 files=json.loads(lock.read_text())['files']
else:
 metadata=json.loads(urllib.request.urlopen('https://modelscope.cn/api/v1/models/Qwen/Qwen3.5-9B/repo/files?Revision=master&Recursive=true',timeout=30).read())
 files=[f for f in metadata['Data']['Files'] if f['Type']=='blob' and f['Path']!='.gitattributes']
(ROOT/'configs/model.lock.json').write_text(json.dumps({'model':'Qwen/Qwen3.5-9B','source':'https://modelscope.cn/models/Qwen/Qwen3.5-9B','files':files},indent=2))
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
 return h.hexdigest()
def fetch(f):
 p=DEST/f['Path'];p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists() and p.stat().st_size==f['Size'] and sha(p)==f['Sha256']:return p.name
 u='https://modelscope.cn/api/v1/models/Qwen/Qwen3.5-9B/repo?'+urllib.parse.urlencode({'Revision':f['Revision'],'FilePath':f['Path']})
 temp=p.with_name(p.name+'.partial')
 for attempt in range(5):
  try:
   print('FETCH',p.name,'bytes',f['Size'],flush=True)
   with urllib.request.urlopen(u,timeout=90) as r,temp.open('wb') as out:
    while b:=r.read(4*1024*1024):out.write(b)
   assert temp.stat().st_size==f['Size'],p.name+' size'
   assert sha(temp)==f['Sha256'],p.name+' sha256'
   temp.replace(p);print('VERIFIED',p.name,flush=True);return p.name
  except Exception as e:
   print('RETRY',p.name,type(e).__name__,str(e)[:150],flush=True);time.sleep(2*(attempt+1))
 raise RuntimeError('Download failed: '+p.name)
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:list(ex.map(fetch,files))
(ROOT/'work/download-verified.json').write_text(json.dumps({'verified_files':len(files),'bytes':sum(f['Size'] for f in files),'model':'Qwen/Qwen3.5-9B'},indent=2))
print('ALL_VERIFIED',len(files),flush=True)
