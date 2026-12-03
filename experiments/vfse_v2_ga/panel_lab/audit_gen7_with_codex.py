"""Cross-family strictly blind audit of Gen 7 benchmark poems using calibrated Codex v2.1 (gpt-6.1-sol, high).

Tests whether Gen 7 Group C beats Gen 7 Group B/A under an independent model family
and eliminates petty riddles & sentimental essay clichés compared with Gen 6 Group C.

Usage:
    python experiments/vfse_v2_ga/panel_lab/audit_gen7_with_codex.py
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import random
import statistics
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.vfse_v2_ga.panel_lab.run_codex_panel import find_codex_executable, run_codex_json
from experiments.vfse_v2_ga.panel_lab.run_panel_v2_calibration import (
    _prompt_v2_craft,
    _prompt_v2_substance,
    score_v2_row,
)

BASE_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga"
PANEL_DIR = BASE_DIR / "panel_lab"
SCHEMAS_DIR = PANEL_DIR / "schemas"


def run_audit(run_id: str = "vfse-v2-gen7-human-aligned") -> dict:
    bench_path = BASE_DIR / "runs" / run_id / "benchmark" / "benchmark.json"
    bench = json.loads(bench_path.read_text(encoding="utf-8"))

    raw = []
    for grp in ("A", "B", "C"):
        for ev in bench["groups"][grp]["evaluations"]:
            if not ev.get("ok"):
                continue
            gen = ev["generation"]
            raw.append({
                "group": grp,
                "topic_id": ev["topic_id"],
                "topic": ev["topic"],
                "repetition": ev["repetition"],
                "title": gen.get("title") or ev["topic"],
                "text": gen["text"],
                "deepseek_style_score": ev["components"]["style_score"],
                "deepseek_eligible": ev["components"]["eligible"],
            })

    rng = random.Random(20261207)
    shuffled = list(raw)
    rng.shuffle(shuffled)
    assert len(shuffled) == 24, f"Expected 24 OK Gen7 benchmark poems, got {len(shuffled)}"

    blind_poems = []
    gt_map = {}
    for idx, item in enumerate(shuffled, 1):
        bid = f"G{idx:02d}"
        blind_poems.append({
            "blind_id": bid,
            "topic": item["topic"],
            "title": item["title"],
            "text": item["text"],
        })
        gt_map[bid] = item

    blind_pack = {"poems": blind_poems}
    codex_bin = find_codex_executable()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_sub = pool.submit(
            run_codex_json,
            codex_bin=codex_bin,
            prompt=_prompt_v2_substance(blind_pack),
            schema_path=SCHEMAS_DIR / "panel_v2_substance.schema.json",
            out_path=PANEL_DIR / "gen7_codex_substance.json",
        )
        f_craft = pool.submit(
            run_codex_json,
            codex_bin=codex_bin,
            prompt=_prompt_v2_craft(blind_pack),
            schema_path=SCHEMAS_DIR / "panel_v2_craft.schema.json",
            out_path=PANEL_DIR / "gen7_codex_craft.json",
        )
        sub_res = f_sub.result()["data"]
        craft_res = f_craft.result()["data"]

    sub_map = {e["blind_id"]: e for e in sub_res["evaluations"]}
    craft_map = {e["blind_id"]: e for e in craft_res["evaluations"]}

    rows = []
    for p in blind_poems:
        bid = p["blind_id"]
        sr = sub_map[bid]
        cr = craft_map[bid]
        g = gt_map[bid]
        rows.append({
            "blind_id": bid,
            **g,
            "codex_v2_score": score_v2_row(sr, cr),
            "original_macro_insight": sr["original_macro_insight"],
            "clarity_depth_gap_flag": sr["clarity_depth_gap_flag"],
            "audacious_vividness": cr["audacious_vividness"],
            "cliche_or_riddle_risk": cr["cliche_or_riddle_risk"],
            "substance_reason": sr["one_line_reason"],
            "craft_reason": cr["one_line_reason"],
        })

    by_group = {}
    for grp in ("C", "B", "A"):
        sub = [r for r in rows if r["group"] == grp]
        by_group[grp] = {
            "count": len(sub),
            "codex_v2_mean": round(statistics.mean(r["codex_v2_score"] for r in sub), 2),
            "deepseek_style_mean": round(statistics.mean(r["deepseek_style_score"] for r in sub), 2),
            "macro_insight_mean": round(statistics.mean(r["original_macro_insight"] for r in sub), 2),
            "audacious_mean": round(statistics.mean(r["audacious_vividness"] for r in sub), 2),
            "cliche_riddle_risk_mean": round(statistics.mean(r["cliche_or_riddle_risk"] for r in sub), 2),
            "gap_flag_rate": round(sum(1 for r in sub if r["clarity_depth_gap_flag"]) / len(sub), 3),
        }

    out = {
        "schema_version": "vfse-v2-gen7-cross-family-audit-v1",
        "run_id": run_id,
        "codex_v2_group_summary": by_group,
        "poems": sorted(rows, key=lambda r: (r["group"], r["topic_id"], r["repetition"])),
    }
    (PANEL_DIR / "gen7_cross_family_audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Gen 7 Cross-Family Codex v2.1 Summary:")
    print(json.dumps(by_group, ensure_ascii=False, indent=2))
    return out


if __name__ == "__main__":
    run_audit()
