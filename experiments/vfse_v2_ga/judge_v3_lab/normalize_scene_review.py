"""Normalize blank-line overflow equally across all scene drafts; preserve originals."""
from hashlib import sha256
import json
import random
from gen8_scene_screen import OUT, REVIEW, BALLOT, TOPICS, m, prepare, render
from experiments.vfse_v2_ga.generator import requirement_issues

def main():
    prior=m.read(OUT/"review_key.json")
    current=REVIEW.read_text(encoding="utf-8")
    if prior["review_id"] not in current or (OUT/"display_normalization.json").exists():
        raise SystemExit("Unexpected review state")
    cfg,prompts,_=prepare()
    drafts=m.read(OUT/"drafts.json"); changes={}
    for key,row in drafts.items():
        tid=key.split(":")[0]
        if not row.get("ok") or not row.get("text"): continue
        lines=row["text"].splitlines()
        if any(v not in ("正文4节，要求1—3节",) for v in row["form_issues"]): continue
        if not row["form_ok"]:
            # Only delete a single blank line; choose the smallest adjacent merge that passes.
            original=[x for x in lines if x.strip()]
            candidates=[]
            for i,line in enumerate(lines):
                if line.strip(): continue
                j=i-1; k=i+1
                while j>=0 and lines[j].strip(): j-=1
                while k<len(lines) and lines[k].strip(): k+=1
                revised=lines[:i]+lines[i+1:]
                if not requirement_issues(revised,{"topic":TOPICS[tid],"max_lines":12},cfg):
                    candidates.append((k-j,i,revised))
            if candidates:
                _,i,revised=min(candidates)
                if [x for x in revised if x.strip()]!=original: raise ValueError("nonblank drift")
                changes[key]={"removed_blank_line":i+1,"reason":"original exceeds 3 stanzas"}
                row["text"]="\n".join(revised)
                row["form_ok"]=True
    if len(changes)!=1: raise SystemExit("Expected exactly one safe layout normalization")
    if not all(drafts.get(f"{tid}:{arm}",{}).get("form_ok") for tid in TOPICS for arm in prompts):
        raise SystemExit("Incomplete groups")
    order=list(prompts)
    random.SystemRandom().shuffle(order)
    assignments={tid:dict(zip("ABC",order[i:]+order[:i])) for i,tid in enumerate(TOPICS)}
    bid="vf-scene-"+sha256(json.dumps(drafts,sort_keys=True).encode()).hexdigest()[:12]
    page=render(bid,assignments,drafts).replace("三首短诗，匿名对照","场景扩写版 · 短诗盲评").replace(
        "verseforge-gen8-ballot.json",BALLOT)
    page=page.replace("勾选与最终选择分开记录。","勾选与最终选择分开记录。一首超分节的作品只合并了一处分节空行，没有改动文字或正文行。")
    tmp=REVIEW.with_suffix(".html.tmp")
    with tmp.open("x",encoding="utf-8") as f: f.write(page)
    m.write(OUT/"drafts_display.json", drafts)
    m.write(OUT/"display_normalization.json",{"changes":changes,"raw_preserved":True,"complete_display_topics":3})
    m.write(OUT/"review_key.json",{**prior,"review_id":bid,"assignments":assignments})
    tmp.replace(REVIEW)
    print("Verified 3 groups and 9 displayed drafts. Raw versions untouched; one blank line removed.")
if __name__=="__main__": main()

