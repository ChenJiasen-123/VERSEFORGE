"""Start the integrated studio and authenticated SSH forward without a saved password."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent


def ready(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=2) as r:
            return json.load(r)
    except Exception:
        return None


def launch(script, logname, env=None):
    with (ROOT / 'var' / logname).open('ab') as log:
        return subprocess.Popen([sys.executable, '-u', str(ROOT / script)], cwd=ROOT,
            env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)


if __name__ == '__main__':
    # Current workspace uses the original API model only; no Qwen/SSH prerequisite.
    health = ready('http://127.0.0.1:8765/health')
    if health and not health.get('dual_model'):
        raise SystemExit('8765仍是旧创作台，请先确认任务结束后关闭旧服务。')
    if not health:
        launch('web_server.py', 'studio-dual.log')
    for _ in range(20):
        health = ready('http://127.0.0.1:8765/health')
        if health and health.get('dual_model'):
            print('http://127.0.0.1:8765', flush=True)
            break
        time.sleep(.5)
    else:
        raise SystemExit('创作台未就绪，请检查 var/studio-dual.log。')
