"""Local authenticated SSH forward. Password is inherited once, never saved."""
import json
import os
from pathlib import Path
import select
import socketserver
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'var/transfer-deps'))
import paramiko


class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        channel = self.server.transport.open_channel('direct-tcpip',
            ('127.0.0.1', 8790), self.request.getpeername())
        if channel is None:
            return
        try:
            while True:
                readable, _, _ = select.select([self.request, channel], [], [], 30)
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    (channel if source is self.request else self.request).sendall(data)
        finally:
            channel.close()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == '__main__':
    config = json.loads((ROOT / 'var/duel-connection.json').read_text())
    password = os.environ.pop('VERSEFORGE_SSH_PASSWORD')
    server = Server(('127.0.0.1', 8791), Forward)
    while True:
        client = paramiko.SSHClient()
        client.load_system_host_keys(str(Path.home() / '.ssh/known_hosts'))
        try:
            client.connect(config['host'], port=config['port'], username=config['username'],
                password=password, look_for_keys=False, allow_agent=False, timeout=15)
            # Restart only our loopback service if the GPU host has rebooted.
            command = "if ! ss -ltn | grep -q '127.0.0.1:8790'; then cd /home/cwadmin/verseforge-gpu/poetry_model && nohup .venv/bin/python -u qwen_service.py > work/duel-service.log 2>&1 < /dev/null & fi"
            client.exec_command(command)
            transport = client.get_transport()
            transport.set_keepalive(20)
            server.transport = transport
            if not getattr(server, 'serving', False):
                threading.Thread(target=server.serve_forever, daemon=True).start()
                server.serving = True
            print('SSH forward ready on 127.0.0.1:8791', flush=True)
            while transport.is_active():
                time.sleep(5)
        except Exception as exc:
            print(type(exc).__name__ + ': SSH reconnect pending', flush=True)
        finally:
            client.close()
        time.sleep(5)
