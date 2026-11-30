"""Optional single-model HTTP service. Default bind is localhost."""
import argparse
import hmac
import json
import os
import re
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from common import ROOT, activate_runtime, validate_plan
from native_engine import NativeReciter


def request_plan(body):
    if 'lines' in body:
        lines = body['lines']
    else:
        text = body.get('text', '')
        if not isinstance(text, str):
            raise ValueError('text must be a string')
        lines = [{'text': text.strip()} for text in text.splitlines() if text.strip()]
    if not isinstance(lines, list) or not all(isinstance(line, dict) for line in lines):
        raise ValueError('lines must be an array of objects')
    allowed = {'text', 'spoken', 'register', 'expression', 'seed', 'emo_alpha',
               'duration_factor', 'level_db', 'gap_seconds'}
    if any(set(line) - allowed for line in lines):
        raise ValueError('Unsupported line field; speaker paths and cached audio cannot be overridden')
    defaults = [('low', 'opening'), ('high', 'development'), ('high', 'turn'), ('low', 'closing')]
    planned = []
    for i, line in enumerate(lines):
        register, expression = defaults[i] if len(lines) == 4 else ('low', 'opening')
        planned.append(dict({'register': register, 'expression': expression}, **line))
    return validate_plan({'title': str(body.get('title', '诗歌试读'))[:120],
                          'voice': body.get('voice', 'xiamu-poetry'), 'lines': planned,
                          'head_seconds': .7, 'peak_db': -2, 'final_gain_db': 7})


def make_server(host, port, reciter, output_root, token=''):
    output_root = Path(output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    busy = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body):
            payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def authorized(self):
            supplied = self.headers.get('Authorization', '')
            return not token or hmac.compare_digest(supplied, 'Bearer ' + token)

        def do_GET(self):
            if self.path == '/health':
                self.reply(200, {'voice': 'xiamu-poetry', 'model': 'IndexTTS-2.5', 'busy': busy.locked()})
                return
            if not self.authorized():
                self.reply(401, {'error': 'unauthorized'})
                return
            match = re.fullmatch(r'/audio/([0-9a-f]{32})\.wav', self.path)
            if not match:
                self.reply(404, {'error': 'not_found'})
                return
            path = output_root / match[1] / 'performance.wav'
            if not path.is_file():
                self.reply(404, {'error': 'not_found'})
                return
            self.send_response(200)
            self.send_header('Content-Type', 'audio/wav')
            self.send_header('Content-Length', str(path.stat().st_size))
            self.end_headers()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(65536), b''):
                    self.wfile.write(block)

        def do_POST(self):
            if self.path != '/synthesize':
                self.reply(404, {'error': 'not_found'})
                return
            if not self.authorized():
                self.reply(401, {'error': 'unauthorized'})
                return
            try:
                length = int(self.headers.get('Content-Length', 0))
                if not 0 < length <= 16384:
                    self.reply(413, {'error': 'body_must_be_1_to_16384_bytes'})
                    return
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('Expected a JSON object')
                plan = request_plan(body)
            except (ValueError, TypeError, KeyError, UnicodeError) as exc:
                self.reply(400, {'error': str(exc)})
                return
            if not busy.acquire(blocking=False):
                self.reply(429, {'error': 'model_busy'})
                return
            try:
                job = uuid.uuid4().hex
                result = reciter.render(plan, output_root / job, fresh=True)
                self.reply(200, {'job': job, 'audio_url': '/audio/' + job + '.wav',
                                 'seconds': result['duration_seconds'], 'voice': 'xiamu-poetry'})
            except (ValueError, RuntimeError, OSError):
                self.reply(500, {'error': 'synthesis_failed; inspect server console'})
                raise
            finally:
                busy.release()

    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8768)
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--runtime-ready', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    token = os.environ.get('VERSE_TTS_TOKEN', '')
    if args.host not in ('127.0.0.1', 'localhost', '::1') and not token:
        parser.error('Set VERSE_TTS_TOKEN before binding to a non-loopback address')
    activate_runtime(__file__, sys.argv[1:])
    reciter = NativeReciter(device=args.device, threads=args.threads)
    server = make_server(args.host, args.port, reciter, ROOT / 'work/http', token)
    print(f'Listening on http://{args.host}:{args.port}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
