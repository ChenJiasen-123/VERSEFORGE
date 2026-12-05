from pathlib import Path
import sys, json, re, hashlib, urllib.request, urllib.parse, concurrent.futures, time, argparse

ROOT=Path(__file__).resolve().parents[3]
WORK=Path(__file__).parent
RAW=ROOT/'var/datasets/poetry-public-2000/sources'
CACHE=ROOT/'var/modern-500-reading-cache'
OUT=ROOT/'docs/poetry-selection/新增现代诗500首选读.md'
REV='a40636aeb393cb1a34817a6f1b4855e29ef78504'
AUTHORS='夏宇 余幼幼 王小妮 翟永明 陈东东 多多 杨唤 何其芳 余光中 余秀华 冯至 北岛 卞之琳 周梦蝶 席慕蓉 废名 张枣 徐志摩 戴望舒 昌耀 朱湘 李金发 杨牧 林徽因 洛夫 海子 穆旦 舒婷 艾青 西川 郑愁予 郑敏 陈敬容 闻一多 臧棣 欧阳江河 徐玉诺 朱自清 康白情 汪静之 应修人 刘半农 刘大白 胡适 俞平伯 冯雪峰 鲁迅'.split()

def read(p):return json.loads(p.read_text('utf-8-sig'))
def dump(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf-8')
def norm(t):return re.sub(r'[^\w\u3400-\u9fff]','',t).lower()
def request(url):
    return urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'VERSEFORGE-reading-selection'}),timeout=35).read()

def fetch():
    CACHE.mkdir(parents=True,exist_ok=True)
    authors=read(RAW/'modern-authors-tree.json')['tree']
    jobs=[]
    for name in AUTHORS:
        folder=next((x for x in authors if x['path'].split('_')[0]==name),None)
        if not folder:continue
        cat=RAW/f'modern-{name}.json'
        if not cat.exists():cat.write_bytes(request('https://api.github.com/repos/sheepzh/poetry/git/trees/'+folder['sha']))
        files=[x for x in read(cat)['tree'] if x['path'].endswith('.pt')]
        # Retrieve the complete candidate collections; selection is based on text, not names.
        for x in files:jobs.append((name,folder['path'],x))
    old=[json.loads(x) for x in (ROOT/'docs/poetry-selection/现代诗整合正文.jsonl').read_text('utf-8').splitlines() if x.strip()]
    old_titles={norm(x['title']) for x in old}; old_bodies={norm(x['text']) for x in old}
    def one(job):
        name,folder,x=job
        local=CACHE/(x['sha']+'.pt')
        path='data/'+folder+'/'+x['path']
        url='https://raw.githubusercontent.com/sheepzh/poetry/'+REV+'/'+urllib.parse.quote(path)
        for attempt in range(3):
            try:
                b=local.read_bytes() if local.exists() else request(url)
                assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==x['sha']
                local.write_bytes(b)
                lines=b.decode('utf-8-sig').replace('\r\n','\n').splitlines()
                while lines and (not lines[0].strip() or re.match(r'^(title|author|date|source):',lines[0])):lines.pop(0)
                while lines and not lines[-1].strip():lines.pop()
                text='\n'.join(lines);title=x['path'][:-3]
                if not text or len(text)<6 or norm(title) in old_titles or norm(text) in old_bodies:return None
                if any(t in title for t in ['_节选','_选章','录一节','_断章']):return None
                if any(t in text for t in ['<html','<meta','localStorage','原文待核对']):return None
                return dict(id=x['sha'],title=title,author=name,text=text,source_url=url,revision=REV,source_sha1=x['sha'])
            except Exception as e:
                if attempt==2:return {'error':type(e).__name__,'author':name,'title':x['path']}
                time.sleep(attempt+1)
    rows=[];errors=[];seen=set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for i,r in enumerate(pool.map(one,jobs),1):
            if r and 'error' in r:errors.append(r)
            elif r and norm(r['text']) not in seen:
                rows.append(r);seen.add(norm(r['text']))
            if i%100==0:
                dump(CACHE/'candidates.json',rows);print('FETCH',i,'/',len(jobs),'usable',len(rows),flush=True)
    dump(CACHE/'candidates.json',rows);dump(WORK/'fetch-errors.json',errors)
    print('FETCH_DONE',len(rows),'errors',len(errors),flush=True)

SYSTEM='''你是中文现代诗选读的严格编辑。只分析给出的真实作品，禁止生成或补写诗。按以下已确认标准筛选，输出JSON。
首要：必须有具体的表达对象——一种体验、情感或思考，描写和意象共同为它服务。不能只有美丽画面、漂亮单句、情绪标签。无需末句点题、无需尖锐或复杂、无需人人能概括主题。
整体目标：现代、浪漫、自由、凝练、温暖、真实、新颖、深刻、生活化；不要求每首集齐。语言自然而有文学质感，不推荐严重口语化或聊天分行；生活化来自经验观察。凝练不等于短，长诗也可入选。情感有正文依据，减少宏大颂扬、说教、口号、强行升华、陈套情话。深刻不等于苦闷；新颖不等于名词拼贴。可以直接抒情但不能只宣告。高阶手法不是独立门槛。名家及风格稳定者优先，但不能以名气替代单篇阅读。不苛求所有作品温柔轻快。
逐首返回：id, expression(0-5表达是否具体成立), language(0-5自然凝练且不过度口语), fit(0-5目标诗风契合), necessity(0-5不可替代经验而非泛泛主题), eligible(bool), object(25-60字，具体说清体验、情感或认识), evidence(40-90字，概述正文中哪些动作关系或变化使表达成立，不要抄原句，不说空泛“意象优美”), caveat(0-35字，实质局限，没问题则空)。疑似非诗、错配、缺文、严重病句、主要是口号或说教，eligible=false。普通但有明显表达的可eligible=true，不必虚抬分。只返回{"items":[...]}，顺序、id、条数与输入完全一致。不得引用超过原诗四个连续字。'''

def reviewed():
    return read(WORK/'reviews.json') if (WORK/'reviews.json').exists() else {}

def export(final=False):
    reviews=reviewed(); src=read(CACHE/'candidates.json'); lookup={x['id']:x for x in src}
    eligible=[]
    audits=read(WORK/'second-review.json') if (WORK/'second-review.json').exists() else {}
    exclusions=read(WORK/'editorial-exclusions.json') if (WORK/'editorial-exclusions.json').exists() else {}
    for ident,r in reviews.items():
        if not r.get('eligible') or ident not in lookup:continue
        if ident in exclusions:continue
        dims=[r.get(k,0) for k in ['expression','language','fit','necessity']]
        if min(dims)<4:continue
        audit=audits.get(ident,{})
        if not audit.get('pass') or audit.get('integrity')!='ok':continue
        score=3*dims[0]+2*dims[1]+2*dims[2]+2*dims[3]
        eligible.append((score,ident,r))
    eligible.sort(key=lambda x:(-x[0],lookup[x[1]]['author'],lookup[x[1]]['title']))
    chosen=eligible[:500]
    # No poem full texts or quotations from copyright collections are exported.
    head=['# 新增现代诗500首选读\n',f'已写入{len(chosen)}首。本文为选读分析稿：保留诗题、表达对象与选入理由，不批量收录受版权保护的原诗全文。采用正文初筛和隐藏作者、初筛分数的复核，均由项目审稿模型辅助；作者与来源另存后台。\n']
    entries=[]
    for i,(score,ident,r) in enumerate(chosen,1):
        x=lookup[ident]
        a=audits[ident]
        head += [f'## {i:03d}　{x["title"]}\n','表达对象：'+a['focus']+'\n','选入理由：'+a['support']+'\n']
        caveat=a.get('issue','').strip()
        if caveat and caveat not in ['无','无。','无明显问题','无明显问题。']:head+=['阅读边界：'+caveat+'\n']
        entries.append({k:x[k] for k in ['id','title','author','source_url','revision','source_sha1']} | {'review':r,'second_review':a,'weighted_score':score,'editorial_review':'two_pass_model_assisted_selection','full_text_included':False,'training_approved':False})
    OUT.write_text('\n'.join(head),'utf-8');dump(WORK/'selection.json',entries)
    status=dict(candidate_count=len(src),reviewed_count=len(reviews),second_reviewed_count=len(audits),eligible_count=len(eligible),written_count=len(chosen),target=500,status='two_pass_selection_ready_for_editorial_checks' if len(chosen)==500 else 'collecting',training_started=False)
    dump(WORK/'progress.json',status)
    return status

def review(limit=0):
    sys.path.insert(0,str(ROOT))
    from poetry_agent.client import DeepSeekClient,load_env
    load_env(ROOT.parent/'poetry-agent/.env');client=DeepSeekClient()
    src=read(CACHE/'candidates.json'); done=reviewed()
    # Round-robin candidate order ensures batches do not concentrate solely on one poet.
    from collections import defaultdict
    groups=defaultdict(list)
    for x in src:
        if x['id'] not in done:groups[x['author']].append(x)
    pending=[]
    while any(groups.values()):
        for author in sorted(groups):
            if groups[author]:pending.append(groups[author].pop(0))
    if limit:pending=pending[:limit]
    batches=[];current=[];length=0
    for x in pending:
        if current and (len(current)>=12 or length+len(x['text'])>12500):batches.append(current);current=[];length=0
        current.append(x);length+=len(x['text'])
    if current:batches.append(current)
    raw=WORK/'model-reviews';raw.mkdir(exist_ok=True)
    def one(batch):
        ident=hashlib.sha256(''.join(x['id'] for x in batch).encode()).hexdigest()[:16]
        file=raw/(ident+'.json')
        result=read(file) if file.exists() else client.complete(SYSTEM,json.dumps({'poems':[{k:x[k] for k in ['id','author','title','text']} for x in batch]},ensure_ascii=False),timeout=90,max_tokens=7000,thinking='disabled',temperature=0.2)
        data=json.loads(result['content'])['items']
        assert len(data)==len(batch) and {x['id'] for x in data}=={x['id'] for x in batch}
        for x in data:
            for k in ['expression','language','fit','necessity']:assert isinstance(x[k],(int,float)) and 0<=x[k]<=5
            assert isinstance(x['eligible'],bool) and x['object'].strip() and x['evidence'].strip()
        if not file.exists():dump(file,result)
        return data
    failures=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs={pool.submit(one,b):b for b in batches}
        for f in concurrent.futures.as_completed(jobs):
            try:
                for r in f.result():done[r['id']]=r
                dump(WORK/'reviews.json',done)
                status=export();print('REVIEW',len(done),'WRITTEN',status['written_count'],'ELIGIBLE',status['eligible_count'],flush=True)
            except Exception as e:
                failures.append({'ids':[x['id'] for x in jobs[f]],'error':str(e)[:200]});print('REVIEW_ERROR',type(e).__name__,str(e)[:120],flush=True)
    dump(WORK/'review-errors.json',failures)
    print('REVIEW_DONE',json.dumps(export(),ensure_ascii=False),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['fetch','review','export']);ap.add_argument('--limit',type=int,default=0);a=ap.parse_args()
    if a.mode=='fetch':fetch()
    elif a.mode=='review':review(a.limit)
    else:print(export())
