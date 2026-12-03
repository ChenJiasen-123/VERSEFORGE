"""Rebuild the provenance-gated API poem corpus from saved local run artifacts."""
from __future__ import annotations
from bisect import bisect_right
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RUNS = BASE / "runs"
WRITER = "rpe_generate_poem"
PHASE_RUNS = {
    "vfse-v2-gen1-01": 1,
    "vfse-v2-reasoning-3gen": None,
    "vfse-v2-gen4-mutated": 4,
    "vfse-v2-gen4-wit": 4,
    "vfse-v2-gen5-progression-expand": 5,
    "vfse-v2-gen6-dual-expand": 6,
    "vfse-v2-gen7-human-aligned": 7,
    "_gen8_luminous_preview": 8,
    "_gen8_zoom_preview": 8,
    "g08-confirmation-20261203": 8,
    "g08-expression-screen-20261203": 8,
    "g08-semantic-tension-pilot-20261203": 8,
    "gen8-core-ablation-20261203": 8,
    "gen8-ending-ablation-20261203": 8,
    "gen8-human-gated-20261203": 8,
    "gen8-scene-blind-20261203": 8,
}
NO_WRITER_RUNS = {
    "g08-confirmation-plan-20261203": "planning only",
    "g08-topic-progression-plan-20261203": "planning only",
    "g08-line-feedback-20261203": "feedback and analysis only; inherited poem copies are not new API calls",
}
STAGE = {
    "vfse-v2-gen4-mutated":"incomplete_optimization",
    "_gen8_luminous_preview":"preview",
    "_gen8_zoom_preview":"preview",
    "g08-confirmation-20261203":"confirmation",
    "g08-expression-screen-20261203":"expression_screen",
    "g08-semantic-tension-pilot-20261203":"semantic_tension_pilot",
    "gen8-core-ablation-20261203":"core_ablation",
    "gen8-ending-ablation-20261203":"ending_ablation",
    "gen8-human-gated-20261203":"human_gated_writer_trial",
    "gen8-scene-blind-20261203":"scene_blind_trial",
}
read = lambda p: json.loads(p.read_text(encoding="utf-8-sig"))
iso = datetime.fromisoformat
SUPPORT = "supplemental-gen6-gen7-competition"
def rel(p):
    if p.is_relative_to(BASE): return p.relative_to(BASE).as_posix()
    return f"supplemental/gen6-gen7-competition/{p.name}"
compact = lambda s: re.sub(r"[^\w\u3400-\u9fff]", "", s)
def rawlines(poem):
    a=poem.get("raw_lines") or poem.get("lines")
    if isinstance(poem.get("text"),str):
        a=poem["text"].split("\n")
    if not isinstance(a,list) or not all(isinstance(x,str) for x in a): return None
    return a
def body(lines):
    # Whitespace-only changes are duplicate copies, but stanza breaks are preserved.
    return "\n".join(x.strip() for x in lines).strip("\n")
def identity(lines):
    # Also collapse presentation-only loss/addition of stanza breaks.
    return "\n".join(x.strip() for x in lines if x.strip())
def rows(p):
    with p.open(encoding="utf-8-sig") as h:
        for n,line in enumerate(h,1):
            if line.strip(): yield n,json.loads(line)
def exact(poem):
    ls=rawlines(poem)
    if ls is None: return None
    return (str(poem.get("title","")).strip(),identity(ls))
def link_index(doc, source, output):
    # Scan only evaluation and saved draft structures, never judge or reference fields.
    def add(poem, location, **meta):
        if isinstance(poem,dict) and not (poem.get("mock") is True or poem.get("is_mock") is True):
            k=exact(poem)
            if k and k[0] and k[1]:
                output[k].append({"path":rel(source),"record":location,**{k:v for k,v in meta.items() if v is not None}})
    def evaluations(entries,prefix,candidate=None,group=None):
        if isinstance(entries,dict): entries=list(entries.values())
        if not isinstance(entries,list): return
        for idx,v in enumerate(entries):
            if not isinstance(v,dict) or v.get("mock") is True: continue
            p=v.get("generation")
            add(p,f"{prefix}[{idx}]",candidate_id=candidate, benchmark_group=group, topic_id=v.get("topic_id"),
                repetition=v.get("repetition"),form_ok=p.get("form_ok") if isinstance(p,dict) else None)
    if not isinstance(doc,dict) or doc.get("is_mock") is True: return
    if "groups" in doc and isinstance(doc["groups"],dict):
        for key,g in doc["groups"].items():
            if isinstance(g,dict): evaluations(g.get("evaluations"),f"groups.{key}.evaluations",group=key)
    if "evaluations" in doc:
        evaluations(doc["evaluations"],"evaluations",candidate=doc.get("candidate_id"))
    if source.name=="drafts.json":
        mapped=doc.get("drafts",doc)
        if isinstance(mapped,dict):
            for key,v in mapped.items():
                add(v,key,form_ok=v.get("form_ok") if isinstance(v,dict) else None)

def classify(run,created,links):
    name=run.name
    bench=next((e["benchmark_group"] for e in links if e.get("benchmark_group")),None)
    if bench: return PHASE_RUNS[name] or 3,"benchmark",bench
    if name=="vfse-v2-reasoning-3gen":
        boundary=[iso(read(run/f"checkpoints/gen_{i:03d}/snapshot.json")["created_at"]) for i in (1,2,3)]
        i=bisect_right(boundary,iso(created))+1
        return min(i,3),"optimization" if i<=3 else "post_checkpoint_writer",None
    return PHASE_RUNS[name],STAGE.get(name,"optimization"),None

def build(supplemental_writer_dir=None):
    refs={compact(p["text"]) for _,p in rows(BASE/"data/corpus.jsonl") if p.get("text")}
    records={}
    inventory=[]
    unexplained=sorted(d.name for d in RUNS.iterdir() if d.is_dir() and d.name not in PHASE_RUNS and d.name not in NO_WRITER_RUNS)
    run_paths={name:RUNS/name for name in PHASE_RUNS}
    if supplemental_writer_dir is not None:
        run_paths[SUPPORT]=Path(supplemental_writer_dir).resolve()
        if not all((run_paths[SUPPORT]/f).is_file() for f in ("cache.jsonl","ledger.jsonl")):
            raise FileNotFoundError("missing supplemental writer cache or ledger")
    frozen={(RUNS/slug/"final_prompt.txt").read_text(encoding="utf-8").strip():g for g,slug in
            ((6,"vfse-v2-gen6-dual-expand"),(7,"vfse-v2-gen7-human-aligned"))}
    for name,run in run_paths.items():
        lookup=defaultdict(list)
        docs=list((run/"evaluations").glob("g*.json"))+list(run.glob("benchmark/benchmark.json"))+list((run/"benchmark/evaluations").glob("*.json"))+list(run.glob("drafts.json"))
        if name=="_gen8_luminous_preview": docs.append(BASE/"panel_lab/gen8_luminous_preview.json")
        if name=="_gen8_zoom_preview": docs.append(BASE/"panel_lab/gen8_zoom_preview.json")
        if name==SUPPORT: docs.append(BASE/"human_tests/gen6-gen7-baseline-20261203/drafts.json")
        for p in docs:
            if p.is_file(): link_index(read(p),p,lookup)
        n=Counter()
        unmatched=set()
        seen_live=set()
        for cache in sorted(run.rglob("cache.jsonl")):
            ledger=cache.with_name("ledger.jsonl")
            live=defaultdict(list)
            for ln,r in rows(ledger):
                if r.get("purpose")==WRITER and r.get("mock") is False and r.get("cache_hit") is False:
                    live[(r["cache_key"],r.get("model"))].append(ln)
                elif r.get("purpose")==WRITER and r.get("cache_hit") is True:
                    n["cache_hit_not_new"]+=1
            seen=set()
            for ln,c in rows(cache):
                if c.get("purpose")!=WRITER: continue
                n["writer_cache_rows"]+=1
                ck=(c.get("key"),c.get("model"))
                if not live.get(ck):
                    n["no_local_live_ledger_match"]+=1
                    continue
                seen.add(ck);seen_live.add((rel(ledger),ck))
                try:
                    p=json.loads(c["content"])
                    u=json.loads(c["user"])
                except (TypeError,ValueError):
                    n["invalid_json"]+=1; continue
                if not isinstance(p,dict) or not isinstance(u,dict) or u.get("kind")!=WRITER:
                    n["invalid_writer_response"]+=1; continue
                k=exact(p)
                if not k or not k[0] or not k[1]:
                    n["missing_title_or_body"]+=1; continue
                if compact(k[1]) in refs:
                    n["identical_reference_body_excluded"]+=1; continue
                if name==SUPPORT:
                    phase=frozen.get(str(u.get("style_prompt","")).strip())
                    if phase is None: raise ValueError("comparison writer used an unexpected prompt")
                    stage,group="later_competition_prompt_comparison",None
                else:
                    phase,stage,group=classify(run,c["created_at"],lookup[k])
                poem_id="api-"+hashlib.sha256(k[1].encode()).hexdigest()[:20]
                dst=records.get(poem_id)
                if dst is None:
                    dst=records[poem_id]={"id":poem_id,"title":p["title"],"lines":p["lines"],
                         "text":"\n".join(p["lines"]),"provenance":[]}
                else:
                    assert identity(dst["lines"])==k[1], poem_id
                    n["duplicate_body_occurrences"]+=1
                prov={"generation":phase,"run":name,"stage":stage,"topic":u.get("topic"),"model":c["model"],
                      "created_at":c["created_at"],"api_cache_key":c["key"],"cache_path":rel(cache),"cache_line":ln,
                      "ledger_path":rel(ledger),"ledger_lines":live[ck],
                      "saved_record_links":lookup[k]}
                if group: prov["benchmark_group"]=group
                if p["title"]!=dst["title"]: prov["alternate_raw_title"]=p["title"]
                if p["lines"]!=dst["lines"]: prov["alternate_raw_lines"]=p["lines"]
                dst["provenance"].append(prov)
                n["retained_occurrences"]+=1
                if lookup[k]: n["occurrences_with_saved_review_or_draft_link"]+=1
            unmatched.update((rel(ledger),key) for key in set(live)-seen)
        n["live_writer_calls_without_raw_cache_row"]=len(unmatched)
        n["matched_distinct_live_writer_keys"]=len(seen_live)
        inventory.append({"run":name,**dict(n)})
    values=list(records.values())
    for r in values:
        r["provenance"].sort(key=lambda x:(x["generation"],x["created_at"],x["run"],x["cache_line"]))
        r["generations"]=sorted({p["generation"] for p in r["provenance"]})
        r["primary_generation"]=r["generations"][0]
    values.sort(key=lambda r:(r["primary_generation"],r["provenance"][0]["created_at"],r["id"]))
    metrics={"scope":"checked-out VFSE-V2 GA artifacts; frozen named run list; no API access",
             "unique_poem_bodies":len(values),"retained_api_occurrences":sum(len(r["provenance"]) for r in values),
             "counts_by_generation":[{"generation":g,"unique_poems_present":sum(g in r["generations"] for r in values),
                 "unique_poems_primary":sum(g==r["primary_generation"] for r in values),
                 "occurrences":sum(p["generation"]==g for r in values for p in r["provenance"])} for g in range(1,9)],
             "source_inventory":inventory,"known_non_writer_runs":NO_WRITER_RUNS,"unknown_unscanned_run_directories":unexplained}
    return values,metrics

def write_exports(records,metrics):
    (HERE/"poems.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n" for r in records),encoding="utf-8")
    (HERE/"inventory.json").write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for g in range(1,9):
        m=metrics["counts_by_generation"][g-1]
        lines=[f"# GEN{g}：API 原始诗作","","只展示该阶段首次归档的诗作。已在更早阶段归档的同文，列在文末。",
               f"本阶段 {m['occurrences']} 次有原文的 API 写诗调用；{m['unique_poems_present']} 个不同正文；{m['unique_poems_primary']} 个首次归档。",""]
        for r in records:
            if r["primary_generation"]!=g: continue
            p=r["provenance"][0]
            topic=p["topic"] or "未记录"
            lines.extend([f"## {r['title']}","",f"`{r['id']}` · {p['run']} · 题目：{topic}","","```text",r["text"],"```",""])
        earlier=[r for r in records if g in r["generations"] and r["primary_generation"]!=g]
        if earlier:
            lines+=["## 此阶段重复出现的正文",""]+[f"- {r['title']} · `{r['id']}` · [首次归档 GEN{r['primary_generation']}](GEN{r['primary_generation']}.md)" for r in earlier]+[""]
        (HERE/f"GEN{g}.md").write_text("\n".join(lines),encoding="utf-8")
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supplemental-writer-dir",type=Path,
        help="Optional verified writer log directory of the later Gen 6 vs Gen 7 competition comparison.")
    args=parser.parse_args()
    r,m=build(args.supplemental_writer_dir);write_exports(r,m);print(json.dumps({k:v for k,v in m.items() if k!="source_inventory"},ensure_ascii=False))
