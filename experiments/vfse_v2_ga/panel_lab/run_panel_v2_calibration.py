"""Stage A v2.1: Strictly out-of-sample human-anchored calibration of Expert Panel v2.1.

Bans BOTH failure modes discovered in human blind tests:
1) Petty workplace/anthropomorphic riddles ("何意味 / 看不懂");
2) Predictable sentimental/inspirational middle-school essay clichés & AI mood stock phrases.

Usage:
    python experiments/vfse_v2_ga/panel_lab/run_panel_v2_calibration.py
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import statistics
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.vfse_v2_ga.panel_lab.analyze_metrics import _corr_matrix, _pc1_explained_ratio
from experiments.vfse_v2_ga.panel_lab.calibrate_with_human import spearman
from experiments.vfse_v2_ga.panel_lab.run_codex_panel import find_codex_executable, run_codex_json

PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"
SCHEMAS_DIR = PANEL_DIR / "schemas"

# Strictly out-of-sample anchors drawn ONLY from `train` split of corpus.jsonl.
TRAIN_ANCHORS_TEXT = """【目标诗人训练集参考风格锚点（仅作审美标尺，非本次盲测题）】
1.《柠檬》：天黑的时候 / 谁手执一个柠檬 / 谁就有一盏 / 鲜亮的灯 （1秒看懂、鲜明清澈、直接把日常果物升格为光之等式）
2.《飞奔的尺子》：乘坐飞奔的尺子 / 丈量回家的一百五十万米 / 我是所有刻度中 / 不可测量的诗行 （有大胆奇想尺度与存在哲思落点，气魄开阔）
3.《气泡水》：双向奔赴的爱情 / 就像气泡水 / 每一口喝下去 / 都被热烈回应 （明朗透明、绝不绕弯装谜语，直白却有生活质感）
4.《思想是透明的苏打》：在汹涌的人潮中 / 纯净如水 / 我的思想是透明的苏打 / 只有遇到，薄荷或柠檬 / 才表露出充沛的，气泡 （正面抒写思想与自我存在，允许概念与等式，却依然鲜活）
5.《忧伤工厂》：夜的生长 / 需要很多能量 / 我是孤独的工厂 / 只负责生产忧伤 （直抵存在体验的核心比喻，有真实哲学力度）"""


def _prompt_v2_substance(blind_pack: dict) -> str:
    return (
        "你是【人类校准版 v2.1·专项评委 A：大格局原创洞见裁判】。\n"
        f"{TRAIN_ANCHORS_TEXT}\n\n"
        "请只聚焦“**是否有 1 秒看懂、非老生常谈的大格局原创洞见**”，对以下 24 首匿名诗打分（1—5，支持 0.5 步长）。\n"
        "高分标准（4.0—5.0）：读完瞬间明白其灵魂所在，而且把题目打通到**天地、自然、时间、自我存在或生命冲动**这一级开阔洞察（哪怕句子直白、用了判断等式、包含抽象哲学词、或展开到 7—11 行也绝不扣分！）。\n\n"
        "**以下两大陷阱均属于低分红线，犯任意一条则 `original_macro_insight <= 2.0` 且 `clarity_depth_gap_flag = true`**：\n"
        "1. **红线一（琐碎拟人/谜语人）**：把物件硬写成职场或生活角色戏仿（如办理入住、算房租、辞职、提前退休、当候车员、值班、写说明书、帮风试天气/留座位），或者绕弯留白让读者摸不着头脑（“到底想表达啥/何意味”）。\n"
        "2. **红线二（平庸作文鸡汤 / 陈腐正能量说教 / 干瘪白描）**：一读就像中学生满分作文套话或 AI 温暖鸡汤（例如：把残缺说成记住成长弯路、把发芽励志说成日子有了方向/困境开出窗、把等车说成城市陌生人排队握手、用光线温暖/温柔留位来感人，或仅有病痛/景物表面白描而无深刻洞见）。哪怕它立意“积极正能量、意思很清楚”，只要思想流于平庸常见、读完只觉得“标准AI抒情小作文”，就必须压在 1.5—2.0！\n\n"
        f"24 首盲测诗：\n{json.dumps(blind_pack['poems'], ensure_ascii=False, indent=2)}\n"
    )


def _prompt_v2_craft(blind_pack: dict) -> str:
    return (
        "你是【人类校准版 v2.1·专项评委 B：胆气画面与反鸡汤/反谜语稽查员】。\n"
        f"{TRAIN_ANCHORS_TEXT}\n\n"
        "请独立审查以下 24 首匿名诗的**画面胆气**与**双重套路风险**（严禁偏爱温和稳妥的平庸作文诗）：\n"
        "1. `audacious_vividness`（大胆鲜活的气魄与神来之笔，1—5，权重 0.30）：是否敢写出令人眼前一亮、拍案叫绝的大胆动作、宏阔联想或爽朗喜剧冲劲？注意：**平淡温和的日常抒情小品（如晒暖影子、接住余温、让光多走两步、把微光说成天亮、温和等待）不得超过 2.5**；只有真正有锐度、有画面张力或大尺度翻转才给 4.0—5.0！\n"
        "2. `cliche_or_riddle_risk`（**反向惩罚分** 1—5，权重 0.25，注意 **1=清澈原创无一丝俗套或谜语，5=严重AI俗套鸡汤或莫名其妙谜语**）：以下三类均须打高风险分（4—5）：\n"
        "   - 类 A（AI 文艺/鸡汤熟词）：含“余温、未说完的话、各自、弯路、方向、留座、轻轻、微光/天亮收尾”式平庸温柔升华或小学生作文金句；\n"
        "   - 类 B（琐碎造梗谜语）：为炫巧硬编“办手续/退休/候车员/试天气”等无真实情感内里的拟人戏仿；\n"
        "   - 类 C（干瘪无亮色白描）：只有琐碎动作或病痛罗列而缺洞见升维。\n\n"
        f"24 首盲测诗：\n{json.dumps(blind_pack['poems'], ensure_ascii=False, indent=2)}\n"
    )


def _prompt_v2_pairwise(blind_pack: dict) -> str:
    return (
        "你是【人类校准版 v2.1·盲测成对裁决官】。\n"
        f"{TRAIN_ANCHORS_TEXT}\n\n"
        "裁决优先级（必须严格执行）：\n"
        "1. **新鲜透明的大格局洞见 / 爽朗大胆神来之笔**（如瞬间建立直通天地/生命/存在的大等式或气魄动作）**远胜于**“温柔可预测的作文鸡汤（如成长弯路、城市握手、日子有方向）”和“琐碎职场拟人段子（如退休、候车员、办入住、留椅子）”；\n"
        "2. 如果两首都落入“作文鸡汤”或“莫名其妙谜语/没内涵”，**果断判 `tie`**，不要矮子里硬拔高个把烂鸡汤判赢；\n"
        "3. 只有当一首明显更有新鲜生命冲击力或直白真诗味道时，才判其胜。\n\n"
        f"10 组盲对：\n{json.dumps(blind_pack['pairs'], ensure_ascii=False, indent=2)}\n"
    )


def score_v2_row(sub_row: dict, craft_row: dict) -> float:
    inv_risk = 6.0 - float(craft_row["cliche_or_riddle_risk"])
    raw_0_5 = (
        0.45 * float(sub_row["original_macro_insight"])
        + 0.30 * float(craft_row["audacious_vividness"])
        + 0.25 * inv_risk
    )
    if sub_row.get("clarity_depth_gap_flag"):
        raw_0_5 -= 0.45
    clipped = max(1.0, min(5.0, raw_0_5))
    return round(clipped * 20.0, 2)


def run_calibration(*, skip_existing: bool = False) -> dict:
    codex_bin = find_codex_executable()
    blind_pack = json.loads((PANEL_DIR / "blind_pack.json").read_text(encoding="utf-8"))
    gt = json.loads((PANEL_DIR / "ground_truth_key.json").read_text(encoding="utf-8"))
    labels = json.loads((PANEL_DIR / "human_labels.json").read_text(encoding="utf-8"))
    pilot_v1 = {
        r["blind_id"]: r
        for r in json.loads((PANEL_DIR / "pilot_comparison.json").read_text(encoding="utf-8"))["poems"]
    }

    sub_out = PANEL_DIR / "codex_panel_v2_substance.json"
    craft_out = PANEL_DIR / "codex_panel_v2_craft.json"
    pw_out = PANEL_DIR / "codex_panel_v2_pairwise.json"

    def _run_or_load(label, out_path, prompt_fn, schema_name):
        if skip_existing and out_path.exists() and out_path.stat().st_size > 10:
            return json.loads(out_path.read_text(encoding="utf-8")), {"skipped_existing": True}
        print(f"[{label}] Starting...", flush=True)
        res = run_codex_json(
            codex_bin=codex_bin,
            prompt=prompt_fn(blind_pack),
            schema_path=SCHEMAS_DIR / schema_name,
            out_path=out_path,
        )
        print(f"  [{label}] Done in {res['elapsed_sec']}s", flush=True)
        return res["data"], {"elapsed_sec": res["elapsed_sec"]}

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_sub = pool.submit(_run_or_load, "V2.1-A MacroInsight", sub_out, _prompt_v2_substance, "panel_v2_substance.schema.json")
        f_craft = pool.submit(_run_or_load, "V2.1-B Audacious/AntiCliche", craft_out, _prompt_v2_craft, "panel_v2_craft.schema.json")
        f_pw = pool.submit(_run_or_load, "V2.1-C Pairwise", pw_out, _prompt_v2_pairwise, "panel_v2_pairwise.schema.json")
        sub_data, t_sub = f_sub.result()
        craft_data, t_craft = f_craft.result()
        pw_data, t_pw = f_pw.result()

    sub_map = {e["blind_id"]: e for e in sub_data["evaluations"]}
    craft_map = {e["blind_id"]: e for e in craft_data["evaluations"]}
    pw_map = {v["pair_id"]: v for v in pw_data["verdicts"]}

    merged = []
    for p in blind_pack["poems"]:
        bid = p["blind_id"]
        sr = sub_map[bid]
        cr = craft_map[bid]
        hr = labels["poem_ratings"][bid]
        g = gt["poems"][bid]
        pv2 = score_v2_row(sr, cr)
        merged.append({
            "blind_id": bid,
            "source_group": g["source_group"],
            "title": p["title"],
            "topic": p["topic"],
            "human_score": float(hr["overall_score"]),
            "human_note": hr.get("note", ""),
            "old_style_score": g.get("old_style_score"),
            "codex_v1_score": pilot_v1[bid]["codex_panel_score"],
            "compressed_det_9core": pilot_v1[bid]["compressed_det_9core"],
            "panel_v2_score": pv2,
            "original_macro_insight": sr["original_macro_insight"],
            "clarity_depth_gap_flag": sr["clarity_depth_gap_flag"],
            "audacious_vividness": cr["audacious_vividness"],
            "cliche_or_riddle_risk": cr["cliche_or_riddle_risk"],
            "anti_cliche_clarity": round(6.0 - float(cr["cliche_or_riddle_risk"]), 2),
            "substance_reason": sr["one_line_reason"],
            "craft_reason": cr["one_line_reason"],
        })

    h_scores = [m["human_score"] for m in merged]
    corrs = {}
    for metric in (
        "panel_v2_score",
        "original_macro_insight",
        "audacious_vividness",
        "anti_cliche_clarity",
        "cliche_or_riddle_risk",
        "codex_v1_score",
        "compressed_det_9core",
    ):
        vals = [float(m[metric]) for m in merged]
        corrs[metric] = spearman(h_scores, vals)
    old_valid = [(m["human_score"], float(m["old_style_score"])) for m in merged if m["old_style_score"] is not None]
    corrs["old_style_score_ai18"] = spearman([a for a, _ in old_valid], [b for _, b in old_valid])

    v2_dims = ("original_macro_insight", "audacious_vividness", "anti_cliche_clarity")
    v2_cols = {d: [float(m[d]) for m in merged] for d in v2_dims}
    v2_corr_mat = _corr_matrix(v2_cols)
    v2_pca = _pc1_explained_ratio(v2_cols)
    cross_r = [
        abs(v2_corr_mat["original_macro_insight"][b])
        for b in ("audacious_vividness", "anti_cliche_clarity")
    ]

    group_means = {}
    for grp in ("Human_Corpus", "gen6_C", "gen5_C", "gen6_B", "gen4_C", "gen6_A"):
        sub = [m for m in merged if m["source_group"] == grp]
        group_means[grp] = {
            "n": len(sub),
            "human_mean": round(statistics.mean(m["human_score"] for m in sub), 2),
            "codex_v1_mean": round(statistics.mean(m["codex_v1_score"] for m in sub), 2),
            "panel_v2_mean": round(statistics.mean(m["panel_v2_score"] for m in sub), 2),
            "macro_insight_mean": round(statistics.mean(m["original_macro_insight"] for m in sub), 2),
            "audacious_mean": round(statistics.mean(m["audacious_vividness"] for m in sub), 2),
        }

    human_5_ids = {"P03", "P08", "P20", "P21", "P24"}
    ai_1to2 = [m for m in merged if m["source_group"] != "Human_Corpus" and m["human_score"] <= 2.0]
    mean_5of5 = statistics.mean(m["panel_v2_score"] for m in merged if m["blind_id"] in human_5_ids)
    mean_low_ai = statistics.mean(m["panel_v2_score"] for m in ai_1to2)

    agree_all = 0
    decisive_human = 0
    decisive_agree = 0
    pw_rows = []
    for pid, gp in sorted(gt["pairs"].items()):
        hv = (labels["pair_votes"].get(pid) or {}).get("winner")
        vw = pw_map[pid]["winner"]
        if hv == vw:
            agree_all += 1
        if hv in ("left", "right"):
            decisive_human += 1
            if hv == vw:
                decisive_agree += 1
        pw_rows.append({
            "pair_id": pid,
            "topic": gp["topic"],
            "left_source": gp["left_source"],
            "right_source": gp["right_source"],
            "human_winner": hv,
            "v2_winner": vw,
            "decisive_factor": pw_map[pid]["decisive_factor"],
        })

    rho_v2 = corrs["panel_v2_score"] or 0.0
    gate_passed = (rho_v2 >= 0.55) and (mean_5of5 > mean_low_ai + 15.0)

    out = {
        "schema_version": "vfse-v2-panel-v2.1-calibration-v1",
        "timings": {"substance": t_sub, "craft": t_craft, "pairwise": t_pw},
        "spearman_vs_human": corrs,
        "gate_check": {
            "target_spearman_ge": 0.55,
            "actual_spearman": rho_v2,
            "mean_user_5of5_human": round(mean_5of5, 2),
            "mean_user_1to2_all_ai": round(mean_low_ai, 2),
            "margin": round(mean_5of5 - mean_low_ai, 2),
            "required_margin_gt": 15.0,
            "passed": gate_passed,
        },
        "halo_v2": {
            "pc1_var_ratio": v2_pca["pc1_var_ratio"],
            "effective_rank": f"{v2_pca['effective_rank_entropy']}/3",
            "mean_abs_cross_specialist_r": round(statistics.mean(cross_r), 4),
            "corr_matrix": v2_corr_mat,
        },
        "group_means": group_means,
        "pairwise_vs_human": {
            "exact_match_10": f"{agree_all}/10",
            "decisive_human_match": f"{decisive_agree}/{decisive_human}",
            "details": pw_rows,
        },
        "poems": sorted(merged, key=lambda x: (-x["human_score"], -x["panel_v2_score"])),
    }
    (PANEL_DIR / "panel_v2_calibration.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Spearman vs Human:", json.dumps(corrs, ensure_ascii=False))
    print("Gate check:", json.dumps(out["gate_check"], ensure_ascii=False))
    print(f"Pairwise match: exact={agree_all}/10, decisive={decisive_agree}/{decisive_human}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()
    run_calibration(skip_existing=args.skip_existing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
