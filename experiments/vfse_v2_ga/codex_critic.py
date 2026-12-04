"""Read-only JSON inference through the already authenticated local Codex CLI.

This is a judge transport, not a coding worker: it gets complete poem data on
stdin, runs with shell tools disabled in an empty directory, and returns JSON.
"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tomllib


def configured_model():
    path = Path.home() / ".codex/config.toml"
    config = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    model = config.get("model")
    if not isinstance(model, str) or not model:
        raise ValueError("Codex评委需要已有的明确模型配置")
    return model, config.get("model_reasoning_effort", "high")


class CodexCriticClient:
    mock = False

    def __init__(self, model=None, reasoning_effort=None):
        default_model, default_effort = configured_model()
        self.model = model or default_model
        self.reasoning_effort = reasoning_effort or default_effort
        self.cache_context = {"backend": "codex_cli", "model": self.model,
                              "reasoning_effort": self.reasoning_effort}
        self.executable = shutil.which("codex")
        if not self.executable:
            raise FileNotFoundError("未找到已有的Codex CLI")

    def complete(self, system, user, timeout=180, max_tokens=4096, thinking=None, temperature=None):
        guard = "只作诗歌评审。禁止调用工具、终端、文件读取、联网或启动其他代理。全部材料已给出。直接返回JSON。\n"
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="vfse-critic-") as tmp:
            output = Path(tmp) / "result.json"
            cmd = [self.executable, "exec", "--ignore-user-config", "-m", self.model,
                   "-c", f'model_reasoning_effort="{self.reasoning_effort}"',
                   "-c", "features.shell_tool=false", "-s", "read-only", "--ephemeral",
                   "--skip-git-repo-check", "-C", tmp, "--json", "-o", str(output), "-"]
            try:
                result = subprocess.run(cmd, input=guard + system + "\n\n" + user,
                                        text=True, encoding="utf-8", errors="replace",
                                        capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                def decode(value):
                    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else (value or "")
                diagnostics = Path(__file__).resolve().parent / "judge_v3_lab/client_errors"
                diagnostics.mkdir(exist_ok=True)
                key = hashlib.sha256((system + user + str(time.time_ns())).encode("utf-8")).hexdigest()[:20]
                record = dict(model=self.model, reasoning_effort=self.reasoning_effort, timeout=timeout,
                              stdout=decode(exc.stdout), stderr=decode(exc.stderr))
                path = diagnostics / f"timeout-{key}.json"
                path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
                raise RuntimeError(f"Codex评委超时，传输诊断已保存到 {path.name}") from None
            if result.returncode != 0 or not output.exists():
                raise RuntimeError(f"Codex评委调用失败(rc={result.returncode})：{result.stderr[-500:]}")
            usage = {}
            for line in result.stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "turn.completed":
                    usage = event.get("usage") or {}
                item = event.get("item") or {}
                if item.get("type") in ("command_execution", "mcp_tool_call", "web_search", "agent_message_tool_call"):
                    raise RuntimeError("评委违反纯推理约束，本次结果拒绝使用")
            content = output.read_text(encoding="utf-8").strip()
            return {"content": content,
                    "usage": {"prompt_tokens": usage.get("input_tokens", 0),
                              "completion_tokens": usage.get("output_tokens", 0),
                              "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0)},
                    "request_settings": {"backend": "codex_cli", "model": self.model,
                                         "reasoning_effort": self.reasoning_effort,
                                         "elapsed_seconds": round(time.monotonic() - started, 3),
                                         "cost": None, "cost_note": "使用已有登录，未提供可核算单次费用"}}


def critic_transport(llm, config):
    """Share the existing budget, cache and ledger with an independent model."""
    ev = config["evaluation"]
    if ev.get("critic_backend") != "codex_cli" or getattr(llm, "mock", True):
        return llm
    from experiments.reverse_prompt_engineering.llm import LLM
    client = CodexCriticClient(ev.get("critic_model"), ev.get("critic_reasoning_effort"))
    return LLM(client, llm.budget, llm.cache, llm.ledger,
               max_parse_retries=llm.max_parse_retries,
               request_timeout=ev.get("critic_timeout", 180), shared_lock=llm._lock)
