import base64
import hashlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from performance.robot_connection import (
    REMOTE_INSTALL, RobotConnection, RobotDeployer, build_deployment,
    ParamikoRunner, environment_script, inspect_local_sdk,
)


class RobotConnectionTests(unittest.TestCase):
    def test_console_play_never_erases_a_stop_requested_after_preparation(self):
        deployer=RobotDeployer(RobotConnection('192.0.2.1'))
        command=deployer.play(self.deployment(),dry_run=True,reset_stop_marker=False)['command'][-1]
        self.assertIn('playback.stop',command)
        self.assertNotIn('unlink',command)
        default=deployer.play(self.deployment(),dry_run=True)['command'][-1]
        self.assertIn('unlink',default)

    def deployment(self, **extra):
        files = {'performance/__init__.py': b'', 'performance/program.py': b'# loader',
                 'performance/robot_runtime.py': b'# runtime',
                 'performance/body_program.py': b'# body',
                 'performance/mouth_program.py': b'# mouth', **extra}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        return {'schema': 'vf-ssh-deployment-1',
                'release': hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:24],
                'files': [{'path': name, 'sha256': hashes[name],
                           'data': base64.b64encode(data).decode()} for name, data in files.items()]}

    def test_host_and_remote_shell_injection_rejected_or_quoted(self):
        for host in ('--help', 'robot@host', 'x;reboot', 'x\nwhoami', ''):
            with self.subTest(host=host), self.assertRaises(ValueError):
                RobotConnection(host)
        for port in (0, 65536, True):
            with self.assertRaises(ValueError):
                RobotConnection('192.168.1.2', port=port)
        with self.assertRaises(ValueError):
            RobotConnection('192.168.1.2', remote_root='/workspace/../etc')
        config = RobotConnection('192.168.1.2', remote_sdk="/workspace/sdk's (2)/sdk")
        command = config.ssh('printf %s "a b"')
        self.assertEqual(shlex.split(command[-1]), ['bash', '-lc', 'printf %s "a b"'])
        script = environment_script(config, 'a' * 24, ['check'])
        self.assertIn(shlex.quote(config.remote_sdk + '/hal_gateway_dispatch/client_examples/ros2_install/local_setup.bash'), script)
        self.assertNotIn('StrictHostKeyChecking=no', ' '.join(command))
        self.assertNotIn('env.sh', script)
        self.assertIn('unset FASTRTPS_DEFAULT_PROFILES_FILE', script)

    def test_dry_run_has_no_network_or_remote_execution(self):
        def forbidden(*args, **kwargs):
            raise AssertionError('dry-run attempted process')
        deployer = RobotDeployer(RobotConnection('192.0.2.1'), run=forbidden)
        data = self.deployment()
        for result in (deployer.upload(data, dry_run=True), deployer.check(data, dry_run=True),
                       deployer.play(data, dry_run=True), deployer.stop(dry_run=True)):
            self.assertEqual(result['status'], 'planned')
        self.assertIn('flock', deployer.play(data, dry_run=True)['command'][-1])

    def test_upload_requires_matching_remote_receipt(self):
        calls = []
        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            return subprocess.CompletedProcess(command, 0, b'{"status":"uploaded","release":"wrong"}', b'')
        deployer = RobotDeployer(RobotConnection('192.0.2.1'), run=fake_run)
        with self.assertRaises(RuntimeError):
            deployer.upload(self.deployment())
        self.assertEqual(calls[0][1]['timeout'], 180)
        self.assertTrue(calls[0][1]['check'])

    def run_install(self, root, payload):
        return subprocess.run([sys.executable, '-c', REMOTE_INSTALL, str(root)],
                              input=json.dumps(payload).encode(), capture_output=True)

    def test_remote_install_verifies_hashes_and_is_idempotent(self):
        data = self.deployment(**{'package/audio.wav': b'wav'})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'deploy'
            for _ in range(2):
                result = self.run_install(root, data)
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                receipt = json.loads(result.stdout)
                self.assertEqual(receipt['release'], data['release'])
            release = root / 'releases' / data['release']
            self.assertEqual((release / 'package/audio.wav').read_bytes(), b'wav')
            (release / 'package/audio.wav').write_bytes(b'changed')
            result = self.run_install(root, data)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'existing release differs', result.stderr)

    def test_remote_install_rejects_traversal_tampering_and_secrets(self):
        for path in ('../escaped', 'package/../../escaped', '/absolute', 'package/.env',
                     'performance/extra.py', 'package/back\\slash.json'):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as temp:
                result = self.run_install(Path(temp) / 'deploy', self.deployment(**{path: b'x'}))
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((Path(temp) / 'escaped').exists())
        with tempfile.TemporaryDirectory() as temp:
            data = self.deployment()
            data['files'][0]['data'] = base64.b64encode(b'tampered').decode()
            result = self.run_install(Path(temp) / 'deploy', data)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'asset hash mismatch', result.stderr)

    def test_build_deployment_includes_only_minimal_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'performance').mkdir()
            for name in ('program.py', 'robot_runtime.py', 'body_program.py', 'mouth_program.py', 'form_catalog.py', 'robot_mouth_overlay.py'):
                (root / 'performance' / name).write_text('# runtime')
            (root / '.env').write_text('SECRET')
            data = build_deployment(source_root=root)
            self.assertEqual({row['path'] for row in data['files']},
                             {'performance/__init__.py', 'performance/program.py', 'performance/robot_runtime.py',
                              'performance/body_program.py', 'performance/mouth_program.py',
                              'performance/form_catalog.py', 'performance/robot_mouth_overlay.py'})
            self.assertNotIn('SECRET', json.dumps(data))

    def test_play_passes_failure_and_stop_marker_is_not_motor_stop_claim(self):
        fake = type('Process', (), {'stdout': io.StringIO('HAL unavailable\n'),
                                    'wait': lambda self, **kw: 3, 'poll': lambda self: 3})()
        with tempfile.TemporaryDirectory() as temp:
            deployer = RobotDeployer(RobotConnection('192.0.2.1'), popen=lambda *a, **kw: fake,
                                     telemetry=Path(temp) / 'events.jsonl')
            with self.assertRaisesRegex(RuntimeError, 'exit_code=3'):
                deployer.play(self.deployment())
        command = deployer.stop(dry_run=True)['command'][-1]
        self.assertIn('Stop requested', command)
        self.assertNotIn('power_down', command)

    def test_ssh_events_are_journaled_before_process_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / 'telemetry.jsonl'
            context = {'schema': 'vf-runtime-event-1', 'session_id': 'robot-session',
                       'program_id': 'manifest-hash', 'mode': 'live_ros2', 'elapsed_s': 0,
                       'source': 'robot_runtime', 'physical_execution_verified': False}
            parent = self
            class Lines:
                def __iter__(self):
                    yield json.dumps({**context, 'event': 'started'}) + '\n'
                    rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
                    parent.assertEqual(rows[-1]['event'], 'started')
                    parent.assertEqual(rows[-1]['host'], '192.0.2.1')
                    yield json.dumps({**context, 'event': 'progress', 'elapsed_s': .5}) + '\n'
                    rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
                    parent.assertEqual(rows[-1]['elapsed_s'], .5)
                    yield json.dumps({**context, 'event': 'finished', 'status': 'dispatched'}) + '\n'
                def close(self):
                    pass
            fake = type('Process', (), {'stdout': Lines(), 'wait': lambda self, **kw: 0,
                                        'poll': lambda self: 0})()
            deployer = RobotDeployer(RobotConnection('192.0.2.1'), popen=lambda *a, **kw: fake, telemetry=log)
            result = deployer._stream(['not-run'], 'manifest-hash')
            self.assertEqual(result['session_id'], 'robot-session')
            self.assertEqual(result['runtime_status'], 'dispatched')
            rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(rows[-1]['event'], 'connection_closed')
            self.assertEqual(rows[0]['source'], 'ssh_transport')
            self.assertFalse(rows[-1]['physical_execution_verified'])

    def test_ssh_without_terminal_or_wrong_program_is_failure(self):
        for records in ([], [{'schema': 'vf-runtime-event-1', 'event': 'started', 'program_id': 'wrong'}]):
            with self.subTest(records=records), tempfile.TemporaryDirectory() as temp:
                log = Path(temp) / 'telemetry.jsonl'
                fake = type('Process', (), {'stdout': io.StringIO(''.join(json.dumps(r)+'\n' for r in records)),
                                            'wait': lambda self, **kw: 0, 'poll': lambda self: 0})()
                deployer = RobotDeployer(RobotConnection('192.0.2.1'), popen=lambda *a, **kw: fake, telemetry=log)
                with self.assertRaises(RuntimeError):
                    deployer._stream(['not-run'], 'expected-manifest')
                rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
                self.assertEqual(rows[-1]['event'], 'connection_failed')

    def test_standalone_runtime_import_and_remote_failure_details(self):
        with tempfile.TemporaryDirectory() as temp:
            data = build_deployment()
            result = self.run_install(Path(temp) / 'remote', data)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            directory = json.loads(result.stdout)['path']
            smoke = subprocess.run([sys.executable, '-c',
                'import performance.program, performance.body_program, performance.robot_runtime; '
                'import sys; assert "poetry_agent" not in sys.modules'], cwd=directory, capture_output=True)
            self.assertEqual(smoke.returncode, 0, smoke.stderr.decode())
        def failed(command, **kwargs):
            raise subprocess.CalledProcessError(2, command, output='{"ready":false}', stderr='HAL gateway absent')
        deployer = RobotDeployer(RobotConnection('192.0.2.1'), run=failed)
        with self.assertRaisesRegex(RuntimeError, 'HAL gateway absent'):
            deployer.check(self.deployment())

    def test_unreferenced_json_secret_never_enters_deployment(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'program_manifest.json').write_text('{}')
            (folder / 'poem.json').write_text('{}')
            (folder / 'credentials.json').write_text('{"api_key":"DO_NOT_UPLOAD"}')
            with patch('performance.program.load_program', return_value={'assets': {'poem.json': 'checked'}}):
                with self.assertRaisesRegex(ValueError, 'credentials.json'):
                    build_deployment(folder)
                (folder / 'credentials.json').unlink()
                deployment = build_deployment(folder)
            self.assertNotIn('DO_NOT_UPLOAD', json.dumps(deployment))
            self.assertEqual({row['path'] for row in deployment['files'] if row['path'].startswith('package/')},
                             {'package/program_manifest.json', 'package/poem.json'})

    def test_paramiko_password_only_in_memory_and_known_hosts_required(self):
        class Reject:
            pass
        class Channel:
            def __init__(self):
                self.out = [b'{"status":"ok"}\n']
            def shutdown_write(self):
                pass
            def recv_ready(self):
                return bool(self.out)
            def recv(self, size):
                return self.out.pop(0)
            def recv_stderr_ready(self):
                return False
            def exit_status_ready(self):
                return True
            def recv_exit_status(self):
                return 0
            def close(self):
                pass
        class Stream:
            def __init__(self, channel):
                self.channel = channel
                self.written = []
            def write(self, value):
                self.written.append(value)
            def flush(self):
                pass
            def close(self):
                pass
        class Client:
            def __init__(self):
                self.loaded = False
                self.closed = False
            def load_system_host_keys(self):
                self.loaded = True
            def load_host_keys(self, path):
                self.hosts = path
            def set_missing_host_key_policy(self, policy):
                self.policy = policy
            def connect(self, **kwargs):
                self.connected = kwargs
            def exec_command(self, command, **kwargs):
                self.remote = command
                channel = Channel()
                self.input = Stream(channel)
                return self.input, Stream(channel), Stream(channel)
            def close(self):
                self.closed = True
        client = Client()
        fake = types.SimpleNamespace(SSHClient=lambda: client, RejectPolicy=Reject)
        config = RobotConnection('192.0.2.1')
        with patch.dict(sys.modules, {'paramiko': fake}):
            with ParamikoRunner(config, 'test-only-credential') as runner:
                self.assertTrue(client.loaded)
                self.assertIsInstance(client.policy, Reject)
                self.assertFalse(client.connected['allow_agent'])
                self.assertEqual(client.connected['password'], 'test-only-credential')
                self.assertNotIn('password', runner.__dict__)
                command = config.ssh('printf read-only')
                result = runner(command, input=b'payload', capture_output=True, check=True)
                self.assertEqual(result.stdout, b'{"status":"ok"}\n')
                self.assertEqual(client.input.written, [b'payload'])
                self.assertNotIn('test-only-credential', client.remote)
                self.assertNotIn('test-only-credential', repr(command))
                with self.assertRaises(ValueError):
                    runner(['ssh', 'other-host', 'unexpected'])
            self.assertTrue(client.closed)

    def test_password_stdin_dry_run_never_reads_or_authenticates(self):
        import run_robot
        class ForbiddenInput:
            def readline(self):
                raise AssertionError('dry-run read a password')
        with patch.object(sys, 'stdin', ForbiddenInput()), patch('run_robot.ParamikoRunner') as runner:
            # Credential handling is independent of a developer's SDK install.
            with patch('sys.stdout', io.StringIO()), patch('run_robot.inspect_local_sdk', return_value={'ready': True}):
                code = run_robot.main(['check', '--host', '192.0.2.1', '--dry-run', '--password-stdin'])
            self.assertEqual(code, 0)
            runner.assert_not_called()


if __name__ == '__main__':
    unittest.main()
