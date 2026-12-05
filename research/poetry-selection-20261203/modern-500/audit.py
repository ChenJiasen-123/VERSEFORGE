"""Second, blind-to-author editorial pass. Never invent or repair poem text."""
from pathlib import Path
import sys,json,hashlib,concurrent.futures
import build as b

SYSTEM='''你复核一批现代诗，作者和初筛分数已经隐去。只依正文判断，输出JSON。
用户标准：最重要是诗有具体表达对象，一种体验、情感或思考，意象描写共同服务于它；不能仅是漂亮画面，或编辑强行给它编出主旨。无需主题明说、无需末句点题，也不要求复杂尖锐。整体方向是现代、浪漫、自由、凝练、温暖、真实、新颖、深刻、生活化；不要求每篇集齐。语言要有文学质感，不推荐严重口语化、聊天分行；凝练不等于短。少选宏大颂扬、说教、鸡汤、陈套情话和强行升华。悲伤或晦涩不是自动淘汰理由，但苦闷的反复倾诉不能代替展开。高级手法不是门槛。
请特别检查初筛可能忽略的：内容是否主要是概念堆叠、同义情绪反复、口语流水账或纯风景；是否正文有明显残缺、乱码、抓取混入文章、疑似关键错字致语义不成立。不能因句式陌生就判错字，也不能猜改原文。
逐项返回 id, pass(bool), focus(用25-55字独立概述诗的具体体验/认识，不复述题目), support(用40-85字概述正文如何建立这种表达，不摘抄原句), issue(实质问题0-40字，没问题空串), integrity("ok"或"suspect")。主要风格或表达不符，pass=false。存在明确文本问题，integrity=suspect且pass=false。只返回{"items":[...]}，条数和id与输入一致。不要以名气、年代或政治态度决定去留，不引用原诗连续超过四字。'''

def run(limit=0):
    sys.path.insert(0,str(b.ROOT))
    from poetry_agent.client import DeepSeekClient,load_env
    load_env(b.ROOT.parent/'poetry-agent/.env');client=DeepSeekClient()
    src={x['id']:x for x in b.read(b.CACHE/'candidates.json')}
    reviews=b.reviewed();path=b.WORK/'second-review.json';done=b.read(path) if path.exists() else {}
    ranked=[]
    for ident,r in reviews.items():
        ds=[r.get(k,0) for k in ['expression','language','fit','necessity']]
        if r.get('eligible') and min(ds)>=4 and ident in src:
            ranked.append((3*ds[0]+2*ds[1]+2*ds[2]+2*ds[3],ident))
    ranked.sort(reverse=True)
    pending=[src[i] for _,i in ranked if i not in done]
    if limit:pending=pending[:limit]
    batches=[];cur=[];size=0
    for x in pending:
        if cur and (len(cur)>=10 or size+len(x['text'])>12000):batches.append(cur);cur=[];size=0
        cur.append(x);size+=len(x['text'])
    if cur:batches.append(cur)
    raw=b.WORK/'second-review-raw';raw.mkdir(exist_ok=True)
    def one(batch):
        key=hashlib.sha256(''.join(x['id'] for x in batch).encode()).hexdigest()[:16];file=raw/(key+'.json')
        result=b.read(file) if file.exists() else client.complete(SYSTEM,json.dumps({'poems':[{k:x[k] for k in ['id','title','text']} for x in batch]},ensure_ascii=False),timeout=90,max_tokens=6000,thinking='disabled',temperature=0.1)
        rows=json.loads(result['content'])['items']
        assert len(rows)==len(batch) and {x['id'] for x in rows}=={x['id'] for x in batch}
        for x in rows:
            assert isinstance(x['pass'],bool) and x['integrity'] in ['ok','suspect'] and x['focus'].strip() and x['support'].strip()
        if not file.exists():b.dump(file,result)
        return rows
    errors=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs={pool.submit(one,x):x for x in batches}
        for f in concurrent.futures.as_completed(jobs):
            try:
                for x in f.result():done[x['id']]=x
                b.dump(path,done)
                b.export()
                print('AUDIT',len(done),'PASS',sum(x['pass'] and x['integrity']=='ok' for x in done.values()),flush=True)
            except Exception as e:
                errors.append({'ids':[x['id'] for x in jobs[f]],'error':str(e)[:150]});print('AUDIT_ERROR',type(e).__name__,flush=True)
    b.dump(b.WORK/'second-review-errors.json',errors)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--limit',type=int,default=0);a=p.parse_args();run(a.limit)
