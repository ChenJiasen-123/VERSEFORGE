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
from unittest.mock import patch, MagicMock
import io

ROOT = Path(__file__).resolve().parents[1]


class TerminalCommandTests(unittest.TestCase):
    def test_single_mode_is_available_on_root_and_studio_commands(self):
        from verseforge_cli import build_parser
        for argv in (['--single'],['studio','--single']):
            self.assertTrue(build_parser().parse_args(argv).single)

    def test_old_service_uses_a_new_port_instead_of_opening_incompatible_console(self):
        from verseforge_cli import build_parser, _cmd_studio
        from verseforge_config import load_config
        from performance.console_progress import ConsoleProgressReporter
        with tempfile.TemporaryDirectory() as folder:
            args=build_parser().parse_args(['studio','--no-open','--database',str(Path(folder)/'jobs.sqlite3')])
            server=MagicMock();server.server_port=12345;server.serve_forever.side_effect=KeyboardInterrupt
            with patch('verseforge_cli._port_free',return_value=False), \
                 patch('urllib.request.urlopen') as urlopen,patch('verseforge_cli.make_server',return_value=server) as make:
                urlopen.return_value.__enter__.side_effect=lambda:io.BytesIO(b'{"application":"VERSEFORGE"}')
                cfg=load_config();cfg['auto_open']=False
                self.assertEqual(_cmd_studio(args,cfg,ConsoleProgressReporter()),0)
                self.assertEqual(make.call_args.args[0],0)
                server.studio.close.assert_called_once()

    def test_new_console_on_fallback_port_is_reused_on_next_command(self):
        from verseforge_cli import build_parser, _cmd_studio, MOUTH_PIPELINE_REVISION
        from verseforge_config import load_config
        from performance.console_progress import ConsoleProgressReporter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'var').mkdir()
            (root/'var/console-server.json').write_text('{"port":12345}',encoding='utf-8')
            args=build_parser().parse_args(['studio','--no-open']);cfg=load_config();cfg['auto_open']=False
            for cached_has_cangwu in (False, True):
                with self.subTest(cached_has_cangwu=cached_has_cangwu):
                    def health(url, timeout):
                        response = b'{"console_protocol":"gen08-showcase-2"}'
                        if cached_has_cangwu and ':12345/' in url:
                            response = json.dumps({'console_protocol':'gen08-showcase-2','audio_backend':'cangwu-xiamu-e1','mouth_pipeline_revision':MOUTH_PIPELINE_REVISION}).encode()
                        return io.BytesIO(response)

                    server=MagicMock()
                    server.server_port=12345
                    server.serve_forever.side_effect=KeyboardInterrupt
                    with patch('verseforge_cli.ROOT',root), \
                         patch('performance.cangwu_audio.enabled',return_value=True), \
                         patch('verseforge_cli._port_free',return_value=False), \
                         patch('urllib.request.urlopen',side_effect=health) as request, \
                         patch('verseforge_cli.make_server',return_value=server) as make:
                        self.assertEqual(_cmd_studio(args,cfg,ConsoleProgressReporter()),0)
                        self.assertIn(':12345/health',request.call_args_list[0].args[0])
                        if cached_has_cangwu:
                            make.assert_not_called()
                        else:
                            make.assert_called_once_with(0,database=None)

    def test_console_with_old_mouth_runtime_is_not_reused(self):
        from verseforge_cli import build_parser, _cmd_studio
        from verseforge_config import load_config
        from performance.console_progress import ConsoleProgressReporter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'var').mkdir()
            (root/'var/console-server.json').write_text('{"port":12345}',encoding='utf-8')
            args=build_parser().parse_args(['studio','--no-open'])
            cfg=load_config();cfg['auto_open']=False
            health={'console_protocol':'gen08-showcase-2','audio_backend':'cangwu-xiamu-e1','mouth_pipeline_revision':'old-mouth-code'}
            server=MagicMock();server.server_port=12346;server.serve_forever.side_effect=KeyboardInterrupt
            with patch('verseforge_cli.ROOT',root),patch('performance.cangwu_audio.enabled',return_value=True),patch('verseforge_cli._port_free',return_value=False),patch('urllib.request.urlopen',side_effect=lambda *a,**k:io.BytesIO(json.dumps(health).encode())),patch('verseforge_cli.make_server',return_value=server) as make:
                self.assertEqual(_cmd_studio(args,cfg,ConsoleProgressReporter()),0)
                make.assert_called_once_with(0,database=None)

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
                self.assertEqual(health['mouth_schema'],'vf-mouth-program-1')
                self.assertEqual(len(health['mouth_pipeline_revision']),64)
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
