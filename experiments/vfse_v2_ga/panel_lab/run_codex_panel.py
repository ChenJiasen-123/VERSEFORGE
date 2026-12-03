"""Run local Codex CLI (`gpt-6.1-sol`, high reasoning) small-scale panel exploration.

Executes structured read-only `--ephemeral` Codex calls:
1. Hidden metric discovery (contrastive Human Corpus vs High-scoring AI vs Flawed AI + stats_digest)
2. Panel compression, weight calibration & expert committee design
3. Strictly blind pilot across 24 poems & 10 pairs, split into 3 orthogonal specialist calls
   (Conceit Specialist, Craft/Tone Specialist, Pairwise Adjudicator) to test breaking the halo effect.

Usage:
    python experiments/vfse_v2_ga/panel_lab/run_codex_panel.py
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

NO_TOOL_GUARD = (
    "【系统执行约束】严禁调用任何终端命令、工具、代码执行或读取工作区文件；"
    "所有必需数据均已完整提供在下方文本中，请直接完成推理并输出符合 Schema 的合法 JSON。\n\n"
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"
SCHEMAS_DIR = PANEL_DIR / "schemas"

CODEX_CANDIDATES = [
    Path(r"C:\Users\Linza\.codex\.sandbox-bin\codex.exe"),
    Path(r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0\app\resources\codex.exe"),
]


def find_codex_executable() -> str:
    for p in CODEX_CANDIDATES:
        if p.exists():
            return str(p)
    found = shutil.which("codex")
    if found:
        return found
    raise FileNotFoundError("Cannot locate local codex.exe binary.")


def run_codex_json(
    *,
    codex_bin: str,
    prompt: str,
    schema_path: Path,
    out_path: Path,
    model: str = "gpt-6.1-sol",
    reasoning_effort: str = "high",
    timeout_sec: int = 360,
    retries: int = 1,
) -> dict:
    last_err = None
    for attempt in range(retries + 1):
        cmd = [
            codex_bin,
            "exec",
            "--ignore-user-config",
            "-m",
            model,
            "-c",
            f'model_reasoning_effort="{reasoning_effort}"',
            "-s",
            "read-only",
            "--ephemeral",
            "--skip-git-repo-check",
            "-C",
            str(PROJECT_ROOT),
            "--output-schema",
            str(schema_path),
            "-o",
            str(out_path),
            "-",
        ]
        t0 = time.time()
        proc = subprocess.run(
            cmd,
            input=NO_TOOL_GUARD + prompt,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_sec,
        )
        elapsed = round(time.time() - t0, 2)
        if proc.returncode == 0 and out_path.exists():
            raw = out_path.read_text(encoding="utf-8").strip()
            try:
                data = json.loads(raw)
                return {"ok": True, "elapsed_sec": elapsed, "data": data, "stderr_tail": proc.stderr[-500:]}
            except json.JSONDecodeError as exc:
                last_err = f"Invalid JSON output on attempt {attempt + 1}: {exc}\nRaw: {raw[:400]}"
        else:
            last_err = (
                f"codex exec failed (rc={proc.returncode}, elapsed={elapsed}s) on attempt {attempt + 1}: "
                f"{proc.stderr[-800:]}"
            )
    raise RuntimeError(last_err or "Unknown Codex error")


def _contrastive_examples_from_key(gt: dict) -> dict:
    poems = list(gt["poems"].values())
    human = [p for p in poems if p["source_group"] == "Human_Corpus"][:6]
    high_ai = sorted(
        [p for p in poems if p["source_group"] in ("gen6_C", "gen4_C")],
        key=lambda x: x.get("old_style_score") or 0.0,
        reverse=True,
    )[:6]
    flawed_ai = [p for p in poems if p["source_group"] in ("gen6_A", "gen5_C")][:4]

    def fmt(items):
        return [
            {
                "label": f"{p['source_group']}:{p['original_id']}",
                "topic": p["topic"],
                "title": p["title"],
                "text": p["text"],
                "old_style_score": p.get("old_style_score"),
                "old_anti_slop": p.get("old_anti_slop"),
            }
            for p in items
        ]

    return {
        "Group_X_Real_Human_Target_Corpus": fmt(human),
        "Group_Y_High_Scoring_AI": fmt(high_ai),
        "Group_Z_Flawed_Or_Mediocre_AI": fmt(flawed_ai),
    }


def _prompt_hidden_metrics(stats: dict, contrastive: dict) -> str:
    compact_stats = {
        "counts": stats["counts"],
        "det_top_separation": stats["deterministic_audit"]["feature_separation_ranked"][:12],
        "det_redundant_pairs": stats["deterministic_audit"]["redundant_pairs_ge_070"],
        "det_9core_loo_auc": stats["deterministic_audit"]["loo_corpus_vs_ai_9_core_features"]["loo_auc"],
        "det_19_loo_auc": stats["deterministic_audit"]["loo_corpus_vs_ai_19_features"]["loo_auc"],
        "judge_pca_halo": stats["judge_audit"]["pca_halo_diagnostic"],
        "judge_dim_stats": stats["judge_audit"]["dimension_stats_ranked"],
    }
    return (
        "你是汉语现代短诗计量诗学与AI评审架构研究专家。注意：你只能根据下面提供的统计摘要与对照样本进行分析，不要编造未提供的数据。\n\n"
        "背景问题：\n"
        "我们正在优化一个现代自由短诗（目标风格：极简、轻灵奇想、以小见大、日常口语、正向生机、不押韵、行末少句号）的评审体系。\n"
        "现有体系包含 19 个确定性特征与 13 维单次调用的 DeepSeek-chat LLM 评审，但统计预审计发现：\n"
        "1) 13 维 LLM 评审出现严重“光环效应”：PC1 单主成分解释 78.0% 方差（有效秩仅 2.68/13），多维度相关系数 r=0.80–0.93；\n"
        "2) 确定性 19 个特征中存在 5 组强共线（如 line_end_punct_rate 与 unpunctuated_break_rate r=-0.979），压缩为 9 个正交核心特征后留一法 AUC 反而从 0.9753 升至 0.9826；\n"
        "3) 高分 AI（Group Y）在现有指标上已经拿 73–82 分，但隐约仍有“AI 写作文味 / 固定比喻结构 / 可预测收束 / 缺少真人顿悟质感”的问题没有被现有指标抓出来。\n\n"
        "请仔细对比下面三组诗歌文本与统计摘要，挖掘 **4 到 6 个当前体系漏测或扭曲的“隐藏区分指标（Hidden Metrics）”**（兼顾可确定性程序计算的信号与需专门独立盲评裁判判断的信号），并指出现有指标的盲区或失真点。\n\n"
        f"### 统计摘要\n{json.dumps(compact_stats, ensure_ascii=False, indent=2)}\n\n"
        f"### 对照诗样（Human vs High-AI vs Flawed-AI）\n{json.dumps(contrastive, ensure_ascii=False, indent=2)}\n"
    )


def _prompt_panel_proposal(stats: dict, hidden_metrics: dict) -> str:
    compact_stats = {
        "det_feature_ranked": stats["deterministic_audit"]["feature_separation_ranked"],
        "det_redundant_pairs": stats["deterministic_audit"]["redundant_pairs_ge_070"],
        "det_9core_weights_from_data": stats["deterministic_audit"]["loo_corpus_vs_ai_9_core_features"]["weights"],
        "judge_pca_halo": stats["judge_audit"]["pca_halo_diagnostic"],
        "judge_dim_stats": stats["judge_audit"]["dimension_stats_ranked"],
    }
    return (
        "基于下面的统计审计摘要与刚发现的隐藏指标，请为 VFSE-V2 诗风评审体系设计一套**去冗余、权重再校准、打破光环效应的专家评审团方案**：\n"
        "要求：\n"
        "1. **确定性特征压缩与重加权 (`compressed_deterministic_core`)**：从现有 19 维中压缩出 8–10 个高区分度且彼此正交的核心特征（权重之和必须严格等于 1.00），并说明剔除其余共线/低区分度特征的理由；尤其评估当前仅占 0.01 权重但 Cohen's d=-1.02 的 `clause_mean_length` 等高价值特征。\n"
        "2. **LLM 评审维度压缩 (`compressed_judge_dimensions`)**：将原来的 13 维压缩为 4–5 个正交核心维度（权重之和严格等于 1.00），把最有价值的新发现隐藏指标融进去，并规定每个维度如何由不同专项评委隔离打分以打破 PC1=78% 的光环效应。\n"
        "3. **下一步专家评审团队架构 (`expert_committee_architecture`)**：给出 3–4 个具体角色分工（含建议模型层级与隔离规则）、合成公式、人类盲测校准闭环及成本控制漏斗（前期快筛 vs 决赛专家合议）。\n\n"
        f"### 统计预审计数据\n{json.dumps(compact_stats, ensure_ascii=False, indent=2)}\n\n"
        f"### 发现的隐藏指标\n{json.dumps(hidden_metrics, ensure_ascii=False, indent=2)}\n"
    )


def _prompt_specialist_conceit(blind_pack: dict) -> str:
    poems = blind_pack["poems"]
    return (
        "你是【专项评委 A：奇想格局与真人诗味裁判】。\n"
        "规则：你完全不知道以下 24 首诗（P01–P24）是真人诗作还是哪个版本 AI 生成；严禁猜测来源，严禁受行长或标点格式影响。\n"
        "请只关注“脑洞立意与隐性原创诗意”，在 1—5 分（支持 0.5 步长，严格拉开 2.0—4.5 区分度，不要全给 3.5–4.0）之间打分：\n"
        "1. `conceit_leap`（立意跃迁与双向格局，1–5）：抽象题是否瞬间落地清澈日常微物，窄小物象题是否作为“手段”撬动更大存在/情感张力；静态描物或平铺直叙 <= 2.5，真正举重若轻、读完会心一笑或眼前一亮 >= 4.0。\n"
        "2. `surprise_density`（隐藏指标·语义惊喜密度，1–5）：是否出现常规 AI 联想路径之外的“意料之外、情理之中”转折或精准重命名；如果首句一出就能猜到结尾（如“橡皮擦错字成长/芽破缝即希望”），一律 <= 2.5！\n"
        "3. `human_vs_ai_authenticity`（隐藏指标·真人手感与非模板度，1–5）：5=像人类诗人真实灵光一现、不迎合任何写作指南；1=明显感觉按提示词清单拼装或 AI 式工整讨巧。\n\n"
        f"盲测诗集（24首）：\n{json.dumps(poems, ensure_ascii=False, indent=2)}\n"
    )


def _prompt_specialist_craft(blind_pack: dict) -> str:
    poems = blind_pack["poems"]
    return (
        "你是【专项评委 B：短制工艺、生命温度与反 AI 套路稽查员】。\n"
        "规则：你完全不知道以下 24 首诗（P01–P24）的来源或分组；你**不**负责评价脑洞高级与否，请独立、严格只评判以下 3 项（1—5 分，支持 0.5 步长，严格拉开档次）：\n"
        "1. `compression_rhythm`（短制凝练与呼吸断行，1–5）：是否以极少字数立住，单核推进、断行有呼吸感且不靠句号/逗号切散文、不凑打油尾韵；冗长铺陈或散文腔 <= 2.5。\n"
        "2. `warmth_vitality`（明朗生机与克制余温，1–5）：意象是否清澈带生命力、轻巧落地而有余温；沉重灰败/墓碑苦情或硬喊鸡汤正能量口号一律 <= 2.0。\n"
        "3. `ai_slop_risk`（反向惩罚指标·AI套路/文艺腔/陈词风险，1–5，注意 **1=完全干净无套路，5=严重AI陈词滥调**）：专门捉出“余温/未说完的话/轻轻合上/原来…是…”等熟词、生硬明喻拐杖（连续“像……”）、或明显为满足规则而写的做作收尾。\n\n"
        f"盲测诗集（24首）：\n{json.dumps(poems, ensure_ascii=False, indent=2)}\n"
    )


def _prompt_pairwise_verdicts(blind_pack: dict) -> str:
    pairs = blind_pack["pairs"]
    return (
        "你是【盲测成对裁决首席评委】。以下 10 组诗（PAIR01–PAIR10）均隐去了作者、模型与版本，左（left）右（right）随机排列。\n"
        "请逐组在总体诗学水准（奇想惊喜感 + 短制凝练度 + 去 AI 套路 + 生机余味）上做出独立裁决（仅允许 left / right / tie，能分出高低时不要和稀泥选 tie），并指出唯一最决定胜负的因素。\n\n"
        f"10组盲对作品：\n{json.dumps(pairs, ensure_ascii=False, indent=2)}\n"
    )


def run_all(*, skip_existing: bool = False) -> dict:
    codex_bin = find_codex_executable()
    stats = json.loads((PANEL_DIR / "stats_digest.json").read_text(encoding="utf-8"))
    blind_pack = json.loads((PANEL_DIR / "blind_pack.json").read_text(encoding="utf-8"))
    gt = json.loads((PANEL_DIR / "ground_truth_key.json").read_text(encoding="utf-8"))

    # Sanity check: ensure blind_pack has zero leak strings
    blind_text = json.dumps(blind_pack, ensure_ascii=False)
    for forbidden in ("gen6_", "gen5_", "gen4_", "Human_Corpus", "deepseek", "style_score", "corpus.jsonl"):
        assert forbidden not in blind_text, f"Leak detected in blind_pack.json: {forbidden}"

    summary = {"codex_bin": codex_bin, "model": "gpt-6.1-sol", "reasoning_effort": "high", "steps": {}}

    # Step 1: Hidden Metrics
    hidden_out = PANEL_DIR / "codex_hidden_metrics.json"
    if skip_existing and hidden_out.exists() and hidden_out.stat().st_size > 10:
        hidden_data = json.loads(hidden_out.read_text(encoding="utf-8"))
        summary["steps"]["hidden_metrics"] = {"skipped_existing": True}
    else:
        print("[1/5] Running Codex Hidden Metric Discovery...", flush=True)
        res = run_codex_json(
            codex_bin=codex_bin,
            prompt=_prompt_hidden_metrics(stats, _contrastive_examples_from_key(gt)),
            schema_path=SCHEMAS_DIR / "hidden_metrics.schema.json",
            out_path=hidden_out,
        )
        hidden_data = res["data"]
        summary["steps"]["hidden_metrics"] = {"elapsed_sec": res["elapsed_sec"], "count": len(hidden_data["hidden_metrics"])}
        print(f"  [1/5] Done in {res['elapsed_sec']}s ({len(hidden_data['hidden_metrics'])} hidden metrics)", flush=True)

    # Step 2: Panel Compression & Weight Calibration & Expert Committee Proposal
    prop_out = PANEL_DIR / "codex_panel_proposal.json"
    if skip_existing and prop_out.exists() and prop_out.stat().st_size > 10:
        prop_data = json.loads(prop_out.read_text(encoding="utf-8"))
        summary["steps"]["panel_proposal"] = {"skipped_existing": True}
    else:
        print("[2/5] Running Codex Panel Compression & Expert Committee Design...", flush=True)
        res = run_codex_json(
            codex_bin=codex_bin,
            prompt=_prompt_panel_proposal(stats, hidden_data),
            schema_path=SCHEMAS_DIR / "panel_proposal.schema.json",
            out_path=prop_out,
        )
        prop_data = res["data"]
        summary["steps"]["panel_proposal"] = {"elapsed_sec": res["elapsed_sec"]}
        print(f"  [2/5] Done in {res['elapsed_sec']}s", flush=True)

    # Steps 3a, 3b, 3c: Run the 3 orthogonal blind specialist calls in parallel!
    conceit_out = PANEL_DIR / "codex_specialist_conceit.json"
    craft_out = PANEL_DIR / "codex_specialist_craft.json"
    pw_out = PANEL_DIR / "codex_pairwise_verdicts.json"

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
        f_conceit = pool.submit(_run_or_load, "3/5 Conceit Specialist", conceit_out, _prompt_specialist_conceit, "specialist_conceit.schema.json")
        f_craft = pool.submit(_run_or_load, "4/5 Craft/Slop Specialist", craft_out, _prompt_specialist_craft, "specialist_craft.schema.json")
        f_pw = pool.submit(_run_or_load, "5/5 Pairwise Adjudicator", pw_out, _prompt_pairwise_verdicts, "pairwise_verdicts.schema.json")
        conceit_data, summary["steps"]["specialist_conceit"] = f_conceit.result()
        craft_data, summary["steps"]["specialist_craft"] = f_craft.result()
        pw_data, summary["steps"]["pairwise_verdicts"] = f_pw.result()

    # Combine into unified codex_blind_pilot.json
    conceit_map = {e["blind_id"]: e for e in conceit_data["evaluations"]}
    craft_map = {e["blind_id"]: e for e in craft_data["evaluations"]}
    combined_poems = []
    for p in blind_pack["poems"]:
        bid = p["blind_id"]
        c_row = conceit_map[bid]
        r_row = craft_map[bid]
        # Composite panel score (0-100): higher is better; ai_slop_risk is inverted (6 - risk).
        inv_slop = 6.0 - float(r_row["ai_slop_risk"])
        panel_0_5 = (
            0.22 * float(c_row["conceit_leap"])
            + 0.24 * float(c_row["surprise_density"])
            + 0.20 * float(c_row["human_vs_ai_authenticity"])
            + 0.14 * float(r_row["compression_rhythm"])
            + 0.10 * float(r_row["warmth_vitality"])
            + 0.10 * inv_slop
        )
        combined_poems.append({
            "blind_id": bid,
            "conceit_leap": c_row["conceit_leap"],
            "surprise_density": c_row["surprise_density"],
            "human_vs_ai_authenticity": c_row["human_vs_ai_authenticity"],
            "conceit_reason": c_row["one_line_reason"],
            "compression_rhythm": r_row["compression_rhythm"],
            "warmth_vitality": r_row["warmth_vitality"],
            "ai_slop_risk": r_row["ai_slop_risk"],
            "craft_reason": r_row["one_line_reason"],
            "codex_panel_score": round(panel_0_5 * 20.0, 2),
        })

    pilot = {
        "schema_version": "vfse-v2-codex-blind-pilot-v1",
        "model": "gpt-6.1-sol",
        "reasoning_effort": "high",
        "poems": combined_poems,
        "pairs": pw_data["verdicts"],
        "meta": summary,
    }
    (PANEL_DIR / "codex_blind_pilot.json").write_text(
        json.dumps(pilot, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Saved combined blind pilot to", PANEL_DIR / "codex_blind_pilot.json")
    return pilot


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()
    run_all(skip_existing=args.skip_existing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
