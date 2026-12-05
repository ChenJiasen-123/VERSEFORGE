from pathlib import Path
import json,re,hashlib,sys,urllib.parse
ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
OUT=ROOT/'docs/poetry-selection'
sys.path.insert(0,str(ROOT/'var/poetry-document-deps'))
from opencc import OpenCC
cc=OpenCC('t2s')
REV='b8594f81a89752241442f2ce267d6f66f96704ee'
def norm(s):return re.sub(r'[^\u3400-\u9fffA-Za-z0-9]','',cc.convert(s)).replace('牀','床').replace('猨','猿').replace('疎','疏').replace('荅','答').replace('椀','碗')
def load():return json.loads((HERE/'records.json').read_text('utf-8')) if (HERE/'records.json').exists() else []
def old():return json.loads((ROOT/'research/poetry-selection-20261202/classical-records.json').read_text('utf-8'))
def save(rows):
 (HERE/'records.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),'utf-8')
 corpus=[{'title':r['title'],'text':'\n'.join(r['lines'])} for r in rows]
 (OUT/'新增古典诗词曲500首.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in corpus),'utf-8')
 parts=['# 新增古典诗词曲选集\n']
 notes=['# 高阶手法学习笔记\n','正文另存；此处为编者的手法识别，待审稿，不作为诗歌原文。\n']
 for i,r in enumerate(rows,1):
  parts.extend([f'## {i:03d}　{r["title"]}\n','\n'.join(r['lines'])+'\n'])
  notes.extend([f'## {i:03d}　{r["title"]}\n',r.get('technique_note','待补')+'\n'])
 (OUT/'新增古典诗词曲500首.md').write_text('\n'.join(parts),'utf-8')
 (HERE/'高阶手法学习笔记.md').write_text('\n'.join(notes),'utf-8')
 (HERE/'progress.json').write_text(json.dumps({'count':len(rows),'target':500,'status':'collecting' if len(rows)<500 else 'selection_complete_pending_user_review','training_started':False},ensure_ascii=False,indent=2),'utf-8')
def add(r):
 rows=load();key=norm(''.join(r['lines']))
 if any(norm(''.join(x['lines']))==key for x in rows+old()):raise ValueError('duplicate '+r['title'])
 r.setdefault('text_status','完整原文转录；未作逐字纸本校勘')
 rows.append(r);save(rows)
def source_row(x,f,i,genre,note,title=None):
 return {'title':title or cc.convert(x.get('title') or x.get('rhythmic')),'author':cc.convert(x['author']),'genre':genre,'lines':[cc.convert(v) for v in x['paragraphs']],'source_url':'https://github.com/chinese-poetry/chinese-poetry/blob/'+REV+'/'+urllib.parse.quote(f.name[len('classical-'):].replace('--','/')),'source_index':i,'technique_note':note}
