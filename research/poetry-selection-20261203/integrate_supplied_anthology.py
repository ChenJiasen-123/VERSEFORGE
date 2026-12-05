from pathlib import Path
import re,json,hashlib

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\poem-fetch\现代诗选读合集.md')
OUT=ROOT/'docs/poetry-selection'
WORK=Path(__file__).parent/'supplied-anthology'
WORK.mkdir(exist_ok=True)

def quote_lines(block):
    rows=[]
    for line in block.splitlines():
        if not line.startswith('>'):continue
        line=line[1:]
        if line.startswith(' '):line=line[1:]
        rows.append(line)
    while rows and not rows[0].strip():rows.pop(0)
    while rows and not rows[-1].strip():rows.pop()
    return rows

def body(block):return '\n'.join(quote_lines(block))
def title(header):return re.sub(r'^(?:附)?\d+\s+','',header).strip()
def norm(s):return re.sub(r'[^\w\u3400-\u9fff]','',s).lower()
def readlines(path):return [json.loads(x) for x in path.read_text('utf-8').splitlines() if x.strip()]
def write(name,rows):
    (OUT/(name+'.jsonl')).write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),'utf-8')
    chunks=['# '+name+'\n']
    for i,r in enumerate(rows,1):chunks += [f'## {i:03d}　{r["title"]}\n',r['text']+'\n']
    (OUT/(name+'.md')).write_text('\n'.join(chunks),'utf-8')
    assert len(readlines(OUT/(name+'.jsonl')))==len(rows)

s=SOURCE.read_text('utf-8-sig');original_hash=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
first,rest=s.split('## 第二部分',1)
second,appendix=rest.split('## 附录',1)
appendix=appendix.split('## 重合条目',1)[0]

new=[];meta=[]
for block in re.split(r'(?m)^### ',second)[1:]:
    h=block.splitlines()[0];t=title(h);text=body(block)
    assert text.strip(),t
    assert not re.search(r'https?://|<meta|<html|localStorage',text),t
    au=re.search(r'(?m)^作者：(.+)$',block)
    assert au,t
    new.append({'title':t,'text':text})
    meta.append({'title':t,'author':au.group(1),'source':'user_supplied_anthology','body_sha256':hashlib.sha256(text.encode()).hexdigest()})
assert len(new)==500
expected=json.loads((ROOT/'research/poetry-selection-20261203/modern-500/selection.json').read_text('utf-8'))
assert {(x['title'],x['author']) for x in meta}=={(x['title'],x['author']) for x in expected}

prior=[];excluded=[];boundary_edits=[]
for block in re.split(r'(?m)^### ',first)[1:]:
    h=block.splitlines()[0]
    if not re.match(r'^\d{3}\s',h):continue
    number=int(h[:3]);t=title(h);lines=quote_lines(block)
    if number in [75,76,86]:
        excluded.append({'title':t,'reason':'原条目正文为网页代码或题文错配'});continue
    if not any(x.strip() for x in lines):
        excluded.append({'title':t,'reason':'没有正文'});continue
    stop={9:'作者 / 夏宇',12:'捡 拾',13:'阴暗爬行',19:'痊愈解药',20:'旧址迁出',21:'苦 衷'}.get(number)
    if stop and stop in lines:
        lines=lines[:lines.index(stop)]
        boundary_edits.append({'title':t,'action':'移除抓取时混入的文章或相邻作品'})
    while lines and not lines[-1].strip():lines.pop()
    prior.append({'title':t,'text':'\n'.join(lines)})

app=[]
for block in re.split(r'(?m)^#### 附\d+\s+',appendix)[1:]:
    t=block.splitlines()[0].strip();text=body(block)
    assert text.strip(),t
    app.append({'title':t,'text':text})
assert len(app)==36

# These works were supplied earlier as images and already transcribed locally.
old=readlines(OUT/'现代诗整合正文.jsonl')
zhu=json.loads((ROOT/'research/poetry-selection-20261202/user-supplied-modern.json').read_text('utf-8'))
extras=[{'title':x['title'],'text':'\n'.join(x['lines'])} for x in zhu]
chen={'九十九个宇宙同时坍塌','从前我喜欢夏天','遗忘回环','倒过来的海洋','留住春天'}
extras += [x for x in old if x['title'] in chen]
assert len(extras)==16
all_modern=[];seen=set();duplicates=[]
for x in prior+new+app+extras:
    k=(norm(x['title']),norm(x['text']))
    if k in seen:duplicates.append(x['title']);continue
    assert x['text'].strip()
    assert not re.search(r'https?://|<meta|localStorage',x['text']),x['title']
    seen.add(k);all_modern.append(x)

classical=readlines(OUT/'古典诗词曲正文.jsonl')
assert len(classical)==100
combined=classical+all_modern
write('新增现代诗500首原文',new)
write(f'现代诗原文整合{len(all_modern)}首',all_modern)
write(f'诗歌原文整合{len(combined)}首',combined)
assert original_hash==hashlib.sha256(SOURCE.read_bytes()).hexdigest()
for name in ['新增现代诗500首原文',f'现代诗原文整合{len(all_modern)}首',f'诗歌原文整合{len(combined)}首']:
    text=(OUT/(name+'.md')).read_text('utf-8')
    assert not re.search(r'https?://|\]\(|^作者：|^选入理由：|^表达对象：',text,re.M)

report={'source':str(SOURCE),'source_sha256':original_hash,'supplied_new_full_text_count':len(new),'previous_valid':len(prior),'appendix':len(app),'earlier_image_transcriptions':len(extras),'modern_total':len(all_modern),'classical_total':len(classical),'combined_total':len(combined),'excluded':excluded,'boundary_edits':boundary_edits,'duplicates':duplicates,'source_unchanged':True,'poem_wording_rewritten':False,'notes':['《乘喷射机离去》按本次提供的完整长诗保留，不沿用此前错误的中途切断。','只移除明确的元数据、网页代码与相邻作品污染，不猜改疑似错字。','此前陈子伏《九十九个宇宙同时坍塌》来自可见截图，画面外完整性仍未另行确认。','全文来自用户本次文件或此前提供内容；未联网补写，未确认训练授权，未启动训练。']}
(WORK/'integration-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
(WORK/'source-metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps({k:report[k] for k in ['supplied_new_full_text_count','previous_valid','appendix','earlier_image_transcriptions','modern_total','classical_total','combined_total','duplicates','source_unchanged']},ensure_ascii=False,indent=2))
