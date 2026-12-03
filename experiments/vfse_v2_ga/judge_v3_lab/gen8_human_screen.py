"""Budgeted Gen 8 offspring screening; manual selection, no paid judge."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import random
import re
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from experiments.vfse_v2_ga import judge_v3_calibration as m
from experiments.vfse_v2_ga.generator import generate_poem
from experiments.vfse_v2_ga.validation import validate_prompt

PARENT=m.BASE/"runs"/"vfse-v2-gen7-human-aligned"
OUT=m.BASE/"runs"/"gen8-human-gated-20261203"
REVIEW=Path.home()/"Documents"/"VerseForge Gen8 Review 2026-12-03.html"
TOPICS={"V1":"雨后公交站挡板上的一行盲文",
        "V2":"已经清空的冰箱还在响",
        "V3":"泳池闭馆后漂在水面上的一片车票"}
MUTATIONS={
 "g08-precision":{1:"1. 发现一处不能被别的物件替代的细节：从这件东西独有的材质、动作或使用痕迹入手，让同一个细节在诗里有第二种解释。第二种解释要能被前面的具体所见托住，不必上升到人生训诫。",
                  4:"4. 结句改变读法而不总结：让最后一个动作或细节回碰开头，使第一眼看到的事物忽然有了另一层含义。可以轻轻一转，不必写出一个宏大结论。"},
 "g08-relational":{2:"2. 借微小动作写出关系的变化：让一个人、别人或生活中的一件小事，在动作发生前后有不同分量。能由物象说明的，不用抽象情绪重说一遍。",
                   4:"4. 让第二段从第一段的动作长出来：不是另添奇景，而是露出同一动作意想不到的后果。结尾保留一句朴素而有余力的话，意外与自然缺一不可。"}
}

def prepare():
    base=(PARENT/"final_prompt.txt").read_text(encoding="utf-8").strip()
    meta=m.read(PARENT/"final_prompt.json")
    if meta.get("is_mock") is not False or meta["prompt"].strip()!=base:
        raise ValueError("Expected exact live Gen 7 checkpoint")
    prompts={"parent":base}
    for name,replacements in MUTATIONS.items():
        for i in replacements:
            if len(re.findall(rf"(?m)^{i}\. .+$",base))!=1:
                raise ValueError(f"Unexpected parent clause {i}")
        prompts[name]="\n".join(replacements.get(int(line[0]),line)
            if re.match(r"^[1-9]\. ",line) else line for line in base.splitlines())
    cfg=m.load_config(m.BASE/"config_gen7.yaml")
    selection=m.load_selection(cfg,m.ROOT)
    for name,prompt in prompts.items():
        if name=="parent": continue
        outcome=validate_prompt(prompt,rules=cfg["prompt_rules"],
            references=selection["references"],target_name=cfg["corpus"]["target_name"],
            target_aliases=cfg["corpus"].get("target_aliases"),
            min_chars=cfg["population"]["min_prompt_chars"],max_chars=cfg["population"]["max_prompt_chars"])
        if not outcome["ok"]: raise ValueError((name,outcome["errors"]))
    cfg["generation"].update(expansion_mode="none",max_form_repair_attempts=0)
    cfg["budget"].update(max_api_calls=len(prompts)*len(TOPICS),max_total_tokens=90000,
                          max_parse_retries=0,request_timeout=65)
    cfg["evaluation"]["judge_model"]=None
    return cfg,prompts,meta["candidate_id"]

def render(blind_id, assignments, results):
    sections=[]
    for tid,topic in TOPICS.items():
        if tid not in assignments: continue
        cards=[]
        for alias,arm in assignments[tid].items():
            draft=results[f"{tid}:{arm}"]
            cards.append(f'<article><b>{alias}</b><h3>{escape(draft["title"])}</h3>'
                         f'<p class="poem">{escape(draft["text"])}</p>'
                         f'<label><input type="checkbox" name="{tid}-keep" value="{alias}"> 值得留</label></article>')
        votes=" ".join(f'<label><input type="radio" name="{tid}-vote" value="{a}">{label}</label>'
                       for a,label in [("A","A"),("B","B"),("C","C"),("tie","难分高下"),("neither","都不推荐")])
        sections.append(f'<section data-id="{tid}"><h2>{escape(topic)}</h2><div class="cards">{"".join(cards)}</div>'
                        f'<fieldset><legend>最值得留下的是？</legend>{votes}</fieldset>'
                        '<label>哪一行让你留下或放弃它？ <input class="note"></label></section>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VerseForge · 短诗盲评</title><style>
body{background:#f2f2e9;color:#142b23;max-width:1080px;margin:40px auto;padding:0 16px;font:16px/1.6 system-ui}
h1{font-size:clamp(2.5rem,7vw,4.8rem);line-height:1.1}section{background:#fffef9;padding:20px;border-radius:15px;margin:20px 0}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}article{padding:12px;border:1px solid #c7cfc4;border-radius:10px}
.poem{white-space:pre-wrap;font:1.06rem/1.9 "Microsoft YaHei",sans-serif}input,label{cursor:pointer}button{background:#163c2b;color:white;border:0;padding:12px;border-radius:8px;font:inherit}
fieldset{border-color:#c7cfc4;margin:18px 0}label{margin-right:9px}
@media(max-width:700px){.cards{grid-template-columns:1fr}}</style><body><h1>三首短诗，匿名对照</h1>
<p>先在每首下面勾选「值得留」，再选最强的一首。如果都不满意，选「都不推荐」。勾选与最终选择分开记录。</p>'''
    js='''<button onclick="save()">下载盲评票</button><script>
function save(){const ballots={};for(const s of document.querySelectorAll('section')){const k=s.dataset.id;
const v=s.querySelector('input[type=radio]:checked');if(!v){alert('请先为每组选一个结果');return;}
const keep=[...s.querySelectorAll('input[type=checkbox]:checked')].map(x=>x.value);
if((v.value==='neither'&&keep.length)||(v.value==='tie'&&keep.length<2)||('ABC'.includes(v.value)&&!keep.includes(v.value))){
alert('请核对「值得留」与最终选择');return;}
ballots[k]={vote:v.value,keep,note:s.querySelector('.note').value};}
const url=URL.createObjectURL(new Blob([JSON.stringify({review_id:BLIND_ID,ballots},null,2)],{type:'application/json'}));
const a=document.createElement('a');a.href=url;a.download='verseforge-gen8-ballot.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
</script></body></html>'''
    page+= "".join(sections)+js.replace("BLIND_ID",json.dumps(blind_id))
    if any(x in page for x in MUTATIONS) or "parent" in page or not sections:
        raise ValueError("Nonblind or empty review")
    return page

def main():
    cfg,prompts,ancestor=prepare()
    if "--live" not in sys.argv:
        fake={f"V1:{a}":{"title":"测试","text":"测试诗句"} for a in prompts}
        assert "<article>" in render("test",{"V1":dict(zip("ABC",prompts))},fake)
        print("Offline check: 2 validated offspring, 1 frozen parent, 3 topics, blind review schema passed.")
        return
    if OUT.exists(): raise SystemExit("Existing run; refusing to rerun requests.")
    OUT.mkdir(parents=True)
    hashes={a:sha256(p.encode()).hexdigest() for a,p in prompts.items()}
    m.write(OUT/"manifest.json",{"parent_id":ancestor,"prompts":hashes,"topics":TOPICS,
            "api_limit":cfg["budget"]["max_api_calls"],"selection":"Human, pending",
            "generation":cfg["generation"],"prompt_mutations":MUTATIONS})
    for name,prompt in prompts.items():
        (OUT/f"{name}.txt").write_text(prompt+"\n",encoding="utf-8")
    writer,_,_=m.make_live_llms(cfg,OUT/"live",project_root=m.ROOT)
    model=writer.client.model
    if model not in ("deepseek-flash","deepseek-v4-flash"):
        raise SystemExit(f"Unexpected low-cost writer: {model}")
    # Keep one request for each planned draft; all share the same writer and settings.
    print("Running",model,"up to",cfg["budget"]["max_api_calls"],"writer calls",flush=True)
    results={}
    def one(tid,arm):
        topic={"id":tid,"topic":TOPICS[tid],"genre":"modern","max_lines":12}
        return generate_poem(writer,cfg,prompts[arm],topic,cache_variant=f"gen8-human:{tid}:{hashes[arm]}")
    with ThreadPoolExecutor(max_workers=3) as pool:
        for tid in TOPICS:
            jobs={pool.submit(one,tid,a):a for a in prompts}
            ok_count=0
            for job in as_completed(jobs):
                arm=jobs[job]
                try:
                    d=job.result()
                    results[f"{tid}:{arm}"]={k:d.get(k) for k in ("title","text","ok","form_ok","form_issues")}
                    ok_count+=bool(d.get("ok") and d.get("form_ok") and d.get("text"))
                    print("Saved",tid,arm,bool(d.get("ok") and d.get("form_ok")),flush=True)
                except Exception as e:
                    results[f"{tid}:{arm}"]={"error":type(e).__name__}
                m.write(OUT/"drafts.json",results)
            if ok_count==0: break
    assignments={}
    perm=list(prompts)
    random.SystemRandom().shuffle(perm)
    for i,tid in enumerate(TOPICS):
        if all(results.get(f"{tid}:{arm}",{}).get("ok") and results[f"{tid}:{arm}"].get("form_ok") for arm in prompts):
            assignments[tid]=dict(zip("ABC",perm[i:]+perm[:i]))
    run_id="vf-"+sha256(json.dumps(results,sort_keys=True).encode()).hexdigest()[:12]
    m.write(OUT/"review_key.json",{"review_id":run_id,"assignments":assignments,"hashes":hashes})
    m.write(OUT/"summary.json",{"model":model,"complete_topics":len(assignments),
        "valid_drafts":sum(bool(x.get("ok") and x.get("form_ok")) for x in results.values()),
        "usage":writer.budget.summary(),"no_paid_judge":True,"promotion":False})
    if assignments:
        with REVIEW.open("x",encoding="utf-8") as out:
            out.write(render(run_id,assignments,results))
    print("Complete comparison topics:",len(assignments),flush=True)

if __name__=="__main__":
    main()

