"""Offline unit and end-to-end mock tests for experiments/vfse_v2_ga."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from poetry_agent.style.corpus import load_corpus
from experiments.vfse_v2_ga.audit_corpus import (
    auc,
    load_baseline_poems,
    resolve_baseline_root,
)
from experiments.vfse_v2_ga.config import DEFAULTS, load_config
from experiments.vfse_v2_ga.corpus import (
    DEFAULT_CORPUS_PATH,
    build_corpus_from_extract,
    load_selection,
    parse_extract,
)
from experiments.vfse_v2_ga.metrics import (
    FEATURE_SCHEMA,
    cross_topic_pattern_diagnostics,
    style_similarity,
)
from experiments.vfse_v2_ga.run import main as run_main
from experiments.vfse_v2_ga.validation import validate_prompt

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"
OPTIMAL_PROMPT_PATH = Path(__file__).resolve().parents[1] / "optimal_style_prompt.txt"


class CorpusTests(unittest.TestCase):
    def test_corpus_jsonl_split_counts_and_zero_overlap(self):
        rows, notices = load_corpus(DEFAULT_CORPUS_PATH)
        self.assertEqual(notices, [])
        self.assertEqual(len(rows), 36)

        train_rows = [r for r in rows if r["split"] == "train"]
        held_rows = [r for r in rows if r["split"] == "held_out"]
        self.assertEqual(len(train_rows), 24)
        self.assertEqual(len(held_rows), 12)

        train_ids = {r["poem_id"] for r in train_rows}
        held_ids = {r["poem_id"] for r in held_rows}
        self.assertEqual(train_ids & held_ids, set())

        train_hashes = {hashlib.sha256(r["text"].encode("utf-8")).hexdigest() for r in train_rows}
        held_hashes = {hashlib.sha256(r["text"].encode("utf-8")).hexdigest() for r in held_rows}
        self.assertEqual(train_hashes & held_hashes, set())

        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        self.assertEqual(len(sel["references"]), 15)
        self.assertEqual(len(sel["held_out"]), 12)
        self.assertEqual(
            {p["poem_id"] for p in sel["references"]} & {p["poem_id"] for p in sel["held_out"]},
            set(),
        )

    def test_parse_extract_and_deterministic_build_on_synthetic_extract(self):
        blocks = []
        for idx in range(1, 37):
            blocks.append(
                "\n".join([
                    "─" * 20,
                    f"第 {idx} 页　《测试诗{idx}》",
                    "─" * 20,
                    f"第{idx}只杯子是微小的星群",
                    f"在桌上亮着第{idx}种微光",
                    f"图片：p{idx:03d}.jpg",
                ])
            )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            extract_file = tmp_path / "extract.txt"
            out_jsonl = tmp_path / "corpus.jsonl"
            extract_file.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")

            parsed = parse_extract(extract_file)
            self.assertEqual(len(parsed), 36)
            built = build_corpus_from_extract(extract_file, out_jsonl, train_count=24)
            self.assertEqual(sum(1 for r in built if r["split"] == "train"), 24)
            self.assertEqual(sum(1 for r in built if r["split"] == "held_out"), 12)


class MetricSeparationTests(unittest.TestCase):
    def test_style_similarity_offline_auc_against_baselines(self):
        try:
            baseline_root = resolve_baseline_root()
        except FileNotFoundError as exc:
            self.skipTest(f"Baseline corpora unavailable: {exc}")

        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        ref_texts = [p["text"] for p in sel["references"]]

        pos_scores = [style_similarity(p["text"], ref_texts)["score"] for p in sel["held_out"]]
        neg_scores = []
        for poet in ("haizi", "beidao", "shuting"):
            for poem in load_baseline_poems(poet, baseline_root, split="train")[:20]:
                neg_scores.append(style_similarity(poem["text"], ref_texts)["score"])

        self.assertTrue(neg_scores)
        score_auc = auc(pos_scores, neg_scores)
        self.assertGreater(
            score_auc,
            0.90,
            f"Expected offline AUC > 0.90, got {score_auc:.4f}",
        )

    def test_v2_metrics_preserve_dark_setup_penalize_periods_and_cross_topic_clones(self):
        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        ref_texts = [p["text"] for p in sel["references"]]

        dark_setup_bright_landing = (
            "冷硬的剩饭在夜里熄灭\n"
            "没人回应\n"
            "窗口便亮起一粒柠檬\n"
            "是整间屋子的灯"
        )
        res_dark = style_similarity(dark_setup_bright_landing, ref_texts)
        self.assertEqual(res_dark["feature_schema"], FEATURE_SCHEMA)
        self.assertEqual(res_dark["anti_slop_flags"], [])
        self.assertEqual(res_dark["anti_slop_penalty"], 0.0)

        period_poem = "微光落在旧桌角。\n我把夜色折成一枚糖。"
        res_period = style_similarity(period_poem, ref_texts)
        self.assertTrue(
            any("prose_period_endings" in f for f in res_period["anti_slop_flags"]),
            res_period["anti_slop_flags"],
        )

        cliche_poems = [
            "电梯是一只竖立的信箱\n没人读得到彼此的正文",
            "旧书签是一句没读完的话\n把自己折回原处",
            "微波炉是一座关着门的短句\n吐出滚烫的断行",
            "积水是天空留下的半句反话\n句号碎了一半",
            "晚自习是吞下名字的喉咙\n留着半行字",
        ]
        ct = cross_topic_pattern_diagnostics(cliche_poems)
        self.assertGreater(ct["metapoetic_penalty"], 0.0)
        self.assertGreater(ct["copula_opening_penalty"], 0.0)
        self.assertGreater(ct["total_penalty"], 0.0)

        fresh_poems = [
            "铁盒里养着一窝数字\n开门放出一小口新鲜的我",
            "饭团在转盘上打坐\n叮一声化作软云",
            "一汪水洼折成纸船\n载着云朵自己漂走",
            "雨停的时候\n课桌长出几只耳朵",
        ]
        ct_fresh = cross_topic_pattern_diagnostics(fresh_poems)
        self.assertEqual(ct_fresh["total_penalty"], 0.0)
        self.assertEqual(ct_fresh["flags"], [])

    def test_v5_luminous_ending_monotony_and_seeds_validation(self):
        luminous_poems = [
            "铁门把风锁在外面\n走廊递给我一点光",
            "旧书签折了腰\n口袋里长出半粒星",
            "汤圆翻个身\n水面就亮起来",
            "水洼蹲在路边\n怀里抱着一小块暖",
            "晚自习停电的时候\n课桌悄悄坐直了身子",
        ]
        ct_lum = cross_topic_pattern_diagnostics(luminous_poems)
        self.assertGreater(ct_lum["luminous_ending_penalty"], 0.0)
        self.assertAlmostEqual(ct_lum["luminous_ending_rate"], 0.8)
        self.assertTrue(any("luminous_ending_monotony" in f for f in ct_lum["flags"]))

        balanced_poems = [
            "按钮按下去\n楼层自己矮了半寸",
            "纸片卡在昨天的折痕里\n不肯翻面",
            "门铃响了一半\n走廊突然亮起来",
            "风从门缝溜走\n把钥匙忘在桌面",
        ]
        ct_bal = cross_topic_pattern_diagnostics(balanced_poems)
        self.assertEqual(ct_bal["luminous_ending_penalty"], 0.0)

        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        for path_name in ("seeds_gen4_mutated.json", "seeds_gen4_wit.json", "seeds_gen5_progression.json", "seeds_gen6_dual.json", "seeds_gen7_substance.json"):
            seeds_path = Path(__file__).resolve().parents[1] / path_name
            seeds = json.loads(seeds_path.read_text(encoding="utf-8"))["candidates"]
            self.assertEqual(len(seeds), 4, path_name)
            for item in seeds:
                res = validate_prompt(
                    item["prompt"],
                    rules=dict(cfg["prompt_rules"]),
                    references=sel["references"],
                    target_name=cfg["corpus"]["target_name"],
                    target_aliases=cfg["corpus"]["target_aliases"],
                    min_chars=cfg["population"]["min_prompt_chars"],
                    max_chars=cfg["population"]["max_prompt_chars"],
                )
                self.assertTrue(res["ok"], f"{path_name}:{item['id']} failed: {res['errors']}")

    def test_v6_simile_mood_cliche_and_narrative_sprawl_diagnostics(self):
        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        refs = [p["text"] for p in sel["references"]]

        cliche_poem = (
            "手像一根安静的弦\n"
            "我在陌生人的余温里练习平衡\n"
            "夜像一件穿旧的外套\n"
            "被按成静音"
        )
        res = style_similarity(cliche_poem, refs)
        self.assertTrue(any("simile_crutch_overuse" in f for f in res["anti_slop_flags"]))
        self.assertTrue(any("literary_youth_mood_cliche" in f for f in res["anti_slop_flags"]))

        verbose_similes = [
            "夜晚像一口锅\n路灯站在街角\n像旧外套\n人群各自上升\n各自变轻\n没人多看一眼\n直到风吹过去",
            "椅子是木头做的\n像一只老狗\n蹲在门口等天黑\n叶子慢慢往下掉\n把院子铺成地图\n我也跟着蹲下来\n什么都没说",
            "杯子在桌子上\n像一个发呆的人\n装着昨天的温水\n窗外有雨滴滑落\n像没寄出的明信片\n我喝了一口\n咽下整个冬天",
            "钥匙插进锁孔\n像一句犹豫的话\n走廊有点暗\n鞋尖碰着门槛\n声音落在空气里\n我推开门\n房间刚刚醒来",
        ]
        ct = cross_topic_pattern_diagnostics(verbose_similes)
        self.assertGreater(ct["length_sprawl_penalty"], 0.0)
        self.assertGreater(ct["simile_topic_penalty"], 0.0)
        self.assertTrue(any("verbose_narrative_sprawl" in f for f in ct["flags"]))
        self.assertTrue(any("simile_cross_topic_overuse" in f for f in ct["flags"]))


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(CONFIG_PATH)
        self.sel = load_selection(self.cfg, ROOT)
        self.rules = dict(self.cfg["prompt_rules"])
        self.base_body = (
            "从日常器物或微小动作起跳，以轻盈直截的判断喻折算感受，句式简短明快。\n"
            "1. 多用行内逗号留出思维顿挫与语意反转，避免行末句号切分。\n"
            "2. 用浅白口语制造反常识跃迁，让词语或书写成为隐喻起点。\n"
            "3. 结尾在轻巧落差处果断收束，远离宏大悲壮口号与网络鸡汤套话。\n"
        )

    def _validate(self, prompt: str) -> dict:
        return validate_prompt(
            prompt,
            rules=self.rules,
            references=self.sel["references"],
            target_name=self.cfg["corpus"]["target_name"],
            target_aliases=self.cfg["corpus"]["target_aliases"],
            min_chars=self.cfg["population"]["min_prompt_chars"],
            max_chars=self.cfg["population"]["max_prompt_chars"],
        )

    def test_optimal_style_prompt_placeholder_is_valid(self):
        prompt = OPTIMAL_PROMPT_PATH.read_text(encoding="utf-8").strip()
        result = self._validate(prompt)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["errors"], [])

    def test_in_poem_reference_allowed_but_external_dependency_rejected(self):
        ok_res = self._validate(self.base_body + "4. 结尾回扣前文的动作形成轻微反差。")
        self.assertTrue(ok_res["ok"], ok_res["errors"])

        bad_ext = self._validate(self.base_body + "4. 参考前文的示例写法。")
        self.assertFalse(bad_ext["ok"])
        self.assertTrue(any("前文" in err for err in bad_ext["errors"]))

        for phrase in ("参考作品", "所给作品", "原作"):
            res = self._validate(self.base_body + f"4. 直接沿用{phrase}的写法。")
            self.assertFalse(res["ok"], phrase)

    def test_poet_name_signature_prop_and_hardcoded_quota_rejected(self):
        res_name = self._validate(self.base_body + f"4. 模仿{self.cfg['corpus']['target_name']}。")
        self.assertFalse(res_name["ok"])

        res_prop = self._validate(self.base_body + "4. 写出一杯透明的苏打。")
        self.assertFalse(res_prop["ok"])

        res_quota = self._validate(self.base_body + "4. 全诗共4行完成。")
        self.assertFalse(res_quota["ok"])

        ref_line = next(
            line.strip()
            for p in self.sel["references"]
            for line in p["text"].splitlines()
            if len(line.strip()) >= 8
        )
        res_copy = self._validate(self.base_body + f"4. 写入句子“{ref_line}”。")
        self.assertFalse(res_copy["ok"])


class EndToEndMockRunTests(unittest.TestCase):
    def test_mock_gen1_then_resume_gen2_stop_after_gen(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "runs"
            run_id = "vfse-v2-e2e-mock"

            rc1 = run_main([
                "--mode", "mock",
                "--generations", "1",
                "--population-size", "2",
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", run_id,
            ])
            self.assertEqual(rc1, 0)

            run_dir = out_root / run_id
            state1 = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state1["status"], "completed")
            self.assertEqual(state1["generation"], 1)
            self.assertTrue(state1["is_mock"])
            self.assertIsNotNone(state1.get("final_prompt"))
            self.assertTrue((run_dir / "final_prompt.txt").exists())
            self.assertTrue((run_dir / "report.md").exists())
            self.assertEqual(state1["benchmark"]["completed"], False)

            rc2 = run_main([
                "--mode", "mock",
                "--resume",
                "--run-id", run_id,
                "--generations", "2",
                "--population-size", "2",
                "--stop-after-gen", "2",
                "--skip-benchmark",
                "--output-root", str(out_root),
            ])
            self.assertEqual(rc2, 0)

            state2 = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state2["status"], "paused_after_gen")
            self.assertEqual(state2["generation"], 2)
            self.assertEqual(state2["stopped_after_gen"], 2)
            self.assertTrue((run_dir / "population" / "gen_002.json").exists())

    def test_mock_live_review_and_reevaluate_parents_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_root = tmp_path / "runs"
            review_md = tmp_path / "GEN2_REVIEW.md"
            run_id = "vfse-v2-reeval-mock"

            rc1 = run_main([
                "--mode", "mock",
                "--generations", "1",
                "--population-size", "2",
                "--stop-after-gen", "1",
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", run_id,
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc1, 0)
            self.assertTrue(review_md.exists())
            self.assertIn("paused_after_gen", review_md.read_text(encoding="utf-8"))

            rc2 = run_main([
                "--mode", "mock",
                "--resume",
                "--allow-metric-update",
                "--reevaluate-parents",
                "--run-id", run_id,
                "--generations", "2",
                "--population-size", "2",
                "--stop-after-gen", "2",
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc2, 0)
            run_dir = out_root / run_id
            events = (run_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("parents_reevaluated", events)
            review_text = review_md.read_text(encoding="utf-8")
            self.assertIn("VFSE-V2 演化实时进度与人工检验文档", review_text)
            self.assertIn("当前领先 Style Prompt", review_text)
            self.assertIn("实时生成样诗与逐首诊断", review_text)

    def test_gen4_topic_rotation_3layer_mutation_immigrant_and_pareto_niche(self):
        from experiments.vfse_v2_ga.optimizer import Optimizer

        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        opt = Optimizer(
            config=cfg, selection=sel, topics=cfg["topics"], llm=None, store=None,
        )
        t0 = [t["id"] for t in opt._active_topics_for_generation(0)]
        t1 = [t["id"] for t in opt._active_topics_for_generation(1)]
        t2 = [t["id"] for t in opt._active_topics_for_generation(2)]
        self.assertEqual(t0[:2], ["opt-01", "opt-02"])
        self.assertEqual(t1[:2], ["opt-01", "opt-02"])
        self.assertEqual(t2[:2], ["opt-01", "opt-02"])
        self.assertEqual(t0, ["opt-01", "opt-02", "opt-03", "opt-04", "opt-05"])
        self.assertEqual(len(set(t0) & set(t1)), 2)
        self.assertEqual(len(set(t1) & set(t2)), 2)
        test_ids = {t["id"] for t in cfg["topics"]["test"]}
        self.assertEqual(set(t0 + t1 + t2) & test_ids, set())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_root = tmp_path / "runs"
            review_md = tmp_path / "GEN4_REVIEW.md"
            seeds_path = Path(__file__).resolve().parents[1] / "seeds_gen4_mutated.json"
            run_id = "vfse-v2-gen4-mock"

            rc = run_main([
                "--mode", "mock",
                "--generations", "2",
                "--population-size", "4",
                "--seed-from", str(seeds_path),
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", run_id,
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc, 0)
            run_dir = out_root / run_id
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "completed")
            self.assertEqual(state["generation"], 2)

            origins = {c.get("origin") for c in state.get("all_children", [])}
            self.assertIn("mutation_dropout", origins)
            self.assertIn("mutation_reframe", origins)
            self.assertIn("immigrant", origins)
            self.assertIn("crossover", origins)

            gen1 = json.loads((run_dir / "population" / "gen_001.json").read_text(encoding="utf-8"))
            gen2 = json.loads((run_dir / "population" / "gen_002.json").read_text(encoding="utf-8"))
            self.assertNotEqual(gen1["active_topic_ids"], gen2["active_topic_ids"])
            self.assertTrue(all(s.get("behavioral_niche") for s in state["population"]))
            self.assertTrue(review_md.exists())
            self.assertIn("active_topic_ids", review_md.read_text(encoding="utf-8"))

    def test_v7_progression_features_and_expand_v1_mock_run(self):
        cfg = load_config(CONFIG_PATH)
        sel = load_selection(cfg, ROOT)
        refs = [p["text"] for p in sel["references"]]
        sim = style_similarity("橡皮只剩半块\n它去当一枚月亮\n把错字改成星星", refs)
        self.assertIn("mid_stanza_novelty", sim["band_components"])
        self.assertIn("core_motif_span", sim["band_components"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_root = tmp_path / "runs"
            review_md = tmp_path / "GEN5_REVIEW.md"
            seeds_path = Path(__file__).resolve().parents[1] / "seeds_gen5_progression.json"
            run_id = "vfse-v2-gen5-mock"

            rc = run_main([
                "--mode", "mock",
                "--generations", "1",
                "--population-size", "4",
                "--seed-from", str(seeds_path),
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", run_id,
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc, 0)
            run_dir = out_root / run_id
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "completed")
            best = state["population"][0]
            self.assertIsNotNone(best.get("progression_mean"))
            eval_rows = best["evaluation"]["evaluations"]
            self.assertEqual(eval_rows[0]["generation"]["expansion_mode"], "expand_v1")
            self.assertIn("world_scale", eval_rows[0]["generation"]["expansion_anchor"])
            ledger_rows = [json.loads(ln) for ln in (run_dir / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            expand_calls = [r for r in ledger_rows if r.get("purpose") == "vfse_v2_expand_scene"]
            # Shared topic expansion should be cached across candidates (hits > 0).
            self.assertTrue(any(r.get("cache_hit") for r in expand_calls))
            review_text = review_md.read_text(encoding="utf-8")
            self.assertIn("expand_v1", review_text)
            self.assertIn("progression=", review_text)

    def test_gen6_config_and_vfse_v2_expand_mock_e2e(self):
        cfg6_path = Path(__file__).resolve().parents[1] / "config_gen6.yaml"
        cfg6 = load_config(cfg6_path)
        self.assertEqual(cfg6["generation"]["expansion_mode"], "vfse_v2_expand")
        self.assertEqual(cfg6["evaluation"]["rubric_version"], "vfse-v2-poetry-zh-v6")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_root = tmp_path / "runs"
            review_md = tmp_path / "GEN6_REVIEW.md"
            seeds_path = Path(__file__).resolve().parents[1] / "seeds_gen6_dual.json"
            rc = run_main([
                "--config", str(cfg6_path),
                "--mode", "mock",
                "--generations", "1",
                "--population-size", "4",
                "--seed-from", str(seeds_path),
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", "vfse-v2-gen6-mock",
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc, 0)
            state = json.loads((out_root / "vfse-v2-gen6-mock" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "completed")
            eval_rows = state["population"][0]["evaluation"]["evaluations"]
            self.assertEqual(eval_rows[0]["generation"]["expansion_mode"], "vfse_v2_expand")
            self.assertIn("topic_route", eval_rows[0]["generation"]["expansion_anchor"])
            self.assertIn("vfse_v2_expand", review_md.read_text(encoding="utf-8"))

    def test_gen7_panel_v2_mock_e2e(self):
        cfg7_path = Path(__file__).resolve().parents[1] / "config_gen7.yaml"
        cfg7 = load_config(cfg7_path)
        self.assertEqual(cfg7["evaluation"]["judge_mode"], "panel_v2")
        self.assertEqual(cfg7["evaluation"]["feature_schema"], "vfse-v2-poetry-style-v8")
        ct_role = cross_topic_pattern_diagnostics([
            "半块橡皮办了提前退休手续",
            "新芽钻出来办入住免房租",
            "阴影充当本站最老候车员",
        ])
        self.assertGreater(ct_role["petty_roleplay_penalty"], 0.0)
        self.assertTrue(any("petty_roleplay_cliche" in f for f in ct_role["flags"]))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_root = tmp_path / "runs"
            review_md = tmp_path / "GEN7_REVIEW.md"
            seeds_path = Path(__file__).resolve().parents[1] / "seeds_gen7_substance.json"
            rc = run_main([
                "--config", str(cfg7_path),
                "--mode", "mock",
                "--generations", "1",
                "--population-size", "4",
                "--seed-from", str(seeds_path),
                "--skip-benchmark",
                "--output-root", str(out_root),
                "--run-id", "vfse-v2-gen7-mock",
                "--live-review-path", str(review_md),
            ])
            self.assertEqual(rc, 0)
            run_dir = out_root / "vfse-v2-gen7-mock"
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "completed")
            eval_rows = state["population"][0]["evaluation"]["evaluations"]
            dims = eval_rows[0]["judge"]["dimensions"]
            self.assertIn("original_macro_insight", dims)
            self.assertIn("audacious_vividness", dims)
            self.assertIn("anti_cliche_clarity", dims)
            ledger_rows = [json.loads(ln) for ln in (run_dir / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            purposes = {r.get("purpose") for r in ledger_rows}
            self.assertIn("vfse_v2_judge_substance", purposes)
            self.assertIn("vfse_v2_judge_craft", purposes)
            self.assertIn("insight=", review_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
