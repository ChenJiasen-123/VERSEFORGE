"""Thread-safe PowerShell console progress bar and stage reporter for VerseForge."""
from __future__ import annotations

import sys
import threading
from typing import TextIO


STAGE_LABELS = {
    "ga_matrix": "[1/5 诗歌遗传矩阵]",
    "planning": "[1/5 诗歌遗传矩阵]",
    "poem": "[1/5 诗歌定稿]",
    "audio": "[2/5 声音与时间轴]",
    "plan": "[3/5 动作表情编排]",
    "build": "[4/5 节目包编译校验]",
    "preview": "[5/5 3D展示台准备]",
    "execute": "[5/5 实机/仿真信号下发]",
    "upload": "[5/5 实机上传]",
    "check": "[5/5 实机预检]",
    "play": "[5/5 实机信号播放]",
}


def format_progress_bar(percent: int | float, width: int = 24) -> str:
    pct = max(0.0, min(100.0, float(percent)))
    filled = int(round(width * pct / 100.0))
    return "[" + ("#" * filled) + ("-" * (width - filled)) + f"] {pct:5.1f}%"


class ConsoleProgressReporter:
    """Renders real-time stage progress bars, GA matrix table, and signal telemetry."""

    def __init__(self, stream: TextIO | None = None, err_stream: TextIO | None = None):
        self._out = stream or sys.stdout
        self._err = err_stream or sys.stderr
        self._lock = threading.Lock()
        for s in (self._out, self._err):
            if hasattr(s, "reconfigure"):
                try:
                    s.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass

    def _write(self, line: str, *, err: bool = False) -> None:
        target = self._err if err else self._out
        with self._lock:
            target.write(line.rstrip("\n") + "\n")
            target.flush()

    def banner(self, title: str, lines: list[str] | None = None) -> None:
        self._write("=" * 68)
        self._write(f"VERSEFORGE | {title}")
        for row in lines or []:
            self._write(f"  {row}")
        self._write("=" * 68)

    def info(self, stage_key: str, message: str, *, percent: float | None = None) -> None:
        tag = STAGE_LABELS.get(stage_key, f"[{stage_key}]")
        if percent is not None:
            self._write(f"{tag} {format_progress_bar(percent)} | {message}")
        else:
            self._write(f"{tag} {message}")

    def on_ga_event(self, event: dict) -> None:
        kind = event.get("event")
        if kind == "ga_stage":
            self.info("ga_matrix", event.get("message", "处理中..."), percent=event.get("percent", 0))
        elif kind == "ga_brief":
            brief = event.get("brief") or {}
            topic = brief.get("topic") or ""
            genre = brief.get("genre") or ""
            total = event.get("total_candidates", 0)
            self.info(
                "ga_matrix",
                f"题目解析完成（体裁={genre}，主题={topic}），启动 {event.get('generations')}代 x {event.get('population_size')}候选 = {total} 首演化矩阵",
                percent=5,
            )
        elif kind == "ga_candidate":
            cand = event.get("candidate") or {}
            poem = cand.get("poem") or {}
            title = poem.get("title") or "无题"
            passed = "PASS" if cand.get("constraints_passed") else f"WARN({len(cand.get('hard_issues') or [])})"
            parents = ",".join(cand.get("parents") or []) or "ROOT"
            delta = cand.get("delta_fitness")
            delta_str = f" ({delta:+.1f})" if isinstance(delta, (int, float)) else ""
            msg = (
                f"G{event.get('generation')}/{event.get('total_generations')} "
                f"{cand.get('id')} [{cand.get('operator_label')}] "
                f"亲代={parents} | 《{title}》 | 适应度={cand.get('fitness')}{delta_str} | {passed}"
            )
            self.info("ga_matrix", msg, percent=event.get("percent", 0))
        elif kind == "ga_completed":
            self.info(
                "ga_matrix",
                f"遗传矩阵演化完成：共生成 {event.get('total_candidates')} 首候选，推荐最优 {event.get('recommended_id')}（等待用户选择）",
                percent=100,
            )

    def print_ga_matrix_summary(self, matrix: dict) -> None:
        rows = matrix.get("rows") or []
        rec_id = matrix.get("recommended_id")
        self._write("-" * 68)
        self._write(f"【多代遗传算法候选矩阵总览】矩阵ID={matrix.get('matrix_id')} | 推荐={rec_id}")
        for row in rows:
            gen = row.get("generation")
            self._write(f"  第 {gen} 代：")
            for cand in row.get("candidates") or []:
                star = "*推荐*" if cand.get("id") == rec_id else "      "
                poem = cand.get("poem") or {}
                passed = "通过" if cand.get("constraints_passed") else f"待核({len(cand.get('hard_issues') or [])})"
                parents = ",".join(cand.get("parents") or []) or "初始"
                preview_line = next((ln for ln in (poem.get("lines") or []) if str(ln).strip()), "")
                self._write(
                    f"    {star} {cand.get('id'):<7} [{cand.get('operator'):<9}] "
                    f"适应度={cand.get('fitness'):<5} [{passed}] 亲代={parents:<12} "
                    f"《{poem.get('title', '无题')}》 {preview_line[:24]}"
                )
        self._write("-" * 68)

    def on_pipeline_event(self, event: dict) -> None:
        stage = str(event.get("stage") or "")
        st_state = str(event.get("state") or "")
        detail = str(event.get("detail") or "")
        stage_pct = {
            "poem": 25,
            "audio": 45,
            "plan": 62,
            "build": 75,
            "preview": 82,
            "upload": 86,
            "check": 90,
            "play": 95,
            "execute": 100 if st_state == "done" else 92,
        }.get(stage, 50)
        if st_state == "running":
            stage_pct = max(10, stage_pct - 8)
        msg = f"{stage} -> {st_state}" + (f" ({detail})" if detail else "")
        self.info(stage, msg, percent=stage_pct)

    def on_telemetry_event(self, event: dict) -> None:
        ev = event.get("event")
        if ev == "started":
            self.info(
                "execute",
                f"信号下发已启动 | mode={event.get('mode')} transport={event.get('transport')} session={event.get('session_id')}",
                percent=85,
            )
        elif ev == "progress":
            dur = float(event.get("duration_s") or 0.0)
            elapsed = float(event.get("elapsed_s") or 0.0)
            counts = event.get("counts") or {}
            pct = 85 + (14.0 * min(1.0, elapsed / dur) if dur > 0 else 5.0)
            self.info(
                "execute",
                f"进度 {elapsed:.1f}/{dur:.1f}s | 本机音频={counts.get('audio_files', 0)} 音频块={counts.get('audio_chunks', 0)} 面部帧={counts.get('face', 0)} 上肢={counts.get('body', 0)}/{counts.get('body_frames', 0)}",
                percent=pct,
            )
        elif ev == "hal_feedback":
            self.info("execute", f"收到实机 HAL 回执 ({event.get('feedback_kind')}): {event.get('command') or ''}")
        elif ev == "finished":
            counts = event.get("counts") or {}
            self.info(
                "execute",
                f"信号下发结束 | status={event.get('status')} | 本机音频={counts.get('audio_files', 0)} 音频块={counts.get('audio_chunks', 0)} 面部帧={counts.get('face', 0)} 上肢={counts.get('body', 0)}",
                percent=100,
            )
        elif ev in ("failed", "connection_failed"):
            self._write(f"[ERROR] 信号下发异常：{event.get('error')}", err=True)

    def error_box(self, error_info: dict) -> None:
        self._write("!" * 68, err=True)
        self._write(f"VERSEFORGE 工作流异常退出 | 阶段：{error_info.get('stage')} | 退出码：{error_info.get('exit_code', 2)}", err=True)
        self._write(f"错误类型：{error_info.get('error_type')} | 摘要：{error_info.get('summary')}", err=True)
        for idx, tip in enumerate(error_info.get("suggestions") or [], 1):
            self._write(f"  建议 {idx}. {tip}", err=True)
        if error_info.get("report_path"):
            self._write(f"  错误报告：{error_info['report_path']}", err=True)
        self._write("!" * 68, err=True)
