import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from experiments.vfse_v2_ga.codex_critic import CodexCriticClient
from experiments.vfse_v2_ga.config import load_config


class CodexCriticTransportTests(unittest.TestCase):
    def test_pure_inference_uses_empty_directory_and_reports_real_usage(self):
        observed = {}
        def run(cmd, **kwargs):
            observed.update(cmd=cmd, kwargs=kwargs)
            Path(cmd[cmd.index("-o") + 1]).write_text('{"result":"ok"}', encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0,
                json.dumps({"type": "turn.completed", "usage": {"input_tokens": 200, "output_tokens": 50}}), "")
        with patch("experiments.vfse_v2_ga.codex_critic.configured_model", return_value=("test-model", "high")), \
             patch("experiments.vfse_v2_ga.codex_critic.shutil.which", return_value="codex.exe"), \
             patch("experiments.vfse_v2_ga.codex_critic.subprocess.run", side_effect=run):
            result = CodexCriticClient().complete("system", '{"poem":"test"}')
        self.assertIn("features.shell_tool=false", observed["cmd"])
        self.assertIn("read-only", observed["cmd"])
        self.assertIn("--ignore-user-config", observed["cmd"])
        self.assertEqual(result["usage"]["total_tokens"], 250)
        self.assertEqual(json.loads(result["content"]), {"result": "ok"})

    def test_result_with_tool_execution_rejected(self):
        def run(cmd, **kwargs):
            Path(cmd[cmd.index("-o") + 1]).write_text("{}", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0,
                json.dumps({"type": "item.completed", "item": {"type": "command_execution"}}), "")
        with patch("experiments.vfse_v2_ga.codex_critic.configured_model", return_value=("test-model", "high")), \
             patch("experiments.vfse_v2_ga.codex_critic.shutil.which", return_value="codex.exe"), \
             patch("experiments.vfse_v2_ga.codex_critic.subprocess.run", side_effect=run):
            with self.assertRaisesRegex(RuntimeError, "纯推理"):
                CodexCriticClient().complete("system", "{}")

    def test_factory_shares_budget_without_sending_cli_model_to_deepseek(self):
        from experiments.reverse_prompt_engineering.llm import make_live_llms
        cfg = load_config(Path(__file__).resolve().parents[1] / "config_judge_v3.yaml")
        cfg["evaluation"]["judge_backend"] = "codex_cli"
        cfg["evaluation"]["judge_model"] = "gpt-6.2-sol"
        cfg["evaluation"]["judge_reasoning_effort"] = "medium"
        class FakeGeneration:
            model = "generation-model"
            mock = False
        class FakeJudge:
            model = "judge-model"
            mock = False
        with tempfile.TemporaryDirectory() as tmp, \
             patch("experiments.reverse_prompt_engineering.llm.DeepSeekClient", return_value=FakeGeneration()) as deepseek, \
             patch("experiments.vfse_v2_ga.codex_critic.CodexCriticClient", return_value=FakeJudge()):
            gen, judge, same = make_live_llms(cfg, Path(tmp), project_root=Path(tmp))
            self.assertFalse(same)
            self.assertIs(gen.budget, judge.budget)
            self.assertEqual(judge.model, "judge-model")
            deepseek.assert_called_once_with()

    def test_reasoning_profile_change_cannot_reuse_other_profiles_cache(self):
        from experiments.reverse_prompt_engineering.llm import LLM, LLMCache, JsonlLedger, Budget
        class Client:
            model = "test-model"
            mock = True
            def __init__(self, effort):
                self.cache_context = {"backend": "codex_cli", "model": self.model, "reasoning_effort": effort}
            def complete(self, *args, **kwargs):
                return dict(content=json.dumps(self.cache_context), usage={"prompt_tokens": 10, "completion_tokens": 10},
                            request_settings=self.cache_context)
        with tempfile.TemporaryDirectory() as tmp:
            cache = LLMCache(Path(tmp) / "cache.jsonl")
            ledger = JsonlLedger(Path(tmp) / "ledger.jsonl")
            budget = Budget(5, 10000)
            high = LLM(Client("high"), budget, cache, ledger)
            medium = LLM(Client("medium"), budget, cache, ledger)
            args = dict(purpose="test", system="system", user="user", max_tokens=100)
            high.call_text(**args)
            value, meta = medium.call_text(**args)
            self.assertFalse(meta["cache_hit"])
            self.assertEqual(json.loads(value)["reasoning_effort"], "medium")
            _, meta = medium.call_text(**args)
            self.assertTrue(meta["cache_hit"])
            self.assertEqual(budget.calls, 2)


if __name__ == "__main__":
    unittest.main()
