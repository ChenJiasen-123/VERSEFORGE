"""Connect/check/upload/play an existing program using a changeable robot IP."""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys

from performance.robot_connection import (
    DEFAULT_LOCAL_SDK, DEFAULT_REMOTE_ROOT, DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
    ParamikoRunner, RobotConnection, RobotDeployer, build_deployment, inspect_local_sdk,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description='输入机器人 IP，通过 SSH 与 HAL SDK 检查、上传和播放节目')
    parser.add_argument('command', choices=['check', 'upload', 'play', 'stop', 'simulate'])
    parser.add_argument('--host', help='最新机器人 IP 或主机名；省略时交互输入')
    parser.add_argument('--user', default='robot')
    parser.add_argument('--port', type=int, default=22)
    parser.add_argument('--identity', type=Path, help='SSH 私钥路径；不在配置中保存密码')
    parser.add_argument('--password-stdin', action='store_true', help='仅从标准输入读一行SSH密码，内存认证，不存文件或日志')
    parser.add_argument('--password-env', help='可选环境变量名（仅内存读取SSH密码，不落盘、不打印，避免交互卡顿）')
    parser.add_argument('--allow-unreviewed-safe', action='store_true',
                        help='允许未人工标注 calibrated 的配置在 ±0.05 中性安全包络内直接实机播放')
    parser.add_argument('--transport', choices=['auto', 'native', 'gateway'], default='auto',
                        help='实机动作与表情传输通道：auto（自动优先原生直发）/ native / gateway')
    parser.add_argument('--program', type=Path, help='run_program.py 导出的节目包目录')
    parser.add_argument('--local-sdk', type=Path, default=DEFAULT_LOCAL_SDK)
    parser.add_argument('--remote-sdk', default=DEFAULT_REMOTE_SDK)
    parser.add_argument('--remote-root', default=DEFAULT_REMOTE_ROOT)
    parser.add_argument('--domain-id', type=int, default=100)
    parser.add_argument('--dds-profile', help='机器人端可选 DDS XML 绝对路径')
    parser.add_argument('--dry-run', action='store_true', help='仅列出计划，不连接机器人')
    parser.add_argument('--telemetry', type=Path, default=DEFAULT_TELEMETRY, help='本地调试端实时JSONL日志')
    parser.add_argument('--fast', action='store_true', help='simulate快速完成；默认按节目真实时长发送模拟遥测')
    parser.add_argument('--stop-file', type=Path, help='simulate本地停止标记文件；不自动删除已有停止请求')
    args = parser.parse_args(argv)
    if args.command in ('upload', 'play', 'simulate') and not args.program:
        parser.error('upload / play / simulate 需要 --program 节目包目录')
    if args.command == 'simulate':
        from performance.robot_runtime import main as runtime_main
        options = ['play', '--program', str(args.program), '--dry-run', '--telemetry', str(args.telemetry)]
        if not args.fast:
            options.append('--realtime')
        if args.stop_file:
            options += ['--stop-file', str(args.stop_file)]
        return runtime_main(options)
    host = args.host
    if not host:
        if not sys.stdin.isatty():
            parser.error('非交互运行需要 --host')
        host = input('机器人最新 IP：').strip()
    password_runner = None
    try:
        config = RobotConnection(host, args.user, args.port,
            str(args.identity) if args.identity else None, args.remote_sdk,
            args.remote_root, args.domain_id, args.dds_profile)
        # Dry-run never reads credentials or opens an SSH connection.
        if not args.dry_run and (args.password_stdin or args.password_env):
            if args.password_env:
                password = os.environ.get(args.password_env, '')
                if not password:
                    raise ValueError(f'环境变量 {args.password_env} 未设置或为空')
            else:
                password = getpass.getpass('SSH password: ') if sys.stdin.isatty() else sys.stdin.readline().rstrip('\r\n')
            password_runner = ParamikoRunner(config, password)
            del password
        deployer = RobotDeployer(config, telemetry=args.telemetry,
            **({'run': password_runner, 'popen': password_runner.popen} if password_runner else {}))
        if args.command == 'stop':
            reports = [deployer.stop(dry_run=args.dry_run)]
        else:
            sdk = inspect_local_sdk(args.local_sdk)
            deployment = build_deployment(args.program)
            reports = [{'local_sdk': sdk}, deployer.upload(deployment, dry_run=args.dry_run)]
            if args.command in ('check', 'play'):
                reports.append(deployer.check(deployment, program=args.program is not None,
                                              dry_run=args.dry_run, transport=args.transport))
            if args.command == 'play':
                reports.append(deployer.play(deployment, dry_run=args.dry_run,
                                             allow_unreviewed_safe=args.allow_unreviewed_safe,
                                             transport=args.transport))
        print(json.dumps({'operation': args.command, 'host': host, 'dry_run': args.dry_run,
                          'steps': reports}, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'failed', 'operation': args.command,
                          'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    finally:
        if password_runner:
            password_runner.close()


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    raise SystemExit(main())
