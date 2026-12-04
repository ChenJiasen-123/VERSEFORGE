#!/usr/bin/env python3
"""最小 Agent 客户端示例：调用 CLI，解析 JSON。"""
import json
import subprocess
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
AGENT = PKG / "agent" / "poem_agent.py"


def call(*args, timeout=300):
    proc = subprocess.run(
        ["python3", str(AGENT), *args],
        text=True, capture_output=True, timeout=timeout,
    )
    return proc.returncode, json.loads(proc.stdout)


# 1. 查看动作表
rc, out = call("list")
print("forms:", len(out["result"]["forms"]))

# 2. 播放 1-3 式（阻塞，约 21 秒）
rc, out = call("play", "--forms", "1,2,3", timeout=120)
print("play:", out["result"]["status"], out["result"]["actual_duration_sec"])

# 3. 播放全部 22 式（阻塞，约 162 秒）
# rc, out = call("play", "--all", timeout=300)
