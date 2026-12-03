"""Verify a matching human ballot and save an experimental Gen 8 selection."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from gen8_human_screen import OUT, m

def score(key, ballot):
    arms={"parent","g08-precision","g08-relational"}
    assignments=key["assignments"]
    if not assignments or ballot.get("review_id")!=key["review_id"] or set(ballot["ballots"])!=set(assignments):
        raise ValueError("Wrong or incomplete ballot")
    wins=Counter(); kept=Counter(); abstained=Counter()
    for tid,slot in assignments.items():
        if set(slot)!=set("ABC") or set(slot.values())!=arms:
            raise ValueError("Bad review key")
        row=ballot["ballots"][tid]
        vote, keep=row["vote"], row["keep"]
        if not isinstance(keep,list) or any(not isinstance(k,str) or k not in slot for k in keep) or len(keep)!=len(set(keep)):
            raise ValueError("Bad keep choices")
        if vote in slot and vote in keep:
            wins[slot[vote]]+=1
        elif vote=="tie" and len(keep)>=2:
            abstained[vote]+=1
        elif vote=="neither" and not keep:
            abstained[vote]+=1
        else:
            raise ValueError("Inconsistent vote")
        kept.update(slot[k] for k in keep)
    n=len(assignments)
    winners=[a for a in arms-{"parent"} if n>=3 and wins[a]>n/2 and kept[a]>=kept["parent"]]
    return {"topics":n,"wins":dict(wins),"kept":dict(kept),"abstained":dict(abstained),
            "experimental_selection":winners[0] if winners else None,"promoted":False,
            "note":"Three-topic screening, not an independent quality or style-equivalence validation."}

def main():
    p=argparse.ArgumentParser();p.add_argument("ballot",nargs="?",type=Path);p.add_argument("--save",action="store_true")
    args=p.parse_args()
    key=m.read(OUT/"review_key.json")
    if args.ballot is None:
        # Dry-run every outcome; no user ballot or artifact is written.
        from itertools import product
        for winners in product("ABC",repeat=len(key["assignments"])):
            fake={"review_id":key["review_id"],"ballots":{tid:{"vote":v,"keep":[v]}
                for tid,v in zip(key["assignments"],winners)}}
            assert score(key,fake)["topics"]==len(winners)
        print("Offline ballot tally passed all synthetic winner combinations.")
        return
    result=score(key,m.read(args.ballot))
    chosen=result["experimental_selection"]
    if chosen:
        prompt=(OUT/f"{chosen}.txt").read_text(encoding="utf-8").strip()
        if sha256(prompt.encode()).hexdigest()!=key["hashes"][chosen]:
            raise ValueError("Candidate hash changed after review")
    if args.save:
        report=OUT/"human_selection.json"
        with report.open("x",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
        if chosen:
            with (OUT/"gen8_selected_prompt.txt").open("x",encoding="utf-8") as f: f.write(prompt+"\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()

