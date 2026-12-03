"""Offline, read-only evidence audit. Does not invoke a judge or update acceptance."""
from collections import Counter
from pathlib import Path
import argparse
import json

from .judge_v3_calibration import (
    LAB, BASE, CONFIG, read, load_config, rubric_hash, judge_signature, spearman
)

from .calibrated_panel_id_evidence import evidence_catalog, resolve_evidence

def audit():
    cfg=load_config(CONFIG)
    current=(rubric_hash(),judge_signature(cfg))
    data=read(LAB/"dataset.json")
    cases={c["id"]:c for c in data["cases"]}
    baseline={c["blind_id"]:c for c in read(BASE/"panel_lab/panel_v2_calibration.json")["poems"]}
    scores=Counter()
    groups={}
    for p in sorted((LAB/"scores").glob("*.json")):
        s=read(p)
        k=(s.get("rubric_hash"),s.get("judge_signature"))
        scores[k]+=1
        c=cases.get(s.get("case_id"))
        if c is None or not isinstance(c.get("human_score"), (int,float)):
            continue
        b=baseline.get(c.get("old_blind_id"))
        if b and c["title"]==b["title"] and c["human_score"]==b["human_score"]:
            groups.setdefault(k,[]).append((c["human_score"],s["quality"],b["panel_v2_score"]))
    by_revision=[]
    for k,n in sorted(scores.items(),key=lambda kv:(kv[0]!=current,-kv[1])):
        pairs=groups.get(k,[])
        rs=spearman(*zip(*[(a,b) for a,b,_ in pairs])) if len(pairs)>2 else None
        rb=spearman(*zip(*[(a,c) for a,_,c in pairs])) if len(pairs)>2 else None
        by_revision.append({"current":k==current,"rubric_hash":k[0],"judge_signature":k[1],
                            "saved_count":n,"matched_human":len(pairs),"candidate_rho":rs,
                            "legacy_panel_rho_on_same_cases":rb})
    failures=Counter()
    if (LAB/"live/errors.json").exists():
        for fail in read(LAB/"live/errors.json"):
            e=fail["error"]
            reason="payment_required" if "HTTP 402" in e else "quote_validation" if "引文不在待评诗中" in e else "other"
            failures[reason]+=1
    catalog_check={"pass":0,"fail":0}
    for c in cases.values():
        catalog=evidence_catalog(c.get("title") or "",c["text"])
        try:
            for k,v in catalog.items():
                if resolve_evidence(catalog,[k])!=[v]:
                    raise ValueError("source changed")
            try:
                resolve_evidence(catalog,["L99999"])
            except ValueError:
                pass
            else:
                raise ValueError("fabricated ID accepted")
            catalog_check["pass"]+=1
        except ValueError:
            catalog_check["fail"]+=1
    return {"mode":"offline no API", "cases":len(cases),"human_labels":sum(isinstance(c.get("human_score"),(int,float)) for c in cases.values()),
            "current_score_count":scores[current],"score_revisions":by_revision,"calibration_failures":dict(failures),
            "evidence_catalog_check":catalog_check,"acceptance_file_exists":(LAB/"acceptance.json").is_file(),
            "thresholds":data["criteria"],
            "panel_proposal":{
                "deterministic_gate":"Check topic/form, duplicate corpus overlap, valid quotation IDs. Do not rank literary taste by these gates.",
                "substance_supervisor":"Score the originality/depth and clarity of one central insight; reject slogan endings and unresolved riddles.",
                "craft_supervisor":"Independently score diction, line breaks, image linkage, and ending. Good surface polish cannot rescue weak substance.",
                "blind_preference_supervisor":"For plausible survivors only, A/B and B/A independently, no author, source, or prior scores; disagreement is unresolved.",
                "evidence_update":"Use immutable title/line IDs rather than asking reviewers to retype source. Resolve to exact original text after response; a valid ID alone is not proof the interpretation is sound.",
                "promotion":"Freeze and compare on the same cases; calibrate on existing labels, then verify controlled degradation and order stability. Collect the user's fresh blind review and acceptance. Only then run a capped Gen 8 with held-out topics; report candidate-vs-reference blind choices and overlap separately."
            }}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    payload=json.dumps(audit(),ensure_ascii=False,indent=2)
    if a.output:
        a.output.write_text(payload+"\n",encoding="utf-8")
    print(payload)

