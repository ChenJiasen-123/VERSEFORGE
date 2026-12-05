"""Unified PowerShell CLI entrypoint (`verseforge`) for VerseForge Workbench, GA matrix, 3D stage, and robot dispatch."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import threading

from performance.console_progress import ConsoleProgressReporter
from performance.error_window import build_error_info, show_error_exit_window
from performance.live_pipeline import DEFAULT_BODY_PROFILE, DEFAULT_ENV_FILE, run_live_pipeline
from performance.preview_server import make_preview_server
from performance.program import file_hash, load_program
from performance.robot_connection import (
    DEFAULT_LOCAL_SDK,
    DEFAULT_REMOTE_ROOT,
    DEFAULT_REMOTE_SDK,
    DEFAULT_TELEMETRY,
    ParamikoRunner,
    RobotConnection,
    RobotDeployer,
    build_deployment,
    inspect_local_sdk,
)
from performance.window_launcher import open_app_window, wait_for_http_health
from poetry_agent.client import load_env
from poetry_agent.ga_matrix import run_ga_poem_matrix
from verseforge_config import (
    ALLOWED_CONFIG_KEYS,
    DEFAULT_CONFIG_PATH,
    load_config,
    reset_config,
    update_config,
)
from performance.workbench_server import list_verified_programs, make_server as make_workbench_server
from web_server import make_server, MOUTH_PIPELINE_REVISION

ROOT = Path(__file__).resolve().parent
SUBCOMMANDS = {"studio", "workbench", "run", "play", "config", "check", "preview", "stop"}


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _add_studio_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--single", action="store_true", help="现代诗只生成一首，跳过 21 首候选面板")
    parser.add_argument("--studio-port", type=int, help="创作与排演控制台端口（默认读取配置 8765）")
    parser.add_argument("--database", type=Path, help="创作记录数据库（默认 var/studio.sqlite3）")
    parser.add_argument("--window-mode", choices=["app", "browser", "none"], help="打开独立窗口、浏览器或仅启动服务")
    parser.add_argument("--no-open", action="store_true", help="仅启动服务，不自动打开窗口")
    parser.add_argument("--no-error-window", action="store_true", help="出错时仅输出终端信息")
    parser.add_argument("--mock", action="store_true", help="控制台暂不支持；离线模拟请用 workbench --mock")


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--studio-port", type=int, help="工作台端口（默认读取配置 8765）")
    parser.add_argument("--preview-port", type=int, help="3D 展示台端口（默认读取配置 8766）")
    parser.add_argument("--window-mode", choices=["app", "browser", "none"], help="自动弹窗模式：app（独立窗口）/ browser / none")
    parser.add_argument("--no-open", action="store_true", help="启动后不自动弹出桌面窗口")
    parser.add_argument("--no-error-window", action="store_true", help="出错时不弹出图形化错误退出窗口")
    parser.add_argument("--mock", action="store_true", help="全链路离线模拟模式（不消耗 DeepSeek API 费用）")

    parser.add_argument("--genre", choices=["auto", "modern", "gushi", "wujue", "qijue", "wulv", "qilv", "ci"], help="默认体裁")
    parser.add_argument("--style-mode", choices=["rpe_v6", "vfse_v2", "rpe_v4", "standard"], help="现代诗风格引擎")
    parser.add_argument("--expansion-mode", choices=["expand_v1", "native_studio", "none"], help="前置扩写模式")
    parser.add_argument("--expansion-model", choices=["default", "deepseek-reasoner", "deepseek-chat", "deepseek-flash"], help="扩写转化模型")
    parser.add_argument("--auto-polish", action="store_true", help="启用最优候选独立审校打磨")
    parser.add_argument("--ga-generations", type=int, choices=range(1, 6), help="多代遗传算法代数（1-5）")
    parser.add_argument("--ga-population", type=int, choices=range(2, 7), help="每代遗传候选数（2-6）")

    parser.add_argument("--voice-engine", choices=["auto", "xiamu", "sapi", "mock"], help="语音合成引擎")
    parser.add_argument("--sdk-root", type=Path, help="本地 SDK 目录")
    parser.add_argument("--body-profile", type=Path, help="身体动作配置文件路径")
    parser.add_argument("--body-source", choices=["forms", "llm"], help="动作来源：默认22式；llm 为自由编排")
    parser.add_argument("--form-catalog", type=Path, help="22 式动作包目录或 manifest/actions.json（不碰口型轨道）")

    parser.add_argument("--robot-mode", choices=["live", "simulate", "build-only"], help="节目执行模式")
    parser.add_argument("--transport", choices=["auto", "native", "gateway"], help="机器人 ROS2 控制通道")
    parser.add_argument("--host", help="实机模式机器人 IP")
    parser.add_argument("--user", help="SSH 用户名（默认 robot）")
    parser.add_argument("--port", type=int, help="SSH 端口（默认 22）")
    parser.add_argument("--identity", type=Path, help="SSH 私钥路径")
    parser.add_argument("--password-env", help="读取 SSH 密码的环境变量名")
    parser.add_argument("--remote-sdk", help="机器人端 SDK 路径")
    parser.add_argument("--remote-root", help="机器人端节目部署根目录")
    parser.add_argument("--domain-id", type=int, help="ROS_DOMAIN_ID（0-232）")
    parser.add_argument("--dds-profile", help="机器人端 DDS XML 路径")
    parser.add_argument("--strict-hardware-review", action="store_true", help="严格要求硬件复核通过才允许实机播放")
    parser.add_argument("--fast", action="store_true", help="simulate 模式快速完成")


def _merged_config(args: argparse.Namespace) -> dict:
    cfg = load_config()
    mapping = {
        "studio_port": "studio_port",
        "preview_port": "preview_port",
        "window_mode": "window_mode",
        "genre": "genre",
        "style_mode": "style_mode",
        "expansion_mode": "expansion_mode",
        "expansion_model": "expansion_model",
        "ga_generations": "ga_generations",
        "ga_population": "ga_population",
        "voice_engine": "voice_engine",
        "body_source": "body_source",
        "robot_mode": "robot_mode",
        "transport": "transport",
        "host": "host",
        "user": "user",
        "port": "port",
        "remote_sdk": "remote_sdk",
        "remote_root": "remote_root",
        "domain_id": "domain_id",
        "dds_profile": "dds_profile",
    }
    for arg_name, cfg_key in mapping.items():
        val = getattr(args, arg_name, None)
        if val is not None:
            cfg[cfg_key] = val
    for path_key in ("sdk_root", "body_profile", "identity", "form_catalog"):
        val = getattr(args, path_key, None)
        if val is not None:
            cfg[path_key] = str(val)
    if getattr(args, "password_env", None) is not None:
        cfg["password_env"] = args.password_env
    if getattr(args, "auto_polish", False):
        cfg["auto_polish"] = True
    if getattr(args, "strict_hardware_review", False):
        cfg["strict_hardware_review"] = True
    if getattr(args, "fast", False):
        cfg["fast_simulate"] = True
    if getattr(args, "no_open", False):
        cfg["auto_open"] = False
    if getattr(args, "no_error_window", False):
        cfg["error_window"] = False
    return cfg


def _resolve_program_target(spec: str, programs_root: Path) -> Path:
    p = Path(spec)
    if (p / "program_manifest.json").is_file():
        return p.resolve()
    direct_sub = (programs_root / spec).resolve()
    if (direct_sub / "program_manifest.json").is_file():
        return direct_sub
    for row in list_verified_programs(programs_root):
        if row["id"] == spec or row["id"].startswith(spec) or row["directory_name"] == spec:
            return Path(row["directory"])
    raise FileNotFoundError(f"未找到可复用的已校验节目包：{spec}")


def _start_preview_server(default_program: Path, port: int, programs_root: Path, runtime_root: Path):
    bind_port = port if (port > 0 and _port_free(port)) else 0
    try:
        server = make_preview_server(
            default_program,
            bind_port,
            programs_root=programs_root,
            runtime_root=runtime_root,
        )
    except OSError:
        server = make_preview_server(
            default_program,
            0,
            programs_root=programs_root,
            runtime_root=runtime_root,
        )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _cmd_studio(args: argparse.Namespace, cfg: dict, console: ConsoleProgressReporter) -> int:
    if args.mock:
        raise ValueError("控制台暂不支持 --mock；离线模拟请使用 verseforge workbench --mock")
    load_env(DEFAULT_ENV_FILE)
    if not os.environ.get("DEEPSEEK_API_KEY"):
        load_env(ROOT.parent / "poetry-agent" / ".env")
    requested_port=int(cfg["studio_port"])
    studio_query='?single=1' if getattr(args,'single',False) else ''
    bind_port=requested_port
    cache_path=ROOT/'var/console-server.json'
    from urllib.request import urlopen
    from performance.cangwu_audio import enabled as cangwu_enabled
    backend = 'cangwu-xiamu-e1' if cangwu_enabled() else None
    try:
        cached=json.loads(cache_path.read_text(encoding='utf-8'))
    except Exception:
        cached={}
    ports=[requested_port]
    cp=cached.get('port')
    if type(cp) is int and 1<=cp<=65535 and cp!=requested_port:
        ports.insert(0,cp)
    if not args.database:
        for candidate_port in ports:
            if not candidate_port: continue
            try:
                with urlopen(f'http://127.0.0.1:{candidate_port}/health',timeout=2) as response:
                    existing=json.load(response)
            except Exception:
                continue
            if existing.get('console_protocol')!='gen08-showcase-2': continue
            if backend and existing.get('audio_backend')!=backend: continue
            if existing.get('mouth_pipeline_revision')!=MOUTH_PIPELINE_REVISION: continue
            url=f'http://127.0.0.1:{candidate_port}/'+studio_query
            description='控制台已运行（苍梧 · 夏木 E1）：' if backend else '控制台已运行：'
            console.info('studio',description+url)
            if cfg.get('auto_open',True) and cfg.get('window_mode')!='none' and os.environ.get('VF_NO_GUI')!='1':
                open_app_window(url,title='VERSEFORGE · 创作与排演控制台',window_mode=cfg.get('window_mode','app'))
            return 0
    if not _port_free(requested_port):
        bind_port=0
        console.info('studio','原端口已有其他或旧版服务，新控制台将使用空闲端口。')
    server = make_server(bind_port, database=args.database)
    if not args.database:
        cache_path.write_text(json.dumps({'port':server.server_port,'pid':os.getpid()}),encoding='utf-8')
    url = f"http://127.0.0.1:{server.server_port}/"+studio_query
    allow_gui = bool(cfg.get("auto_open", True)) and os.environ.get("VF_NO_GUI") != "1"
    console.banner("Gen08 创作与排演控制台已启动", [url, "现代诗七代各三首；古诗按双席意见自动修订至三首接受。按 Ctrl+C 停止服务。"])
    try:
        if allow_gui and cfg.get("window_mode") != "none":
            open_app_window(url, title="VERSEFORGE · 创作与排演控制台", window_mode=cfg.get("window_mode", "app"))
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
        server.studio.close()
    return 0


def _cmd_workbench(args: argparse.Namespace, cfg: dict, console: ConsoleProgressReporter) -> int:
    load_env(DEFAULT_ENV_FILE)
    allow_gui = bool(cfg.get("auto_open", True)) and not getattr(args, "no_open", False) and os.environ.get("VF_NO_GUI") != "1"
    window_mode = "none" if not allow_gui else cfg.get("window_mode", "app")
    error_win = bool(cfg.get("error_window", True)) and not getattr(args, "no_error_window", False)

    studio_port = int(cfg["studio_port"])
    bind_studio_port = studio_port if (studio_port > 0 and _port_free(studio_port)) else 0
    server = make_workbench_server(
        bind_studio_port,
        database=ROOT / "var" / "workbench.sqlite3",
        config=cfg,
        mock_mode=bool(getattr(args, "mock", False)),
        allow_gui=not getattr(args, "no_error_window", False) and os.environ.get("VF_NO_GUI") != "1",
        window_mode=window_mode if allow_gui else "none",
        error_window=error_win,
        preview_port=int(cfg["preview_port"]),
        console=console,
    )
    studio_url = f"http://127.0.0.1:{server.server_port}/"
    preview_url = server.studio.ensure_preview_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        wait_for_http_health(studio_url, timeout_s=10.0)
        wait_for_http_health(preview_url, timeout_s=10.0)
        console.banner(
            "工作台与 3D 展示台已启动",
            [
                f"创作工作台：{studio_url}",
                f"3D 展示台：{preview_url}",
                f"默认模式：{'离线 Mock' if getattr(args, 'mock', False) else '真实 API'} | 执行={cfg['robot_mode']} | 复用优先=开启",
                "按 Ctrl+C 可安全停止本地服务。",
            ],
        )
        if allow_gui:
            opened = open_app_window(studio_url, title="VERSEFORGE · 创作工作台", window_mode=window_mode)
            console.info("studio", f"已自动弹出创作工作台窗口 ({opened.get('method', opened.get('reason'))})")
        thread.join()
        return 0
    except KeyboardInterrupt:
        console.info("studio", "收到中断信号，正在关闭本地服务...")
        return 0
    finally:
        server.studio.close_preview_server()
        server.shutdown()
        server.server_close()
        server.studio.pool.shutdown(wait=False, cancel_futures=True)


def _cmd_run(args: argparse.Namespace, cfg: dict, console: ConsoleProgressReporter) -> int:
    load_env(DEFAULT_ENV_FILE)
    allow_gui = bool(cfg.get("auto_open", True)) and not getattr(args, "no_open", False) and os.environ.get("VF_NO_GUI") != "1"
    window_mode = "none" if not allow_gui else cfg.get("window_mode", "app")
    programs_root = ROOT / "var" / "programs"
    runtime_root = ROOT / "var" / "runtime"
    use_mock = bool(getattr(args, "mock", False))

    console.banner(
        "端到端工作流（命令行直通）",
        [
            f"主题：{args.topic} | 体裁：{cfg['genre']} | 风格：{cfg['style_mode']}",
            f"遗传矩阵：{cfg['ga_generations']} 代 x {cfg['ga_population']} 候选 | 复用优先：{'关闭(强制重建)' if args.overwrite else '开启'}",
        ],
    )

    # Step 1: Multi-generation GA candidate poetry matrix
    matrix = run_ga_poem_matrix(
        args.topic,
        genre=cfg["genre"],
        style_mode=cfg["style_mode"],
        expansion_mode=cfg["expansion_mode"],
        expansion_model=cfg["expansion_model"],
        auto_polish=bool(cfg.get("auto_polish", False)),
        preference=args.preference or "",
        generations=int(cfg["ga_generations"]),
        population_size=int(cfg["ga_population"]),
        mock=use_mock,
        progress_cb=console.on_ga_event,
    )
    console.print_ga_matrix_summary(matrix)

    selected_id = args.select_candidate or matrix["recommended_id"]
    if not args.auto_select and not args.select_candidate and sys.stdin.isatty():
        choice = input(f"请输入要选用的候选编号（直接回车选用推荐 {matrix['recommended_id']}）：").strip()
        if choice:
            selected_id = choice
    chosen = matrix["candidates_by_id"].get(selected_id)
    if not chosen:
        raise ValueError(f"无效的候选编号：{selected_id}（可选：{', '.join(matrix['candidates_by_id'])}）")
    console.info("poem", f"已选定候选 {chosen['id']}：《{chosen['poem']['title']}》", percent=20)

    # Ensure 3D display stage server
    preview_server = _start_preview_server(
        programs_root / "jianggan-native-v1",
        int(cfg["preview_port"]),
        programs_root,
        runtime_root,
    )
    preview_base = f"http://127.0.0.1:{preview_server.server_port}/"

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    work_dir = Path(args.work_dir).resolve() if args.work_dir else (ROOT / "var" / f"cli-run-{stamp}").resolve()
    creation_dir = work_dir / "creation"
    creation_dir.mkdir(parents=True, exist_ok=True)
    poem_file = creation_dir / "poem.json"
    poem_file.write_text(
        json.dumps({"poem": chosen["poem"], "title": chosen["poem"]["title"], "lines": chosen["poem"]["lines"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    opened_info = {}

    def on_ready(info: dict) -> None:
        preview_server.catalog.refresh()
        mode_q = "robot" if cfg["robot_mode"] in ("live", "simulate") else "local"
        url = f"{preview_base}?id={info['program_id']}&mode={mode_q}"
        opened = open_app_window(url, title=f"VERSEFORGE · {info.get('title', '3D展示台')}", window_mode=window_mode)
        opened_info["url"] = url
        opened_info["opened"] = opened
        console.info("preview", f"已自动弹出 3D 展示台：{url} ({opened.get('method', opened.get('reason'))})", percent=84)

    voice_engine = cfg["voice_engine"]
    if use_mock and voice_engine == "auto":
        voice_engine = "mock"

    try:
        res = run_live_pipeline(
            work_dir=work_dir,
            poem_path=poem_file,
            program_out=programs_root / work_dir.name,
            sdk_root=Path(cfg["sdk_root"]),
            body_profile=Path(cfg["body_profile"]),
            body_source=cfg["body_source"],
            form_catalog=Path(cfg["form_catalog"]) if cfg.get("form_catalog") else None,
            genre=matrix["genre"],
            voice_engine=voice_engine,
            env_file=DEFAULT_ENV_FILE,
            overwrite=bool(args.overwrite),
            mode=cfg["robot_mode"],
            transport=cfg["transport"],
            host=(cfg.get("host") or "").strip() or None,
            user=cfg.get("user", "robot"),
            port=int(cfg.get("port", 22)),
            identity=Path(cfg["identity"]) if cfg.get("identity") else None,
            password_env=(cfg.get("password_env") or "").strip() or None,
            remote_sdk=cfg.get("remote_sdk", DEFAULT_REMOTE_SDK),
            remote_root=cfg.get("remote_root", DEFAULT_REMOTE_ROOT),
            domain_id=int(cfg.get("domain_id", 100)),
            dds_profile=(cfg.get("dds_profile") or "").strip() or None,
            telemetry=runtime_root / "telemetry.jsonl",
            allow_unreviewed_safe=not bool(cfg.get("strict_hardware_review", False)),
            fast_simulate=bool(cfg.get("fast_simulate", False)),
            progress_cb=console.on_pipeline_event,
            on_program_ready=on_ready,
            on_telemetry_event=console.on_telemetry_event,
            mock_choreography=use_mock,
            programs_root=programs_root,
        )
        print(
            json.dumps(
                {
                    "status": res["status"],
                    "matrix_id": matrix["matrix_id"],
                    "selected_candidate": chosen["id"],
                    "reused_program": res.get("reused_program"),
                    "program_dir": res["program_dir"],
                    "program_id": res["program_id"],
                    "preview_url": opened_info.get("url"),
                    "signal_verification": res.get("signal_verification"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        return 0
    finally:
        preview_server.shutdown()
        preview_server.server_close()


def _cmd_play(args: argparse.Namespace, cfg: dict, console: ConsoleProgressReporter) -> int:
    programs_root = ROOT / "var" / "programs"
    runtime_root = ROOT / "var" / "runtime"
    pkg_dir = _resolve_program_target(args.program, programs_root)
    loaded = load_program(pkg_dir)
    allow_gui = bool(cfg.get("auto_open", True)) and not getattr(args, "no_open", False) and os.environ.get("VF_NO_GUI") != "1"
    window_mode = "none" if not allow_gui else cfg.get("window_mode", "app")

    console.banner(
        "已有节目包 · 免编译直接展演与信号下发",
        [
            f"节目包：{pkg_dir.name} ({loaded['title']})",
            f"执行模式：{cfg['robot_mode']} | 控制通道：{cfg['transport']}",
        ],
    )

    preview_server = _start_preview_server(
        pkg_dir,
        int(cfg["preview_port"]),
        programs_root,
        runtime_root,
    )
    preview_base = f"http://127.0.0.1:{preview_server.server_port}/"
    opened_info = {}

    def on_ready(info: dict) -> None:
        preview_server.catalog.refresh()
        mode_q = "robot" if cfg["robot_mode"] in ("live", "simulate") else "local"
        url = f"{preview_base}?id={info['program_id']}&mode={mode_q}"
        opened = open_app_window(url, title=f"VERSEFORGE · {info.get('title', '3D展示台')}", window_mode=window_mode)
        opened_info["url"] = url
        console.info("preview", f"已自动弹出 3D 展示台：{url} ({opened.get('method', opened.get('reason'))})", percent=84)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    work_dir = (ROOT / "var" / f"cli-play-{stamp}").resolve()
    try:
        res = run_live_pipeline(
            work_dir=work_dir,
            existing_program_dir=pkg_dir,
            mode=cfg["robot_mode"],
            transport=cfg["transport"],
            host=(cfg.get("host") or "").strip() or None,
            user=cfg.get("user", "robot"),
            port=int(cfg.get("port", 22)),
            identity=Path(cfg["identity"]) if cfg.get("identity") else None,
            password_env=(cfg.get("password_env") or "").strip() or None,
            remote_sdk=cfg.get("remote_sdk", DEFAULT_REMOTE_SDK),
            remote_root=cfg.get("remote_root", DEFAULT_REMOTE_ROOT),
            domain_id=int(cfg.get("domain_id", 100)),
            dds_profile=(cfg.get("dds_profile") or "").strip() or None,
            telemetry=runtime_root / "telemetry.jsonl",
            allow_unreviewed_safe=not bool(cfg.get("strict_hardware_review", False)),
            fast_simulate=bool(cfg.get("fast_simulate", False)),
            progress_cb=console.on_pipeline_event,
            on_program_ready=on_ready,
            on_telemetry_event=console.on_telemetry_event,
            programs_root=programs_root,
        )
        print(
            json.dumps(
                {
                    "status": res["status"],
                    "reused_program": True,
                    "program_dir": res["program_dir"],
                    "program_id": res["program_id"],
                    "preview_url": opened_info.get("url"),
                    "signal_verification": res.get("signal_verification"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        return 0
    finally:
        preview_server.shutdown()
        preview_server.server_close()


def _cmd_config(args: argparse.Namespace) -> int:
    if args.reset:
        cfg = reset_config()
        print(json.dumps({"status": "reset", "path": str(DEFAULT_CONFIG_PATH), "config": cfg}, ensure_ascii=False, indent=2))
        return 0
    if args.set:
        cfg = update_config(args.set)
        print(json.dumps({"status": "updated", "path": str(DEFAULT_CONFIG_PATH), "config": cfg}, ensure_ascii=False, indent=2))
        return 0
    cfg = load_config()
    print(json.dumps({"path": str(DEFAULT_CONFIG_PATH), "allowed_keys": sorted(ALLOWED_CONFIG_KEYS), "config": cfg}, ensure_ascii=False, indent=2))
    return 0


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def _cmd_check(args: argparse.Namespace, cfg: dict) -> int:
    load_env(DEFAULT_ENV_FILE)
    api_configured = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    native_voice = {"ready": False}
    try:
        from performance.live_pipeline import _check_native_voice_ready

        native_voice = _check_native_voice_ready()
    except Exception as exc:
        native_voice = {"ready": False, "error": str(exc)}
    try:
        sdk_info = {"available": True, **inspect_local_sdk(Path(cfg["sdk_root"]))}
    except Exception as exc:
        sdk_info = {"available": False, "fallback": "performance/data/default_face_presets.json", "note": str(exc)}

    programs = list_verified_programs(ROOT / "var" / "programs")
    report = {
        "python": sys.version.split()[0],
        "repo_root": str(ROOT),
        "api_configured": api_configured,
        "native_xiamu_voice": native_voice,
        "local_sdk": sdk_info,
        "verified_programs_count": len(programs),
        "verified_programs": [{"id": p["id"][:12], "title": p["title"], "dir": p["directory_name"]} for p in programs[:10]],
        "studio_port": {"port": int(cfg["studio_port"]), "free": _port_free(int(cfg["studio_port"]))},
        "preview_port": {"port": int(cfg["preview_port"]), "free": _port_free(int(cfg["preview_port"]))},
        "powershell_shim": str(Path.home() / ".local" / "bin" / "verseforge.cmd"),
        "powershell_shim_exists": (Path.home() / ".local" / "bin" / "verseforge.cmd").is_file(),
    }
    host = (cfg.get("host") or "").strip()
    if host:
        password_runner = None
        try:
            rc = RobotConnection(
                host=host,
                user=cfg.get("user", "robot"),
                port=int(cfg.get("port", 22)),
                identity=cfg.get("identity") or None,
                remote_sdk=cfg.get("remote_sdk", DEFAULT_REMOTE_SDK),
                remote_root=cfg.get("remote_root", DEFAULT_REMOTE_ROOT),
                domain_id=int(cfg.get("domain_id", 100)),
                dds_profile=cfg.get("dds_profile") or None,
            )
            pw_env = cfg.get("password_env") or ""
            secret = os.environ.get(pw_env, "") if pw_env else ""
            if secret:
                password_runner = ParamikoRunner(rc, secret)
            deployer = RobotDeployer(
                rc,
                telemetry=DEFAULT_TELEMETRY,
                **({"run": password_runner, "popen": password_runner.popen} if password_runner else {}),
            )
            dep = build_deployment(None)
            report["robot_preflight"] = {
                "host": host,
                "upload": deployer.upload(dep),
                "check": deployer.check(dep, program=False, transport=cfg.get("transport", "auto")),
            }
        except Exception as exc:
            report["robot_preflight"] = {"host": host, "status": "failed", "error": str(exc)}
        finally:
            if password_runner:
                password_runner.close()

    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0


def _cmd_preview(args: argparse.Namespace, cfg: dict, console: ConsoleProgressReporter) -> int:
    programs_root = ROOT / "var" / "programs"
    runtime_root = ROOT / "var" / "runtime"
    pkg_dir = _resolve_program_target(args.program, programs_root) if args.program else (programs_root / "jianggan-native-v1")
    allow_gui = bool(cfg.get("auto_open", True)) and not getattr(args, "no_open", False) and os.environ.get("VF_NO_GUI") != "1"
    window_mode = "none" if not allow_gui else cfg.get("window_mode", "app")

    preview_port = int(cfg["preview_port"])
    bind_port = preview_port if (preview_port > 0 and _port_free(preview_port)) else 0
    server = make_preview_server(pkg_dir, bind_port, programs_root=programs_root, runtime_root=runtime_root)
    url = f"http://127.0.0.1:{server.server_port}/?mode={args.mode}"
    if (pkg_dir / "program_manifest.json").is_file():
        url = f"http://127.0.0.1:{server.server_port}/?id={file_hash(pkg_dir / 'program_manifest.json')}&mode={args.mode}"
    console.info("preview", f"3D 展示台已就绪：{url}", percent=100)
    if allow_gui:
        open_app_window(url, title="VERSEFORGE · 3D 展示台", window_mode=window_mode)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _cmd_stop(args: argparse.Namespace, cfg: dict) -> int:
    host = (args.host or cfg.get("host") or "").strip()
    if not host:
        raise ValueError("stop 命令必须指定 --host")
    rc = RobotConnection(
        host=host,
        user=cfg.get("user", "robot"),
        port=int(cfg.get("port", 22)),
        identity=cfg.get("identity") or None,
        remote_sdk=cfg.get("remote_sdk", DEFAULT_REMOTE_SDK),
        remote_root=cfg.get("remote_root", DEFAULT_REMOTE_ROOT),
        domain_id=int(cfg.get("domain_id", 100)),
        dds_profile=cfg.get("dds_profile") or None,
    )
    pw_env = cfg.get("password_env") or ""
    secret = os.environ.get(pw_env, "") if pw_env else ""
    password_runner = ParamikoRunner(rc, secret) if secret else None
    try:
        deployer = RobotDeployer(
            rc,
            telemetry=DEFAULT_TELEMETRY,
            **({"run": password_runner, "popen": password_runner.popen} if password_runner else {}),
        )
        res = deployer.stop()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    finally:
        if password_runner:
            password_runner.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verseforge",
        description=(
            "VERSEFORGE PowerShell 统一命令入口：\n"
            "  verseforge [选项]                 启动 Gen08 现代诗／古代诗创作与排演控制台\n"
            "  verseforge workbench              启动遗传创作与3D机器人工作台\n"
            "  verseforge run --topic \"主题\"     命令行直接跑通：多代遗传矩阵选诗 → 自动复用/构建节目包 → 弹出3D展示台 → 下发信号\n"
            "  verseforge play --program 包名    免编译直接复用已有节目包 → 弹出3D展示台 → 下发信号\n"
            "  verseforge config                 查看或修改持久配置项（禁止保存密码/密钥）\n"
            "  verseforge check [--host IP]      检查本地环境、语音、已有节目包及机器人连通性\n"
            "  verseforge preview                单独打开 3D 机器人展示台\n"
            "  verseforge stop --host IP         请求停止实机播放"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command")

    p_studio = sub.add_parser("studio", help="启动 Gen08 创作与排演控制台（默认动作）")
    _add_studio_options(p_studio)

    p_workbench = sub.add_parser("workbench", help="启动原有遗传创作、3D展示与机器人工作台")
    _add_common_options(p_workbench)

    p_run = sub.add_parser("run", help="命令行端到端运行：多代遗传矩阵选诗 → 自动复用/构建 → 3D展示台 → 信号下发")
    p_run.add_argument("--topic", required=True, help="诗歌创作主题或完整样题")
    p_run.add_argument("--preference", default="", help="可选创作偏好")
    p_run.add_argument("--work-dir", type=Path, help="指定工作目录")
    p_run.add_argument("--select-candidate", help="直接指定候选编号（如 G2-C1）")
    p_run.add_argument("--auto-select", action="store_true", help="自动选用遗传矩阵推荐最优候选")
    p_run.add_argument("--overwrite", action="store_true", help="强制重建节目包（默认自动复用已有同诗校验包）")
    _add_common_options(p_run)

    p_play = sub.add_parser("play", help="免编译复用已有节目包，自动弹出 3D 展示台并下发控制信号")
    p_play.add_argument("--program", required=True, help="已有节目包目录路径、目录名或 SHA256 前缀")
    _add_common_options(p_play)

    p_cfg = sub.add_parser("config", help="查看、修改或重置持久化配置")
    p_cfg.add_argument("--show", action="store_true", help="显示当前配置")
    p_cfg.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="设置配置项（可多次指定）")
    p_cfg.add_argument("--reset", action="store_true", help="重置为默认配置")

    p_check = sub.add_parser("check", help="检查本地运行环境、已有节目包及可选实机预检")
    _add_common_options(p_check)

    p_preview = sub.add_parser("preview", help="启动并自动弹出 3D 建模机器人展示台")
    p_preview.add_argument("--program", help="指定初始节目包目录或名称")
    p_preview.add_argument("--mode", choices=["local", "robot"], default="local", help="初始展示模式")
    _add_common_options(p_preview)

    p_stop = sub.add_parser("stop", help="请求停止机器人端当前播放")
    _add_common_options(p_stop)

    # Also allow root options when omitting subcommand (`verseforge --mock --studio-port 8770`)
    _add_studio_options(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # If first token is a known subcommand (or -h/--help), parse directly; else treat as `studio <flags>`
    if raw_argv and not raw_argv[0].startswith("-") and raw_argv[0] in SUBCOMMANDS:
        effective_argv = raw_argv
    elif raw_argv and raw_argv[0] in ("-h", "--help"):
        effective_argv = raw_argv
    else:
        effective_argv = ["studio", *raw_argv]

    parser = build_parser()
    args = parser.parse_args(effective_argv)
    cfg = _merged_config(args)
    console = ConsoleProgressReporter()
    allow_error_gui = bool(cfg.get("error_window", True)) and not getattr(args, "no_error_window", False) and os.environ.get("VF_NO_GUI") != "1"

    try:
        cmd = args.command or "studio"
        if cmd == "config":
            return _cmd_config(args)
        if cmd == "check":
            return _cmd_check(args, cfg)
        if cmd == "preview":
            return _cmd_preview(args, cfg, console)
        if cmd == "stop":
            return _cmd_stop(args, cfg)
        if cmd == "play":
            return _cmd_play(args, cfg, console)
        if cmd == "run":
            return _cmd_run(args, cfg, console)
        if cmd == "workbench":
            return _cmd_workbench(args, cfg, console)
        return _cmd_studio(args, cfg, console)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        err_info = build_error_info(stage=args.command or "studio", exc=exc, exit_code=2)
        show_error_exit_window(err_info, blocking=True, allow_gui=allow_error_gui)
        console.error_box(err_info)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
