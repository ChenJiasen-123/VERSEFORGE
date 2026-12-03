"""Check exported corpus integrity and raw source provenance. No network or writes."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

here=Path(__file__).resolve().parent
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument("--supplemental-writer-dir",type=Path)
args=ap.parse_args()
read=lambda p: json.loads(p.read_text(encoding="utf-8-sig"))
records=[json.loads(l) for l in (here/"poems.jsonl").read_text(encoding="utf-8").splitlines()]
inv=read(here/"inventory.json")
refpath=here.parent/"data/corpus.jsonl"
compact=lambda s: re.sub(r"[^\w\u3400-\u9fff]","",s)
refs={compact(r["text"]) for r in (json.loads(l) for l in refpath.read_text(encoding="utf-8-sig").splitlines() if l)}
@lru_cache()
def rowfile(path):
    return path.read_text(encoding="utf-8-sig").splitlines()
def src(ref):
    assert "\\" not in ref and not ref.startswith("/") and ":" not in ref and ".." not in ref.split("/")
    if ref.startswith("supplemental/"):
        return args.supplemental_writer_dir/Path(ref).name if args.supplemental_writer_dir else None
    return here.parent/ref
def source_row(ref,no):
    f=src(ref)
    return None if f is None else json.loads(rowfile(f)[no-1])
seen_ids=set()
seen_keys=set()
by_phase=Counter()
skipped=0
for rec in records:
    body="\n".join(s.strip() for s in rec["lines"] if s.strip())
    assert body and compact(body) not in refs
    assert rec["id"]=="api-"+hashlib.sha256(body.encode()).hexdigest()[:20]
    assert rec["id"] not in seen_ids
    seen_ids.add(rec["id"])
    assert rec["text"]=="\n".join(rec["lines"])
    assert sorted({p["generation"] for p in rec["provenance"]})==rec["generations"]
    assert rec["primary_generation"]==min(rec["generations"])
    for pr in rec["provenance"]:
        loc=pr["cache_path"],pr["api_cache_key"]
        assert loc not in seen_keys and len(loc[1])==64
        seen_keys.add(loc)
        by_phase[pr["generation"]]+=1
        c=source_row(pr["cache_path"],pr["cache_line"])
        if c is None:
            skipped+=1
            assert pr["stage"]=="later_competition_prompt_comparison"
            continue
        raw=json.loads(c["content"])
        assert c["purpose"]=="rpe_generate_poem" and c["model"]==pr["model"] and c["key"]==pr["api_cache_key"]
        assert raw["title"]==pr.get("alternate_raw_title",rec["title"])
        assert raw["lines"]==pr.get("alternate_raw_lines",rec["lines"])
        assert "\n".join(s.strip() for s in raw["lines"] if s.strip())==body
        for n in pr["ledger_lines"]:
            l=source_row(pr["ledger_path"],n)
            assert l["mock"] is False and l["cache_hit"] is False and l["purpose"]=="rpe_generate_poem"
            assert (l["cache_key"],l["model"])==(c["key"],c["model"])
        assert all(src(link["path"]).is_file() for link in pr["saved_record_links"])
assert len(seen_ids)==inv["unique_poem_bodies"] and len(seen_keys)==inv["retained_api_occurrences"]
for phase in inv["counts_by_generation"]:
    g=phase["generation"]
    assert by_phase[g]==phase["occurrences"]
    assert sum(g in r["generations"] for r in records)==phase["unique_poems_present"]
    assert sum(g==r["primary_generation"] for r in records)==phase["unique_poems_primary"]
    md=(here/f"GEN{g}.md").read_text(encoding="utf-8")
    assert md.count("```text\n")==phase["unique_poems_primary"]
    assert all(f'`{x["id"]}`' in md for x in records if g in x["generations"])
print(f"OK: {len(seen_ids)} unique poems / {len(seen_keys)} occurrences; {len(seen_keys)-skipped} raw+ledger source rows checked")
if skipped:
    print(f"{skipped} supplemental records structurally verified only; pass --supplemental-writer-dir to verify raw sources.")
