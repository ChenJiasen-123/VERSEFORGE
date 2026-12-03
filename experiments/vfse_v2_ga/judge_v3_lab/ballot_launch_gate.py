"""Offline launch gate for the staged VerseForge pairwise supervisor."""
import json
import sys
from pathlib import Path

VERDICTS = {"A", "B", "tie", "neither"}

def consensus(ab, ba):
    if not isinstance(ab, str) or not isinstance(ba, str):
        return "unresolved"
    return ab if ab in VERDICTS and ab == ba else "unresolved"

def evaluate(result):
    rows = result["rows"]
    if not rows:
        raise ValueError("calibration needs at least one human-voted pair")
    details = {}
    for key, row in rows.items():
        human = row["human"]
        if human not in VERDICTS:
            raise ValueError("invalid or missing human verdict")
        v = consensus(row["AB"],row["BA"])
        details[key] = {"verdict":v,"human":human,"agrees":v==human}
    n = len(details)
    consistent = sum(r["verdict"]!="unresolved" for r in details.values())
    correct = sum(r["agrees"] for r in details.values())
    reject = [r for r in details.values() if r["human"]=="neither"]
    rejects = sum(r["agrees"] for r in reject)
    # Exploratory canary only. Passing cannot authorize or start a run.
    canary_pass = consistent/n >= .8 and correct/n >= .8 and bool(reject) and rejects==len(reject)
    return {"pairs":n,"order_consistent":consistent,"human_agreement":correct,
            "both_rejected_correctly":rejects,"both_rejected_cases":len(reject),
            "canary_pass":canary_pass,"authorizes_live_evolution":False,"details":details}

def main():
    path=Path(__file__).parent/"runs"/"dot-ballot-judge-gate-20261203"/"result.json"
    if "--self-test" in sys.argv:
        assert consensus("A","A")=="A" and consensus("tie","tie")=="tie"
        assert consensus("neither","neither")=="neither"
        assert consensus("A","B")=="unresolved" and consensus("A",None)=="unresolved"
        assert consensus("tie","neither")=="unresolved"
        out=evaluate({"rows":{"1":{"AB":"A","BA":"A","human":"A"},
                              "2":{"AB":"neither","BA":"neither","human":"neither"}}})
        assert out["canary_pass"] and not out["authorizes_live_evolution"]
        out=evaluate({"rows":{"1":{"AB":"A","BA":"A","human":"A"}}})
        assert not out["canary_pass"]
        print("Offline self-tests passed.")
    out=evaluate(json.loads(path.read_text(encoding="utf-8")))
    print(json.dumps(out,ensure_ascii=False,indent=2))
    if "--save" in sys.argv:
        path.with_name("launch_gate.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")

if __name__ == "__main__":
    main()

