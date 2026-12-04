"""Auto-popup desktop window launcher and HTTP readiness helpers."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import webbrowser


EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def find_app_browser() -> Path | None:
    """Locate Edge or Chrome on Windows for standalone --app=URL windows."""
    for candidate in (*EDGE_CANDIDATES, *CHROME_CANDIDATES):
        p = Path(candidate)
        if p.is_file():
            return p
    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def wait_for_http_health(url: str, *, timeout_s: float = 15.0) -> dict:
    health_url = url.rstrip("/") + "/health"
    deadline = time.monotonic() + max(0.5, float(timeout_s))
    last_error = "timeout"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(0.2)
    raise RuntimeError(f"本地服务未在 {timeout_s}s 内就绪（{health_url}）：{last_error}")


def open_app_window(
    url: str,
    *,
    title: str = "",
    window_mode: str = "app",
    width: int = 1380,
    height: int = 900,
) -> dict:
    """Automatically pop open a desktop app window or browser tab on the local machine."""
    if os.environ.get("VF_NO_GUI") == "1" or window_mode == "none":
        return {"opened": False, "reason": "gui_disabled", "url": url, "title": title}

    if window_mode == "app":
        browser = find_app_browser()
        if browser is not None:
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            try:
                subprocess.Popen(
                    [
                        str(browser),
                        f"--app={url}",
                        f"--window-size={int(width)},{int(height)}",
                        "--new-window",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
                return {"opened": True, "method": "app", "browser": str(browser), "url": url, "title": title}
            except OSError:
                pass

    if os.name == "nt" and hasattr(os, "startfile"):
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return {"opened": True, "method": "startfile", "url": url, "title": title}
        except OSError:
            pass

    opened = webbrowser.open(url, new=2)
    return {"opened": bool(opened), "method": "webbrowser", "url": url, "title": title}
