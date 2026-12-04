"""Exercise the installed-source CLI from outside the checkout, without API calls."""
import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TerminalCommandTests(unittest.TestCase):
    def test_default_command_serves_classical_workshop_outside_checkout(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        with tempfile.TemporaryDirectory() as folder:
            process = subprocess.Popen(
                [sys.executable, str(ROOT / 'verseforge_cli.py'), '--no-open',
                 '--no-error-window', '--studio-port', str(port),
                 '--database', str(Path(folder) / 'studio.sqlite3')],
                cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(process.communicate()[1].decode('utf-8', errors='replace'))
                    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
                    try:
                        connection.request('GET', '/health')
                        health = json.loads(connection.getresponse().read())
                        break
                    except OSError:
                        time.sleep(.1)
                    finally:
                        connection.close()
                else:
                    self.fail('CLI studio did not become ready')
                self.assertTrue(health['dual_model'])
                connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
                try:
                    connection.request('GET', '/')
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    page = response.read().decode('utf-8')
                    self.assertIn('value="g08_classical"', page)
                    self.assertIn('id="chat-form"', page)
                finally:
                    connection.close()
            finally:
                process.terminate()
                process.communicate(timeout=10)

    def test_mock_studio_does_not_start_real_model_workflow(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, str(ROOT / 'verseforge_cli.py'), '--mock',
                 '--no-error-window', '--no-open'], cwd=folder,
                capture_output=True, encoding='utf-8', timeout=15,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn('verseforge workbench --mock', result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
