"""Start a read-only local audio/face/body timeline preview."""
import argparse
import json
from pathlib import Path
import sys
import webbrowser

from performance.preview_server import DEFAULT_PROGRAM, DEFAULT_PROGRAMS_ROOT, DEFAULT_RUNTIME_ROOT, make_preview_server


def main(argv=None):
    parser = argparse.ArgumentParser(description='本地三轨节目预览，不调用模型或机器人')
    parser.add_argument('--program', type=Path, default=DEFAULT_PROGRAM)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--programs-root', type=Path, default=DEFAULT_PROGRAMS_ROOT)
    parser.add_argument('--runtime-root', type=Path, default=DEFAULT_RUNTIME_ROOT)
    parser.add_argument('--open', action='store_true', help='启动后打开浏览器')
    args = parser.parse_args(argv)
    try:
        server = make_preview_server(args.program, args.port, programs_root=args.programs_root,
                                     runtime_root=args.runtime_root)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'failed', 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    url = f'http://127.0.0.1:{server.server_port}/'
    print(json.dumps({'status': 'ready', 'url': url,
                      'title': server.snapshot.payload['program']['title'] if server.snapshot else None,
                      'programs_root': str(args.programs_root)}, ensure_ascii=False), flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    raise SystemExit(main())
