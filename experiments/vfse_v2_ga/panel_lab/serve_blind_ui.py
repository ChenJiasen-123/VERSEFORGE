"""Lightweight local HTTP server for the VFSE-V2 blind evaluation HTML UI.

Usage:
    python experiments/vfse_v2_ga/panel_lab/serve_blind_ui.py --port 8765
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.vfse_v2_ga.panel_lab.calibrate_with_human import calibrate

PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"


def make_handler(panel_dir: Path = PANEL_DIR):
    labels_path = panel_dir / "human_labels.json"
    html_path = panel_dir / "blind_ui.html"

    class BlindUIHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html", "/blind_ui.html"):
                if not html_path.exists():
                    self.send_error(HTTPStatus.NOT_FOUND, "blind_ui.html not built yet")
                    return
                body = html_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "labels_exists": labels_path.exists()})
                return
            if path == "/api/labels":
                if labels_path.exists():
                    data = json.loads(labels_path.read_text(encoding="utf-8"))
                else:
                    data = {"poem_ratings": {}, "pair_votes": {}}
                self._send_json(HTTPStatus.OK, {"ok": True, "labels": data})
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path != "/api/submit":
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > 2_000_000:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid payload length"})
                    return
                raw = self.rfile.read(length).decode("utf-8")
                payload = json.loads(raw)
                if not isinstance(payload, dict) or "pair_votes" not in payload or "poem_ratings" not in payload:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Missing pair_votes or poem_ratings"})
                    return
                labels_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                calib = None
                try:
                    if len(payload.get("poem_ratings") or {}) >= 1 or len(payload.get("pair_votes") or {}) >= 1:
                        calib = calibrate(labels_path, write_report=(panel_dir == PANEL_DIR))
                except Exception as exc:
                    calib = {"warning": f"calibration skipped: {exc}"}
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "saved_to": str(labels_path),
                        "calibration": calib,
                    },
                )
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    return BlindUIHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve VFSE-V2 Human Blind Evaluation UI locally.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(PANEL_DIR))
    url = f"http://{args.host}:{args.port}/"
    print(f"VFSE-V2 人类盲测界面已启动：{url}", flush=True)
    print(f"提交后将自动保存至：{PANEL_DIR / 'human_labels.json'} 并生成对齐报告。", flush=True)
    print("按 Ctrl+C 停止服务。", flush=True)
    if args.open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
