"""Author, compile, validate and preview programs; no robot connection here."""
import argparse
import json
from pathlib import Path
import sys

from performance.program import build_program, load_program, plan_project, write_preview


def main(argv=None):
    parser = argparse.ArgumentParser(description="以时间轴为核心的节目编译、校验与预览")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="复用已有音频、表情导演，编译上肢事件并打包")
    build.add_argument("--project", required=True, type=Path)
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--overwrite", action="store_true", help="目标目录非空时覆盖重建")
    plan = commands.add_parser("plan", help="调用本地配置的API编排节目，通过校验后打包")
    plan.add_argument("--project", required=True, type=Path)
    plan.add_argument("--out", required=True, type=Path, help="新的节目包目录")
    plan.add_argument("--plan-out", type=Path, help="编排输入输出记录；默认在节目包目录旁")
    plan.add_argument("--env-file", type=Path, default=Path(__file__).resolve().parent / ".env")
    plan.add_argument("--model", help="默认沿用本地.env的模型")
    plan.add_argument("--retries", type=int, default=0, help="编排超时或校验失败时的自动重试次数（0..4）")
    plan.add_argument("--overwrite", action="store_true", help="目标目录非空时覆盖重建")
    plan.add_argument("--live", action="store_true", required=True, help="明确执行付费API请求")
    for command in ("verify", "preview"):
        sub = commands.add_parser(command)
        sub.add_argument("--program", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            from poetry_agent.client import DeepSeekClient, load_env
            planning = args.plan_out or args.out.with_name(args.out.name + "-plan")
            package_path, planning_path = args.out.resolve(), planning.resolve()
            if not args.overwrite and args.out.exists() and any(args.out.iterdir()):
                raise ValueError("Output directory must be empty before a paid planning request")
            if planning_path.is_relative_to(package_path):
                raise ValueError("Planning records must be stored outside the sealed program directory")
            load_env(args.env_file)
            project = plan_project(args.project, DeepSeekClient(model=args.model), planning,
                                   max_attempts=1 + max(0, args.retries), overwrite=args.overwrite)
            program = build_program(project, args.out, overwrite=args.overwrite)
        elif args.command == "build":
            program = build_program(args.project, args.out, overwrite=args.overwrite)
        else:
            program = load_program(args.program)
        folder = Path(program["directory"])
        if args.command in ("build", "plan", "preview"):
            # Preview lives beside the sealed package: it is not an execution asset.
            preview = folder.with_name(folder.name + "-preview.html")
            write_preview(program, preview)
        else:
            preview = None
        print(json.dumps({"status": "verified", "program": str(folder), "title": program["title"],
            "duration_s": program["duration_s"], "face_frames": len(program["face"]["frames"]),
            "body_events": len(program["body"]["events"]), "preview": str(preview) if preview else None,
            "physical_robot_verified": False}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
