#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诗歌朗诵动作集 —— Agent 调用入口。

两种运行方式：
  1) 在宿主机运行：自动通过 docker exec 调用容器内的 runtime
  2) 在容器内运行：设置 POEM_IN_CONTAINER=1，直接调用本地 runtime

命令：
  python3 agent/poem_agent.py list
  python3 agent/poem_agent.py play --all
  python3 agent/poem_agent.py play --form 20
  python3 agent/poem_agent.py play --forms 1,2,3,10,11
  python3 agent/poem_agent.py status
  python3 agent/poem_agent.py stop
  python3 agent/poem_agent.py command --json '{"action":"play","forms":[1,2,3]}'

所有命令默认输出 JSON，便于 agent 直接解析。
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
MANIFEST = PKG / "manifest" / "actions.json"
VAR = PKG / "var"
LOGS = PKG / "logs"
STATE = VAR / "state.json"
CONTAINER = os.environ.get("POEM_CONTAINER", "nezhahal-nx")
INSIDE = os.environ.get("POEM_IN_CONTAINER", "0") == "1"
RUNTIME = "/tmp/poem_action/runtime/poem_body_head_gallery.py"
AUDIO_DIR = "/tmp/epic_tts"
ROS_DOMAIN_ID = "100"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save_state(data):
    VAR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE)


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def container_bash(script: str):
    """在容器内执行 bash 脚本；或容器内直接执行。"""
    if INSIDE:
        return subprocess.run(["bash", "-lc", script], text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return subprocess.run(["docker", "exec", CONTAINER, "bash", "-lc", script],
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def ros_prefix():
    return (
        "source /opt/ros/humble/setup.bash >/dev/null 2>&1; "
        "source /opt/nezhahal/install/setup.bash >/dev/null 2>&1; "
        f"export ROS_DOMAIN_ID={ROS_DOMAIN_ID}; "
    )


def summarize(manifest, details=False):
    forms = manifest["forms"]
    if details:
        return manifest
    return {
        "name": manifest["name"],
        "robot": manifest["robot"],
        "ros_domain_id": manifest["ros_domain_id"],
        "total_duration_sec": manifest["total_duration_sec"],
        "default_sequence": manifest["default_sequence"],
        "forms": [
            {
                "id": f["id"],
                "key": f["key"],
                "title": f["title"],
                "normal_name": f["normal_name"],
                "handler": f["handler"],
                "duration_sec": f["duration_sec"],
                "audio_file": f["audio_file"],
            }
            for f in forms
        ],
    }


def resolve_forms(args, manifest):
    by_id = {f["id"]: f for f in manifest["forms"]}
    if args.all:
        ids = list(manifest["default_sequence"])
    elif args.form:
        ids = [int(args.form)]
    elif args.forms:
        ids = [int(x) for x in args.forms.replace(" ", "").split(",") if x]
    else:
        ids = list(manifest["default_sequence"])
    ids = list(dict.fromkeys(ids))
    bad = [i for i in ids if i not in by_id]
    if bad:
        raise ValueError(f"未知招式编号: {bad}；可用 1-{len(by_id)}")
    return ids, by_id


def play(ids, manifest, dry_run=False):
    by_id = {f["id"]: f for f in manifest["forms"]}
    expected = sum(by_id[i]["duration_sec"] for i in ids)
    forms_str = ",".join(str(i) for i in ids)
    LOGS.mkdir(parents=True, exist_ok=True)
    log_path = LOGS / f"play_{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    state = {
        "status": "running",
        "forms": ids,
        "expected_duration_sec": expected,
        "started_at": now(),
        "finished_at": None,
        "log": str(log_path),
        "pid": None,
        "container": CONTAINER,
    }
    save_state(state)
    if dry_run:
        state.update(status="dry_run", finished_at=now())
        save_state(state)
        return state

    script = (
        ros_prefix()
        + f"mkdir -p {shlex.quote(AUDIO_DIR)}; "
        + f"python3 {shlex.quote(RUNTIME)} --forms {shlex.quote(forms_str)}"
    )
    t0 = time.monotonic()
    try:
        if INSIDE:
            proc = subprocess.Popen(["bash", "-lc", script], text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    preexec_fn=os.setsid)
        else:
            proc = subprocess.Popen(
                ["docker", "exec", CONTAINER, "bash", "-lc", script],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                preexec_fn=os.setsid)
        state["pid"] = proc.pid
        save_state(state)
        with open(log_path, "w", encoding="utf-8") as f:
            for line in proc.stdout:
                f.write(line)
                f.flush()
        rc = proc.wait()
        elapsed = time.monotonic() - t0
        state.update(
            status="completed" if rc == 0 else "failed",
            exit_code=rc,
            actual_duration_sec=round(elapsed, 2),
            finished_at=now(),
        )
    except Exception as exc:
        state.update(status="error", error=repr(exc), finished_at=now())
    save_state(state)
    return state


def stop():
    # 先杀运行中的演示，再把身体/头部复位
    container_bash(
        ros_prefix()
        + "pkill -f poem_body_head_gallery.py 2>/dev/null || true; "
        + f"python3 {shlex.quote('/tmp/poem_action/runtime/cleanup.py')} 2>/dev/null || true"
    )
    st = load_state()
    st.update(status="stopped", finished_at=now())
    save_state(st)
    return st


def status():
    st = load_state()
    if st.get("status") == "running" and st.get("pid"):
        try:
            os.kill(int(st["pid"]), 0)
            st["process_alive"] = True
        except Exception:
            st["process_alive"] = False
    return st


def command_from_json(obj):
    action = obj.get("action")
    if action == "list":
        return {"action": "list", "result": summarize(load_manifest(), bool(obj.get("details")))}
    if action == "play":
        manifest = load_manifest()
        ids = obj.get("forms") or manifest["default_sequence"]
        if obj.get("all"):
            ids = manifest["default_sequence"]
        ids = [int(x) for x in ids]
        return {"action": "play", "result": play(ids, manifest, bool(obj.get("dry_run")))}
    if action == "stop":
        return {"action": "stop", "result": stop()}
    if action == "status":
        return {"action": "status", "result": status()}
    raise ValueError(f"未知 action: {action}")


def main():
    ap = argparse.ArgumentParser(description="诗歌朗诵动作集 Agent CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list")
    p_list.add_argument("--details", action="store_true", help="输出完整 manifest")

    p_play = sub.add_parser("play")
    p_play.add_argument("--all", action="store_true", help="播放全部 1-22 式")
    p_play.add_argument("--form", type=int, help="只播放一个招式编号")
    p_play.add_argument("--forms", help="逗号分隔的招式编号，如 1,2,3,20")
    p_play.add_argument("--dry-run", action="store_true", help="只校验不执行")

    sub.add_parser("status")
    sub.add_parser("stop")

    p_cmd = sub.add_parser("command")
    p_cmd.add_argument("--json", required=True, help="JSON 命令字符串")
    p_cmd.add_argument("--file", help="从文件读取 JSON 命令")

    args = ap.parse_args()
    manifest = load_manifest()

    if args.cmd == "list":
        out = {"action": "list", "result": summarize(manifest, args.details)}
    elif args.cmd == "play":
        ids, _ = resolve_forms(args, manifest)
        out = {"action": "play", "result": play(ids, manifest, args.dry_run)}
    elif args.cmd == "status":
        out = {"action": "status", "result": status()}
    elif args.cmd == "stop":
        out = {"action": "stop", "result": stop()}
    elif args.cmd == "command":
        text = Path(args.file).read_text(encoding="utf-8") if args.file else args.json
        out = command_from_json(json.loads(text))
    else:
        out = {"error": "unknown command"}

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result", {}).get("status") != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
