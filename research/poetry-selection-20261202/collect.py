from pathlib import Path
import json, re, hashlib, urllib.request, urllib.parse, concurrent.futures, time, sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/poetry-selection'
WORK = ROOT / 'research/poetry-selection-20261202'
RAW = ROOT / 'var/datasets/poetry-public-2000/sources'
CACHE = ROOT / 'var/datasets/poetry-public-2000/selected-modern'
CACHE.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
MREV = 'a40636aeb393cb1a34817a6f1b4855e29ef78504'
CREV = 'b8594f81a89752241442f2ce267d6f66f96704ee'
mapping = {}
for line in (ROOT/'third_party/opencc/STCharacters.txt').read_text(encoding='utf8').splitlines():
    if line.startswith('#') or '\t' not in line: continue
    k, vals = line.split('\t',1)
    for v in vals.split():
        if len(v)==1: mapping[v] = k
mapping.update({'髙':'高','爲':'为','牀':'床','淨':'净','羣':'群','峯':'峰','綫':'线','裏':'里','裡':'里','臺':'台','沈':'沈'})
def norm(s): return re.sub(r'[^\w\u3400-\u9fff]', '', ''.join(mapping.get(c,c) for c in s)).lower()
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,d): p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def render(kind, rows):
    name = '现代诗100首' if kind=='modern' else '古典诗词曲100首'
    title = '现代诗选读' if kind=='modern' else '古典诗词曲选读'
    chunks=['# '+title+'\n']
    for i,r in enumerate(rows,1):
        chunks += [f'## {i:03d}　{r["title"]}\n', '\n'.join(x+'  ' if x else '' for x in r['lines'])+'\n', '**选入理由：**'+r.get('reason','待完成逐首阅读后补入。')+'\n']
    (OUT/(name+'.md')).write_text('\n'.join(chunks),encoding='utf8')
    dump(WORK/(kind+'-records.json'),rows)
    dump(WORK/'progress.json', {'modern':len(read(WORK/'modern-records.json')) if (WORK/'modern-records.json').exists() else 0,'classical':len(read(WORK/'classical-records.json')) if (WORK/'classical-records.json').exists() else 0,'updated_local':time.strftime('%Y-%m-%d %H:%M:%S'),'status':'collecting_and_reviewing','training_started':False})

def modern():
    plan=read(WORK/'modern-plan.json')
    authors=read(RAW/'modern-authors-tree.json')['tree']
    jobs=[]
    for author,titles in plan.items():
        tree=read(RAW/('modern-'+author+'.json'))['tree']
        folder=next(x['path'] for x in authors if x['path'].split('_')[0]==author)
        for title in titles:
            if title=='蝴蝶': title='笑'
            x=next((x for x in tree if x['path']==title+'.pt'),None)
            if x is None: raise ValueError((author,title,'missing'))
            jobs.append((author,title,folder,x))
    def fetch(job):
        author,title,folder,x=job
        path='data/'+folder+'/'+x['path']
        url='https://raw.githubusercontent.com/sheepzh/poetry/'+MREV+'/'+urllib.parse.quote(path)
        local=CACHE/(author+'--'+x['path'])
        for attempt in range(4):
            try:
                b=local.read_bytes() if local.exists() else urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'VERSEFORGE-reading-collection'}),timeout=40).read()
                blob=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
                assert blob==x['sha'],(path,blob,x['sha'])
                local.write_bytes(b)
                text=b.decode('utf-8-sig').replace('\r\n','\n')
                lines=text.splitlines()
                while lines and (not lines[0].strip() or re.match(r'^(title|date|author|source):',lines[0])): lines.pop(0)
                while lines and not lines[-1].strip():lines.pop()
                assert lines
                return {'title':title,'author':author,'lines':lines,'source_url':url,'revision':MREV,'source_blob_sha1':x['sha'],'body_sha256':hashlib.sha256('\n'.join(lines).encode()).hexdigest(),'source_status':'public_repository_transcription_not_print_collated','rights_status':'Chinese original by historical author; edition and applicable use require review; repository MIT does not license third-party poems','training_approved':False}
            except Exception:
                if attempt==3:raise
                time.sleep(attempt+1)
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for r in pool.map(fetch,jobs):
            rows.append(r)
            if len(rows)%5==0:render('modern',rows);print('MODERN_SAVED',len(rows),flush=True)
    render('modern',rows)

def classical():
    plan=read(WORK/'classical-plan.json')
    poems=[]
    for p in sorted(RAW.glob('classical-全唐诗--*.json')):
        for i,x in enumerate(read(p)):poems.append((p,i,x))
    ci=[(p,i,x) for p in [RAW/'classical-宋词--宋词三百首.json',*sorted(RAW.glob('classical-宋词--ci.song.*.json'))] for i,x in enumerate(read(p))]
    qu=[(RAW/'classical-元曲--yuanqu.json',i,x) for i,x in enumerate(read(RAW/'classical-元曲--yuanqu.json'))]
    rows=[]; missing=[]
    def add(found,genre,display=None):
        p,i,x=found;path=p.name[len('classical-'):].replace('--','/');lines=x['paragraphs']
        title=display or x.get('title') or x.get('rhythmic')
        rows.append({'title':title,'author':x['author'],'genre':genre,'lines':lines,'source_url':'https://github.com/chinese-poetry/chinese-poetry/blob/'+CREV+'/'+urllib.parse.quote(path),'source_json_index':i,'revision':CREV,'body_sha256':hashlib.sha256('\n'.join(lines).encode()).hexdigest(),'source_status':'repository_transcription_not_print_collated','rights_status':'Historical original text; repository MIT; modern annotations excluded','training_approved':False})
        if len(rows)%5==0:render('classical',rows);print('CLASSICAL_SAVED',len(rows),flush=True)
    for a,titles in plan['poetry'].items():
        for title in titles:
            found=[z for z in poems if norm(z[2]['author'])==norm(a) and norm(z[2].get('title',''))==norm(title)]
            if not found:
                found=[z for z in poems if norm(z[2]['author'])==norm(a) and norm(title) in norm(z[2].get('title',''))]
            if a=='李商隱' and title=='無題':found=[z for z in found if '相见时难' in norm(''.join(z[2]['paragraphs']))]
            if not found:missing.append([a,title]);continue
            add(found[0],'诗')
    for a,form,opening in plan['ci']:
        found=[z for z in ci if norm(z[2]['author'])==norm(a) and norm(form) in norm(z[2]['rhythmic']) and norm(opening) in norm(''.join(z[2]['paragraphs']))]
        if not found:missing.append([a,form,opening]);continue
        add(found[0],'词',form+'·'+opening)
    for a,form,opening in plan['qu']:
        found=[z for z in qu if norm(z[2]['author'])==norm(a) and norm(form) in norm(z[2]['title']) and norm(opening) in norm(''.join(z[2]['paragraphs']))]
        if not found:missing.append([a,form,opening]);continue
        add(found[0],'曲')
    render('classical',rows);dump(WORK/'classical-missing.json',missing);print('MISSING',json.dumps(missing,ensure_ascii=False))

if __name__=='__main__':
    if sys.argv[1]=='modern':modern()
    elif sys.argv[1]=='classical':classical()
