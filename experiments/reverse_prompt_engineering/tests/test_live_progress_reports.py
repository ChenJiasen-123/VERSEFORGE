import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.reverse_prompt_engineering.config import load_config
from experiments.reverse_prompt_engineering.run import run_experiment
from experiments.reverse_prompt_engineering.store import (
    _render_status_text,
    _write_run_progress,
    _write_run_status,
    refresh_run_status,
)

ROOT = Path(__file__).resolve().parents[3]
CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


class LiveProgressReportsTest(unittest.TestCase):
    def test_each_run_gets_its_own_progress_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "runs" / "run-a"
            second = Path(tmp) / "runs" / "run-b"
            first.mkdir(parents=True)
            second.mkdir(parents=True)

            _write_run_progress(first, "report-a")
            _write_run_progress(second, "report-b")

            self.assertTrue((first / "live_progress.md").read_text(encoding="utf-8").endswith("report-a\n"))
            self.assertTrue((second / "live_progress.md").read_text(encoding="utf-8").endswith("report-b\n"))
            self.assertIn("run-a", (first / "live_progress.md").read_text(encoding="utf-8"))
            self.assertIn("run-b", (second / "live_progress.md").read_text(encoding="utf-8"))

    def test_status_txt_renders_and_refreshes_per_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "live-demo-01"
            run_dir.mkdir(parents=True)
            (run_dir / "run.json").write_text(
                json.dumps({
                    "run_id": "live-demo-01",
                    "config": {
                        "population": {"size": 5, "generations": 50, "patience": 10},
                        "budget": {"max_api_calls": 1000, "max_total_tokens": 5000000},
                    },
                }),
                encoding="utf-8",
            )
            (run_dir / "ledger.jsonl").write_text(
                "\n".join([
                    json.dumps({"cache_hit": False, "total_tokens": 1200}),
                    json.dumps({"cache_hit": True, "total_tokens": 900}),
                    json.dumps({"cache_hit": False, "total_tokens": 2300}),
                ]) + "\n",
                encoding="utf-8",
            )
            state = {
                "run_id": "live-demo-01",
                "mode": "live",
                "is_mock": False,
                "status": "running",
                "generation": 2,
                "generation_model": "deepseek-flash",
                "judge_model": "deepseek-chat",
                "updated_at": "2026-11-30T02:18:00+00:00",
                "pending_generation": {"generation": 3, "children": [{"id": "g03-m00"}]},
                "population": [
                    {
                        "id": "g02-m01",
                        "origin": "mutation",
                        "prompt": "示例风格指令",
                        "eligible_rate": 0.6,
                        "eligible_style": 61.5,
                        "fitness": 58.2,
                        "evaluation_count": 8,
                    }
                ],
                "fitness_history": [
                    {
                        "generation": 2,
                        "leader_id": "g02-m01",
                        "eligible_rate": 0.6,
                        "eligible_style": 61.5,
                        "best": 58.2,
                        "stale_generations": 1,
                    }
                ],
            }
            (run_dir / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

            path = refresh_run_status(run_dir)
            self.assertEqual(path, run_dir / "status.txt")
            text = path.read_text(encoding="utf-8")
            self.assertIn("run_id: live-demo-01", text)
            self.assertIn("mode: live", text)
            self.assertIn("status: running", text)
            self.assertIn("第 3/50 代演化中（已完成子代 1/5 个）", text)
            self.assertIn("generation: 2 / 50 (stale: 1 / 10)", text)
            self.assertIn("api_calls: 2 / 1000 (cache_hits: 1)", text)
            self.assertIn("tokens: 3,500 / 5,000,000", text)
            self.assertIn("best_candidate: g02-m01", text)
            self.assertIn("[Leaderboard Top 5]", text)
            self.assertIn("[Recent Generations]", text)

            # Verify explicit failure renders Last Error block
            state["status"] = "failed"
            state["last_error"] = "RuntimeError: test failure"
            _write_run_status(run_dir, _render_status_text(run_dir, state))
            failed_text = (run_dir / "status.txt").read_text(encoding="utf-8")
            self.assertIn("status: failed", failed_text)
            self.assertIn("[Last Error]", failed_text)
            self.assertIn("RuntimeError: test failure", failed_text)

    def test_run_experiment_records_failed_status_txt_on_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(CONFIG)
            cfg["experiment"]["output_root"] = str(Path(tmp) / "runs")
            cfg["population"]["size"] = 2
            cfg["population"]["generations"] = 1
            with patch(
                "experiments.reverse_prompt_engineering.run.Optimizer.run",
                side_effect=RuntimeError("boom-during-init"),
            ):
                with self.assertRaises(RuntimeError):
                    run_experiment(cfg, "mock", project_root=ROOT, run_id="fail-case", authorized=False)
            status_path = Path(tmp) / "runs" / "fail-case" / "status.txt"
            self.assertTrue(status_path.exists())
            text = status_path.read_text(encoding="utf-8")
            self.assertIn("status: failed", text)
            self.assertIn("RuntimeError: boom-during-init", text)

    def test_root_report_links_both_runs_and_labels_old_snapshot(self):
        root = Path(__file__).resolve().parents[3]
        report = (root / "EAReport.md").read_text(encoding="utf-8")
        self.assertIn("runs/live-haizi-v5-emotion-01/live_progress.md", report)
        self.assertIn("runs/live-haizi-expand-v1-v5score-01/live_progress.md", report)
        self.assertIn("旧目录 `live-haizi-expand-v1-01`", report)
        self.assertIn("历史监控快照（非实时", report)


if __name__ == "__main__":
    unittest.main()
