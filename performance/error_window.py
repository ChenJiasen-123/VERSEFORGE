"""Workflow error-exit desktop display window & sanitized JSON error report."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ERROR_REPORT = REPO_ROOT / "var" / "logs" / "last_error.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def sanitize_error_text(text: str) -> str:
    """Scrub API keys, bearer tokens, and passwords before displaying or writing reports."""
    cleaned = str(text or "")
    for env_key in ("DEEPSEEK_API_KEY", "VF_ROBOT_SSH_PASSWORD", "SSH_PASSWORD"):
        val = os.environ.get(env_key, "")
        if val and len(val) >= 4:
            cleaned = cleaned.replace(val, "<REDACTED>")
    cleaned = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "sk-<REDACTED>", cleaned)
    cleaned = re.sub(r"(Bearer\s+)[A-Za-z0-9._-]+", r"\1<REDACTED>", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(password\s*[:=]\s*)([^\s,;'\"]+)", r"\1<REDACTED>", cleaned, flags=re.IGNORECASE)
    return cleaned


def build_error_suggestions(stage: str, message: str) -> list[str]:
    low = (message or "").lower()
    tips: list[str] = []
    if "deepseek_api_key" in low or "401" in low or "402" in low or "密钥" in message or "余额" in message:
        tips.append("检查项目根目录 .env 中的 DEEPSEEK_API_KEY 是否有效且余额充足；若仅需离线体验，可加 --mock 参数。")
    if "10013" in low or "port" in low or "address already in use" in low or "端口" in message:
        tips.append("端口可能被占用或受安全策略限制，可尝试更换 --studio-port / --preview-port。")
    if "ssh" in low or "paramiko" in low or "host" in low or "timeout" in low or "known_hosts" in low:
        tips.append("核对机器人当前局域网 IP（--host）、SSH 密码环境变量或私钥，并先执行 verseforge check --host <IP> 验证连通性。")
    if "audio" in low or "sapi" in low or "xiamu" in low or "wav" in low:
        tips.append("声音合成失败时，可切换 --voice-engine sapi 或 --voice-engine mock，或检查本机语音服务。")
    if "body" in low or "neck" in low or "velocity" in low or "offset > 0.05" in low:
        tips.append("身体动作超出安全包络或速度上限，请重试编排或使用未标定安全模式（去掉 --strict-hardware-review）。")
    if stage in ("ga_matrix", "poem", "planning") and not tips:
        tips.append("检查样题内容是否符合所选体裁，或先切换 --mock 测试完整工作流链路。")
    if not tips:
        tips.append("请查看下方详细错误日志与 var/logs/last_error.json，修复后重新运行 verseforge。")
    return tips


def build_error_info(
    *,
    stage: str,
    exc: BaseException | None = None,
    message: str = "",
    exit_code: int = 2,
    logs: list[str] | None = None,
    work_dir: Path | None = None,
) -> dict:
    raw_msg = message or (str(exc) if exc is not None else "未知错误")
    clean_msg = sanitize_error_text(raw_msg)
    err_type = type(exc).__name__ if exc is not None else "WorkflowError"
    trace_text = ""
    if exc is not None:
        trace_text = sanitize_error_text("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    clean_logs = [sanitize_error_text(line) for line in (logs or [])[-80:]]
    return {
        "schema": "vf-error-report-1",
        "timestamp_utc": _utc_now(),
        "timestamp_local": _local_now(),
        "stage": stage or "workflow",
        "exit_code": int(exit_code),
        "error_type": err_type,
        "summary": clean_msg,
        "suggestions": build_error_suggestions(stage, clean_msg),
        "traceback": trace_text,
        "logs": clean_logs,
        "work_dir": str(work_dir) if work_dir else None,
    }


def write_error_report(error_info: dict, work_dir: Path | None = None) -> Path:
    DEFAULT_ERROR_REPORT.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(error_info)
    payload["report_path"] = str(DEFAULT_ERROR_REPORT.resolve())
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp = DEFAULT_ERROR_REPORT.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(DEFAULT_ERROR_REPORT)
    if work_dir is not None:
        wd = Path(work_dir)
        wd.mkdir(parents=True, exist_ok=True)
        wd_report = wd / "error_report.json"
        wd_tmp = wd_report.with_suffix(".json.tmp")
        wd_tmp.write_text(text, encoding="utf-8")
        wd_tmp.replace(wd_report)
    error_info["report_path"] = payload["report_path"]
    return DEFAULT_ERROR_REPORT


def _render_tk_error_dialog(error_info: dict) -> bool:
    import tkinter as tk
    from tkinter import scrolledtext

    root = tk.Tk()
    root.title("VERSEFORGE 工作流异常退出")
    root.geometry("760x560")
    root.minsize(640, 440)
    root.configure(bg="#11161d")
    try:
        root.attributes("-topmost", True)
        root.after(450, lambda: root.attributes("-topmost", False))
    except Exception:
        pass

    header = tk.Frame(root, bg="#3b161b", padx=18, pady=14)
    header.pack(fill="x")
    tk.Label(
        header,
        text="VERSEFORGE 工作流错误退出",
        font=("Microsoft YaHei UI", 14, "bold"),
        fg="#ffd8dc",
        bg="#3b161b",
        anchor="w",
    ).pack(fill="x")
    tk.Label(
        header,
        text=f"失败阶段：{error_info.get('stage', 'unknown')}  |  退出码：{error_info.get('exit_code', 2)}  |  时间：{error_info.get('timestamp_local', '')}",
        font=("Microsoft YaHei UI", 10),
        fg="#f5a5ae",
        bg="#3b161b",
        anchor="w",
    ).pack(fill="x", pady=(4, 0))

    body = tk.Frame(root, bg="#11161d", padx=18, pady=14)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text=f"[{error_info.get('error_type', 'Error')}] {error_info.get('summary', '')}",
        font=("Microsoft YaHei UI", 11, "bold"),
        fg="#f3f6fa",
        bg="#11161d",
        justify="left",
        wraplength=710,
        anchor="w",
    ).pack(fill="x", pady=(0, 10))

    sug_frame = tk.Frame(body, bg="#19222d", padx=12, pady=10, highlightthickness=1, highlightbackground="#2d3b4e")
    sug_frame.pack(fill="x", pady=(0, 10))
    tk.Label(
        sug_frame,
        text="排查建议：",
        font=("Microsoft YaHei UI", 10, "bold"),
        fg="#7fd8be",
        bg="#19222d",
        anchor="w",
    ).pack(fill="x")
    for idx, tip in enumerate(error_info.get("suggestions") or [], 1):
        tk.Label(
            sug_frame,
            text=f"{idx}. {tip}",
            font=("Microsoft YaHei UI", 9),
            fg="#d7e1ec",
            bg="#19222d",
            justify="left",
            wraplength=690,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

    tk.Label(
        body,
        text=f"错误日志与堆栈（报告已保存：{error_info.get('report_path', '')}）",
        font=("Microsoft YaHei UI", 9),
        fg="#9fb0c4",
        bg="#11161d",
        anchor="w",
    ).pack(fill="x", pady=(0, 4))

    box = scrolledtext.ScrolledText(
        body,
        height=12,
        bg="#0c1015",
        fg="#d8e0ea",
        insertbackground="#ffffff",
        font=("Consolas", 9),
        relief="flat",
    )
    box.pack(fill="both", expand=True)
    details = []
    if error_info.get("logs"):
        details.append("=== 最近阶段日志 ===")
        details.extend(error_info["logs"])
    if error_info.get("traceback"):
        details.append("\n=== 异常堆栈 ===")
        details.append(error_info["traceback"])
    box.insert("1.0", "\n".join(details) or str(error_info.get("summary") or ""))
    box.configure(state="disabled")

    footer = tk.Frame(root, bg="#11161d", padx=18, pady=12)
    footer.pack(fill="x")

    def copy_report():
        root.clipboard_clear()
        root.clipboard_append(json.dumps(error_info, ensure_ascii=False, indent=2))
        status_lbl.configure(text="已复制完整错误报告到剪贴板")

    def open_log_dir():
        target = Path(error_info.get("report_path") or DEFAULT_ERROR_REPORT).parent
        if os.name == "nt" and hasattr(os, "startfile"):
            os.startfile(str(target))  # type: ignore[attr-defined]

    tk.Button(
        footer, text="复制错误报告", command=copy_report,
        bg="#233042", fg="#e6eef8", relief="flat", padx=12, pady=6,
    ).pack(side="left")
    tk.Button(
        footer, text="打开日志目录", command=open_log_dir,
        bg="#233042", fg="#e6eef8", relief="flat", padx=12, pady=6,
    ).pack(side="left", padx=(8, 0))
    status_lbl = tk.Label(footer, text="", font=("Microsoft YaHei UI", 9), fg="#7fd8be", bg="#11161d")
    status_lbl.pack(side="left", padx=12)
    tk.Button(
        footer, text="确认并退出", command=root.destroy,
        bg="#c83e4d", fg="#ffffff", font=("Microsoft YaHei UI", 10, "bold"), relief="flat", padx=16, pady=6,
    ).pack(side="right")

    root.mainloop()
    return True


def show_error_exit_window(
    error_info: dict,
    *,
    blocking: bool = True,
    allow_gui: bool = True,
    work_dir: Path | None = None,
) -> dict:
    """Persist sanitized error report and display the native error exit window."""
    report_path = write_error_report(error_info, work_dir=work_dir)
    if not allow_gui or os.environ.get("VF_NO_GUI") == "1":
        return {"shown": False, "reason": "gui_disabled", "report_path": str(report_path)}

    if not blocking:
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(
                [sys.executable, "-m", "performance.error_window", "--report", str(report_path)],
                cwd=str(REPO_ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return {"shown": True, "mode": "detached_subprocess", "report_path": str(report_path)}
        except Exception as exc:
            return {"shown": False, "reason": str(exc), "report_path": str(report_path)}

    try:
        shown = _render_tk_error_dialog(error_info)
        return {"shown": shown, "mode": "tk_blocking", "report_path": str(report_path)}
    except Exception as exc:
        return {"shown": False, "reason": str(exc), "report_path": str(report_path)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="显示 VERSEFORGE 工作流异常退出窗口")
    parser.add_argument("--report", type=Path, required=True, help="错误报告 JSON 文件路径")
    args = parser.parse_args(argv)
    data = json.loads(args.report.read_text(encoding="utf-8-sig"))
    _render_tk_error_dialog(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
