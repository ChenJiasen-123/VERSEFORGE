"""Pre-registered Gen 7 core-clause ablation with shared scene and human ballot."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from html import escape
import json, random, sys
from pathlib import Path
from gen8_scene_screen import FrozenScene, MODE, prepare, digest, m, expand_topic_scene, generate_poem, load_vfse_v2_expansion_prompt
from experiments.vfse_v2_ga.validation import validate_prompt

OUT=m.BASE/"runs"/"g08-expression-screen-20261203"
REVIEW=Path.home()/"Documents"/"VerseForge Expression Blind 2026-12-03.html"
BALLOT="verseforge-expression-ballot.json"
TOPICS={"E1":"闭馆前最后一次擦展柜","E2":"空出来的那一格","E3":"离岸以后"}

def setup():
    from g08_tension_pilot import setup as pilot_setup, OUT as pilot_out
    cfg, old_prompts, _ = pilot_setup()
    base=(pilot_out/"core.txt").read_text(encoding="utf-8").rstrip("\n")
    cand=(pilot_out/"g08_expression_candidate.txt").read_text(encoding="utf-8").rstrip("\n")
    assert base==old_prompts["core"]
    a,b=base.splitlines(),cand.splitlines()
    assert len(a)==len(b)
    i,=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
    assert a[i].startswith("3. ") and b[i].startswith(a[i])
    sel=m.load_selection(cfg,m.ROOT)
    result=validate_prompt(cand,rules=cfg["prompt_rules"],references=sel["references"],target_name=cfg["corpus"]["target_name"],target_aliases=cfg["corpus"].get("target_aliases"),min_chars=cfg["population"]["min_prompt_chars"],max_chars=cfg["population"]["max_prompt_chars"])
    assert result["ok"],result["errors"]
    old=set()
    for run in ("gen8-human-gated-20261203","gen8-scene-blind-20261203","gen8-ending-ablation-20261203","gen8-core-ablation-20261203","g08-semantic-tension-pilot-20261203"):
        folder=m.BASE/"runs"/run
        f=folder/"preregistration.json"
        if not f.exists(): f=folder/"manifest.json"
        old.update(m.read(f)["topics"].values())
    assert not (old & set(TOPICS.values()))
    cfg["budget"].update(max_api_calls=9,max_total_tokens=65000,max_parse_retries=0,request_timeout=55)
    return cfg,{"parent":base,"core":cand},"g08-semantic-tension"


def count(key, ballot):
    assign=key["assignments"]
    if ballot.get("review_id")!=key["review_id"] or set(ballot.get("ballots",{}))!=set(assign) or not assign:
        raise ValueError("Wrong or incomplete review")
    retained=Counter(); wins=Counter(); ends=Counter(); draws=Counter()
    for tid,aa in assign.items():
        d=ballot["ballots"][tid]; v,k,e=d["vote"],d["keep"],d.get("core","skip")
        if not isinstance(k,list) or any(x not in ("A","B") for x in k) or len(k)!=len(set(k)):
            raise ValueError("Invalid retention choices")
        retained.update(aa[x] for x in k)
        if v in aa and v in k: wins[aa[v]]+=1
        elif (v=="tie" and len(k)==2) or (v=="neither" and not k): draws[v]+=1
        else: raise ValueError("Inconsistent vote")
        if e in aa: ends[aa[e]]+=1
        elif e not in ("tie","skip"): raise ValueError("Invalid core preference")
    n=len(assign)
    status=("incomplete" if n!=len(TOPICS) else
        "promising_needs_holdout" if wins["core"]>=2 and ends["core"]>ends["parent"] and retained["core"]>=retained["parent"] else
        "not_supported" if wins["parent"]>=2 or retained["core"]<retained["parent"] else "inconclusive")
    return {"pairs":n,"retained":dict(retained),"preference":dict(wins),"expression_preference":dict(ends),
            "draws":dict(draws),"screen":status,"promotion":False}

def review_page(key,drafts):
    parts=[]
    for tid,aa in key["assignments"].items():
        cards=[]
        for label,arm in aa.items():
            d=drafts[f"{tid}:{arm}"]
            cards.append(f'<article><b>{label}</b><h3>{escape(d["title"])}</h3>'
                         f'<p class="poem">{escape(d["text"])}</p>'
                         f'<label><input type="checkbox" name="{tid}-keep" value="{label}"> 值得留</label></article>')
        def radios(suffix,labels):
            return " ".join(f'<label><input type="radio" name="{tid}-{suffix}" value="{a}">{b}</label>' for a,b in labels)
        parts.append(f'<section data-id="{tid}"><h2>{escape(TOPICS[tid])}</h2><div class="cards">{"".join(cards)}</div>'
          '<fieldset><legend>哪一首整体更好？</legend>'+radios("vote",[("A","A"),("B","B"),("tie","都值得留，难分高下"),("neither","都不留")])+
          '</fieldset><details><summary>选完再看：哪首有更值得留的句子？（可跳过）</summary>'+
          radios("core",[("A","A 更读得出来"),("B","B 更读得出来"),("tie","差不多")])+'</details><label>\u53ef\u9009\u6279\u8bed\uff1a\u7559\u54ea\u53e5\uff1f\u54ea\u9996\u7684\u5185\u6838\u53d8\u5f31\u4e86\uff1f<br><textarea rows="2" maxlength="800"></textarea></label></section>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VerseForge · 表达盲评</title><style>
body{background:#f2f2e9;color:#142b23;max-width:900px;margin:40px auto;padding:0 16px;font:16px/1.6 system-ui}
h1{font-size:clamp(2.5rem,7vw,4.8rem);line-height:1.1}section{background:#fffef9;padding:20px;border-radius:15px;margin:20px 0}
.cards{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}article{padding:12px;border:1px solid #c7cfc4;border-radius:10px}
.poem{white-space:pre-wrap;font:1.08rem/1.9 "Microsoft YaHei",sans-serif}label{cursor:pointer;margin-right:9px}
button{background:#163c2b;color:white;border:0;padding:12px;border-radius:8px;font:inherit;cursor:pointer}fieldset{border-color:#c7cfc4;margin:15px 0}
@media(max-width:600px){.cards{grid-template-columns:1fr}}</style><body><h1>双稿盲评</h1>
<p>先独立勾选每首是否「值得留」，再选整体更好的一首。两个都好可以判平，两个都不好可以全弃。</p>'''
    page+="".join(parts)
    page+='''<button onclick="save()">下载盲评票</button><script>
function save(){const ballots={};for(const s of document.querySelectorAll('section')){const k=s.dataset.id;
const v=s.querySelector('[name="'+k+'-vote"]:checked');if(!v){alert('请先为每组选一个结果');return;}
const keep=[...s.querySelectorAll('input[type=checkbox]:checked')].map(x=>x.value);
if((v.value==='neither'&&keep.length)||(v.value==='tie'&&keep.length!==2)||('AB'.includes(v.value)&&!keep.includes(v.value))){
alert('请核对「值得留」与最终选择');return;}
ballots[k]={vote:v.value,keep,core:s.querySelector('[name="'+k+'-core"]:checked')?.value||'skip',note:s.querySelector('textarea').value.trim()};}
const url=URL.createObjectURL(new Blob([JSON.stringify({review_id:BLIND_ID,ballots},null,2)],{type:'application/json'}));
const a=document.createElement('a');a.href=url;a.download='BALLOT_NAME';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
</script></body></html>'''.replace("BLIND_ID",json.dumps(key["review_id"])).replace("BALLOT_NAME",BALLOT)
    if not parts or any(x in page for x in ("g08-","Gen 7","Gen 8","parent")):
        raise ValueError("Invalid public review")
    return page

def main():
    cfg,prompts,parent=setup()
    if "--tally" in sys.argv:
        key=m.read(OUT/"review_key.json")
        report=count(key,m.read(Path(sys.argv[sys.argv.index("--tally")+1])))
        if "--save" in sys.argv:
            with (OUT/"human_selection.json").open("x",encoding="utf-8") as f:
                json.dump(report,f,ensure_ascii=False,indent=2)
        print(json.dumps(report,ensure_ascii=False,indent=2)); return
    if "--live" not in sys.argv:
        aa={tid:{"A":"parent","B":"core"} for tid in TOPICS}
        k={"review_id":"test","assignments":aa}
        fake={f"{tid}:{arm}":{"title":"测试","text":"第一行\n第二行"} for tid in aa for arm in prompts}
        assert review_page(k,fake).count("<article>")==6
        res=count(k,{"review_id":"test","ballots":{tid:{"vote":"B","keep":["B"],"core":"B"} for tid in aa}})
        assert res["screen"]=="promising_needs_holdout" and not res["promotion"]
        print("Offline checks passed; exactly one prompt clause changed.",flush=True);return
    OUT.mkdir(parents=True,exist_ok=False)
    hashes={a:digest(p) for a,p in prompts.items()}
    m.write(OUT/"preregistration.json",{"parent_id":parent,"prompt_hashes":hashes,"topics":TOPICS,
        "endpoint":"3 fresh matched pairs. Candidate needs >=2 overall wins, more expression wins than control, no fewer retentions, and no repeated loss of the core idea in comments; qualifying only for confirmation against frozen G07 on disjoint new topics, never automatic promotion.",
        "scene_prompt_sha256":digest(load_vfse_v2_expansion_prompt()),"policy":"blind, no automatic judge, no promotion"})
    for a,p in prompts.items(): (OUT/f"{a}.txt").write_text(p+"\n",encoding="utf-8")
    writer,_,_=m.make_live_llms(cfg,OUT/"live",project_root=m.ROOT)
    if writer.client.model!="deepseek-flash": raise SystemExit("Unexpected writer")
    def task(tid): return {"id":tid,"topic":TOPICS[tid],"genre":"modern","max_lines":12}
    anchors={}; drafts={}; fail={}
    print("Starting capped live run: 3 shared scenes, 6 poems.",flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(expand_topic_scene,writer,cfg,task(t),cache_variant=f"expression-screen:{t}"):t for t in TOPICS}
        for f in as_completed(jobs):
            t=jobs[f]
            try:
                a=f.result()
                if a is None: fail[t]="invalid scene"
                else: anchors[t]={k:a[k] for k in ("anchor","formatted")}
            except Exception as e: fail[t]=type(e).__name__
            print("Scene",t,t in anchors,flush=True)
    m.write(OUT/"anchors.json",anchors)
    def one(t,arm):
        a=anchors[t]
        d=generate_poem(FrozenScene(writer,TOPICS[t],a),cfg,prompts[arm],task(t),cache_variant=f"expression-screen:{t}:{hashes[arm]}")
        if d.get("ok") and d.get("expansion_anchor")!=a["anchor"]: raise ValueError("Scene drift")
        return {k:d.get(k) for k in ("title","text","ok","form_ok","form_issues")}
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(one,t,a):(t,a) for t in sorted(anchors) for a in prompts}
        for f in as_completed(jobs):
            t,a=jobs[f]
            try: drafts[f"{t}:{a}"]=f.result()
            except Exception as e: fail[f"{t}:{a}"]=type(e).__name__
            print("Draft",t,a,bool(drafts.get(f"{t}:{a}",{}).get("form_ok")),flush=True)
            m.write(OUT/"drafts.json",drafts)
    from experiments.vfse_v2_ga.generator import requirement_issues
    display={k:dict(v) for k,v in drafts.items()}
    normalization=[]
    for k,row in display.items():
        if row.get("form_ok") or row.get("form_issues")!=["正文4节，要求1—3节"]: continue
        raw=row["text"].splitlines()
        for i,x in enumerate(raw):
            revised=raw[:i]+raw[i+1:]
            if not x.strip() and not requirement_issues(revised,task(k.split(":")[0]),cfg):
                row.update(text="\n".join(revised),form_ok=True)
                normalization.append(k);break
    m.write(OUT/"drafts_display.json",display)
    order=["parent","core"];random.SystemRandom().shuffle(order)
    aa={}
    for i,t in enumerate(TOPICS):
        if all(display.get(f"{t}:{a}",{}).get("ok") and display[f"{t}:{a}"].get("form_ok") for a in prompts):
            aa[t]=dict(zip("AB",order[i%2:]+order[:i%2]))
    key={"review_id":"vf-expression-"+digest(json.dumps(display,sort_keys=True))[:12],"assignments":aa}
    m.write(OUT/"summary.json",{"pairs":len(aa),"valid_display_drafts":sum(bool(x.get("form_ok")) for x in display.values()),
            "failure_types":fail,"normalized_blank_line_only":normalization,"usage":writer.budget.summary()})
    m.write(OUT/"review_key.json",key)
    if aa:
        page=review_page(key,display)
        if normalization: page=page.replace("两个都不好可以全弃。","两个都不好可以全弃。超分节的稿件只合并空行，正文未改。")
        with REVIEW.open("x",encoding="utf-8") as f: f.write(page)
    print("Completed blind pairs:",len(aa),flush=True)
if __name__=="__main__": main()

