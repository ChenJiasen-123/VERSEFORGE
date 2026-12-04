"""One-command non-blocking robot performance pipeline with real-time status.txt."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

from performance.live_pipeline import (
    DEFAULT_BODY_PROFILE,
    DEFAULT_ENV_FILE,
    run_live_pipeline,
)
from performance.robot_connection import (
    DEFAULT_LOCAL_SDK,
    DEFAULT_REMOTE_ROOT,
    DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
)
from verseforge_config import load_config


def main(argv=None):
    config = load_config()
    parser = argparse.ArgumentParser(
        description="端到端自动流水线（无交互卡顿）：诗稿 → 音频/时间轴 → API 编排(自动重试) → 打包预览 → 模拟或实机播放，并实时写入 status.txt"
    )
    parser.add_argument("--work-dir", type=Path, help="工作目录（保存 status.txt、诗稿、音频与报告）；传 --topic 时可省略，默认自动建 var/robot-live-<时间>")
    parser.add_argument("--topic", help="新主题：传入后自动从头创作新诗 → 合成朗诵音频 → API 编排 → 打包 → 模拟/实机播放")
    parser.add_argument("--max-lines", type=int, default=8, help="新诗句数（gushi 默认 8 句五言；modern 默认可用 12 等）")
    parser.add_argument("--extra-requirements", default="", help="创作附加要求（可选）")
    parser.add_argument("--aesthetic", action="store_true", help="现代诗/近体诗创作时启用审美审读修订")
    parser.add_argument("--poem", type=Path, help="已有诗稿 JSON；省略时默认读取 <work-dir>/creation/poem.json")
    parser.add_argument("--audio-dir", type=Path, help="已有或待生成的音频目录；省略时默认 <work-dir>/audio")
    parser.add_argument("--program-out", type=Path, help="节目包输出目录；默认 var/programs/<work-dir名>")
    parser.add_argument("--genre", default="gushi", help="体裁：gushi（默认五言古风）/ modern / qijue / wujue / wulv / qilv")
    parser.add_argument("--voice-engine", choices=["auto", "xiamu", "sapi"], default="auto",
                        help="语音引擎：auto（优先 upstream xiamu-poetry IndexTTS-2.5，未装模型时提示并回退本地 SAPI）/ xiamu / sapi")
    parser.add_argument("--transport", choices=["auto", "native", "gateway"], default="auto",
                        help="实机表情与上肢传输通道：auto（优先原生直发 /head_node/servo_command + /body_action）/ native / gateway")
    parser.add_argument("--sdk-root", type=Path, default=DEFAULT_LOCAL_SDK)
    parser.add_argument("--body-profile", type=Path, default=DEFAULT_BODY_PROFILE)
    parser.add_argument("--body-source", choices=["forms", "llm"], default=config["body_source"], help="动作来源：默认22式")
    parser.add_argument("--form-catalog", type=Path, default=Path(config["form_catalog"]) if config.get("form_catalog") else None,
                        help="真实22式动作包目录或 actions.json；省略时自动查找（不碰口型轨道）")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--model", help="编排模型；默认沿用 .env")
    parser.add_argument("--retries", type=int, default=2, help="编排超时或校验失败自动重试次数（默认 2，共 3 次）")
    parser.add_argument("--overwrite", action="store_true", help="强制重新编排并重建节目包")
    parser.add_argument("--mode", choices=["build-only", "simulate", "live"], default="simulate",
                        help="执行模式：build-only 仅打包；simulate 离线模拟；live 上传并实机播放")
    parser.add_argument("--host", help="实机模式必填：机器人最新 IP")
    parser.add_argument("--user", default="robot")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--identity", type=Path, help="SSH 私钥路径")
    parser.add_argument("--password-env", help="环境变量名（内存读取 SSH 密码，避免交互阻塞）")
    parser.add_argument("--password-stdin", action="store_true", help="从 stdin 读一行 SSH 密码")
    parser.add_argument("--remote-sdk", default=DEFAULT_REMOTE_SDK)
    parser.add_argument("--remote-root", default=DEFAULT_REMOTE_ROOT)
    parser.add_argument("--domain-id", type=int, default=100)
    parser.add_argument("--dds-profile", help="机器人端 DDS XML 绝对路径")
    parser.add_argument("--telemetry", type=Path, default=DEFAULT_TELEMETRY)
    parser.add_argument("--strict-hardware-review", action="store_true",
                        help="严格要求 reviewed_for_hardware=true；默认使用 ±0.05 中性安全包络直接放行")
    parser.add_argument("--fast", action="store_true", help="simulate 模式下快速完成")
    parser.add_argument("--dry-run-live", action="store_true", help="live 模式下仅生成零网络 SSH 执行计划")
    args = parser.parse_args(argv)
    if not args.work_dir:
        if not args.topic:
            parser.error("必须传入 --work-dir 或 --topic")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        args.work_dir = Path("var") / f"robot-live-{stamp}"

    status_path = args.work_dir.resolve() / "status.txt"
    print(f"实时状态文档：{status_path}", flush=True)
    try:
        result = run_live_pipeline(
            work_dir=args.work_dir,
            topic=args.topic,
            max_lines=args.max_lines,
            extra_requirements=args.extra_requirements,
            aesthetic=args.aesthetic,
            poem_path=args.poem,
            audio_dir=args.audio_dir,
            program_out=args.program_out,
            sdk_root=args.sdk_root,
            body_profile=args.body_profile,
            body_source=args.body_source,
            form_catalog=args.form_catalog,
            genre=args.genre,
            voice_engine=args.voice_engine,
            env_file=args.env_file,
            model=args.model,
            plan_retries=args.retries,
            overwrite=args.overwrite,
            mode=args.mode,
            transport=args.transport,
            host=args.host,
            user=args.user,
            port=args.port,
            identity=args.identity,
            password_env=args.password_env,
            password_stdin=args.password_stdin,
            remote_sdk=args.remote_sdk,
            remote_root=args.remote_root,
            domain_id=args.domain_id,
            dds_profile=args.dds_profile,
            telemetry=args.telemetry,
            allow_unreviewed_safe=not args.strict_hardware_review,
            fast_simulate=args.fast,
            dry_run_live=args.dry_run_live,
        )
        print(json.dumps({
            "status": result["status"],
            "status_file": result["status_file"],
            "program_dir": result["program_dir"],
            "preview_html": result["preview_html"],
            "execution_status": result["state"]["execution_status"],
        }, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print(json.dumps({"status": "interrupted", "status_file": str(status_path)}, ensure_ascii=False), file=sys.stderr)
        return 130
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc), "status_file": str(status_path)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
