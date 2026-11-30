"""CLI entry for compiling & dry-running a VFEngine poem across Voice, Face, and Upper-Limb.

Examples:
  python run_performance.py --input runs/b742eef93dae4c54aea75e3ef9ed5fd9.json --out runs/stage-demo --dry-run
  python run_performance.py --input examples/recitation-demo.json --voice cosyvoice_config --out runs/stage-cosy
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from poetry_agent.client import DeepSeekClient, load_env
from performance import LLMChoreographer, RuleChoreographer, StagePipeline

ROOT = Path(__file__).resolve().parent


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser(
        description="VERSEFORGE 舞台展演总工作流：诗歌接入 -> 总编排 -> 声音 / 面部表情 / 上肢动作"
    )
    ap.add_argument("--input", type=Path, required=True, help="VFEngine 导出的诗稿 JSON 路径")
    ap.add_argument("--out", type=Path, required=True, help="舞台产物包输出目录")
    ap.add_argument("--genre", choices=["modern", "wujue", "qijue", "wulv", "qilv", "ci"], help="可选覆盖诗体")
    ap.add_argument("--choreographer", choices=["rule", "llm"], default="rule", help="编排器模式（默认离线 rule）")
    ap.add_argument("--voice", choices=["mock", "sapi_ssml", "cosyvoice_config"], default="mock", help="声音后端")
    ap.add_argument("--face", choices=["hal_32ch"], default="hal_32ch", help="面部表情后端")
    ap.add_argument("--upper-limb", choices=["humanoid_14dof"], default="humanoid_14dof", help="上肢动作后端")
    ap.add_argument("--env-file", type=Path, default=ROOT / ".env", help="使用 llm 编排器时的配置文件")
    ap.add_argument("--strict-upstream", action="store_true", help="要求上游诗稿状态已通过约束门禁")
    ap.add_argument("--dry-run", action="store_true", help="编译后执行三轨同步帧流模拟下发")
    args = ap.parse_args()

    if args.choreographer == "llm":
        load_env(args.env_file)
        choreo = LLMChoreographer(DeepSeekClient())
    else:
        choreo = RuleChoreographer()

    pipeline = StagePipeline(
        choreographer=choreo,
        voice_backend=args.voice,
        face_backend=args.face,
        upper_limb_backend=args.upper_limb,
    )
    bundle = pipeline.compile(
        args.input,
        args.out,
        genre_override=args.genre,
        allow_unverified=not args.strict_upstream,
    )

    summary = bundle.to_manifest()
    if args.dry_run:
        summary["dispatch"] = pipeline.dispatch(bundle, realtime=False)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if bundle.gate.passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
