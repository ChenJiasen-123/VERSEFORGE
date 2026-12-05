"""OpenSSH deployment of portable programs; ROS runs on the robot, not Windows."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import ipaddress
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import time
from typing import Callable
from uuid import uuid4


DEFAULT_LOCAL_SDK = Path(r'C:\Users\Linza\Documents\sdk(2)(1)\sdk')
DEFAULT_REMOTE_SDK = '/workspace/sdk(2)(1)/sdk'
DEFAULT_REMOTE_ROOT = '/workspace/verseforge-programs'
MAX_UPLOAD_BYTES = 256 * 1024 * 1024
DEFAULT_TELEMETRY = Path(__file__).resolve().parents[1] / 'var/runtime/telemetry.jsonl'


def remote_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value.startswith('/') or '..' in path.parts or any(c in value for c in '\x00\r\n'):
        raise ValueError('远端路径须为不含 .. 的 Linux 绝对路径')
    if str(path) == '/':
        raise ValueError('远端目录不能是根目录')
    return str(path)


@dataclass(frozen=True)
class RobotConnection:
    host: str
    user: str = 'robot'
    port: int = 22
    identity: str | None = None
    remote_sdk: str = DEFAULT_REMOTE_SDK
    remote_root: str = DEFAULT_REMOTE_ROOT
    domain_id: int = 100
    dds_profile: str | None = None

    def __post_init__(self):
        try:
            ipaddress.ip_address(self.host)
        except ValueError:
            if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', self.host):
                raise ValueError('机器人地址须为 IP 或主机名') from None
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}', self.user):
            raise ValueError('无效的 SSH 用户名')
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError('SSH 端口须为 1—65535')
        if type(self.domain_id) is not int or not 0 <= self.domain_id <= 232:
            raise ValueError('ROS_DOMAIN_ID 须为 0—232')
        remote_path(self.remote_sdk)
        remote_path(self.remote_root)
        if self.dds_profile:
            remote_path(self.dds_profile)

    def ssh(self, script: str) -> list[str]:
        # OpenSSH concatenates remote arguments: send ONE fully quoted command.
        args = ['ssh', '-p', str(self.port), '-o', 'ConnectTimeout=8', '-o', 'ServerAliveInterval=5',
                '-o', 'ServerAliveCountMax=3']
        if self.identity:
            args += ['-i', str(Path(self.identity).expanduser())]
        target = f'{self.user}@{self.host}'
        return args + ['--', target, shlex.join(['bash', '-lc', script])]


class ParamikoRunner:
    """Optional in-memory password authentication, with strict known_hosts checks.

    It implements the small run/Popen subset used by RobotDeployer and reuses
    one authenticated SSH connection. Passwords are never stored on this object.
    """

    def __init__(self, config: RobotConnection, password: str, *, known_hosts: Path | None = None):
        try:
            import paramiko
        except ImportError as error:
            raise RuntimeError('SSH 密码登录缺少 Paramiko 依赖；请在启动控制台的 Python 环境安装 paramiko>=3，或留空密码使用已授权的 SSH 密钥。') from error
        if not isinstance(password, str) or not password or '\x00' in password:
            raise ValueError('SSH password input is empty or invalid')
        self.config = config
        self.client = paramiko.SSHClient()
        self.client.load_system_host_keys()
        if known_hosts is not None:
            self.client.load_host_keys(str(Path(known_hosts).expanduser()))
        else:
            default_known_hosts = Path.home() / '.ssh' / 'known_hosts'
            if default_known_hosts.is_file():
                self.client.load_host_keys(str(default_known_hosts))
        self.client.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            self.client.connect(hostname=config.host, port=config.port, username=config.user,
                password=password, key_filename=config.identity, look_for_keys=False, allow_agent=False,
                timeout=8, auth_timeout=12, banner_timeout=12)
        except Exception as error:
            self.client.close()
            raise RuntimeError('SSH connection or authentication failed: ' + str(error)) from error

    def _command(self, command):
        if not isinstance(command, list) or command[:-1] != self.config.ssh('')[:-1]:
            raise ValueError('Runner accepts only this robot connection commands')
        return command[-1]

    def __call__(self, command, *, input=None, capture_output=False, text=False, timeout=None,
                 check=False, **kwargs):
        if kwargs:
            raise TypeError('Unsupported ParamikoRunner subprocess options')
        remote = self._command(command)
        stdin, stdout, stderr = self.client.exec_command(remote, timeout=timeout, get_pty=False)
        channel = stdout.channel
        if input is not None:
            stdin.write(input.encode('utf-8') if isinstance(input, str) else input)
            stdin.flush()
        channel.shutdown_write()
        output, errors = [], []
        deadline = None if timeout is None else time.monotonic() + timeout
        try:
            while True:
                while channel.recv_ready():
                    output.append(channel.recv(65536))
                while channel.recv_stderr_ready():
                    errors.append(channel.recv_stderr(65536))
                if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                    break
                if deadline is not None and time.monotonic() > deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                time.sleep(.01)
            code = channel.recv_exit_status()
            out, err = b''.join(output), b''.join(errors)
        finally:
            stdin.close(); stdout.close(); stderr.close(); channel.close()
        if not capture_output:
            if out:
                sys.stdout.write(out.decode('utf-8', errors='replace'))
            if err:
                sys.stderr.write(err.decode('utf-8', errors='replace'))
        if text:
            out, err = out.decode('utf-8', errors='replace'), err.decode('utf-8', errors='replace')
        result = subprocess.CompletedProcess(command, code, out if capture_output else None,
                                             err if capture_output else None)
        if check and code:
            raise subprocess.CalledProcessError(code, command, output=result.stdout, stderr=result.stderr)
        return result

    def popen(self, command, **kwargs):
        allowed = {'stdout', 'stderr', 'text', 'encoding', 'errors', 'bufsize'}
        if set(kwargs) - allowed:
            raise TypeError('Unsupported ParamikoRunner Popen options')
        channel = self.client.get_transport().open_session(timeout=10)
        channel.set_combine_stderr(True)
        channel.exec_command(self._command(command))
        channel.shutdown_write()
        return _ParamikoProcess(self, channel)

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class _ParamikoProcess:
    def __init__(self, runner, channel):
        self.runner, self.channel = runner, channel
        self.stdout = _ParamikoLines(channel)

    def poll(self):
        return self.channel.recv_exit_status() if self.channel.exit_status_ready() else None

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.channel.exit_status_ready():
            if deadline is not None and time.monotonic() > deadline:
                raise subprocess.TimeoutExpired('paramiko remote playback', timeout)
            time.sleep(.01)
        return self.channel.recv_exit_status()

    def terminate(self):
        # Only Popen is used for a player. Request its existing cooperative stop;
        # closing an SSH channel alone does not prove a remote process stopped.
        root = self.runner.config.remote_root.rstrip('/')
        script = shlex.join(['python3', '-c', 'from pathlib import Path; import sys; '
                             'p=Path(sys.argv[1]); '
                             'assert all(not q.is_symlink() for q in [p,*p.parents]), "symlink stop path"; '
                             'p.parent.mkdir(parents=True,exist_ok=True); p.touch()',
                             root + '/controls/playback.stop'])
        self.runner(self.runner.config.ssh(script), capture_output=True, timeout=10, check=True)

    def kill(self):
        self.channel.close()


class _ParamikoLines:
    def __init__(self, channel):
        self.channel = channel

    def __iter__(self):
        pending = b''
        while True:
            if self.channel.recv_ready():
                pending += self.channel.recv(65536)
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    yield line.decode('utf-8', errors='replace') + '\n'
            elif self.channel.exit_status_ready():
                break
            else:
                time.sleep(.01)
        if pending:
            yield pending.decode('utf-8', errors='replace')

    def close(self):
        self.channel.close()


def inspect_local_sdk(root: Path) -> dict:
    root = Path(root)
    required = [
        'hal_gateway_dispatch/client_examples/downstream/servo_command/servo_command.py',
        'hal_gateway_dispatch/client_examples/downstream/audio_play/play_wav.py',
        'hal_gateway_dispatch/client_examples/downstream/servo_action/servo_action.py',
        'hal_gateway_dispatch/client_examples/ros2_install/local_setup.bash',
    ]
    missing = [name for name in required if not (root / name).is_file()]
    if missing:
        raise ValueError('SDK 文件不完整: ' + ', '.join(missing))
    return {'sdk_root': str(root.resolve()), 'interfaces': ['servo_command', 'audio_play', 'servo_action'],
            'sources': {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in required}}


def build_deployment(program_dir: Path | None = None, *, source_root: Path | None = None) -> dict:
    """Only runtime code and a previously validated program enter the transfer."""
    source_root = Path(source_root or Path(__file__).resolve().parents[1])
    files: dict[str, bytes] = {'performance/__init__.py': b''}
    for name in ('program.py', 'robot_runtime.py', 'body_program.py', 'mouth_program.py', 'form_catalog.py', 'robot_mouth_overlay.py'):
        files['performance/' + name] = (source_root / 'performance' / name).read_bytes()
    if program_dir is not None:
        from .program import load_program
        program_dir = Path(program_dir).resolve()
        validated = load_program(program_dir)
        allowed = {'program_manifest.json', *validated['assets']}
        package_files = {}
        for path in sorted(program_dir.rglob('*')):
            if path.is_symlink():
                raise ValueError('节目包不能包含符号链接')
            if path.is_file():
                relative = path.relative_to(program_dir)
                if any(part.startswith('.') for part in relative.parts) or path.suffix.lower() not in ('.json', '.wav', '.mp3', '.csv'):
                    raise ValueError(f'节目包含非节目文件，拒绝上传: {relative}')
                package_files[relative.as_posix()] = path
        if set(package_files) != allowed:
            extras = sorted(set(package_files) - allowed)
            missing = sorted(allowed - set(package_files))
            raise ValueError(f'节目包文件与清单不一致，拒绝上传: extras={extras}, missing={missing}')
        for relative in sorted(allowed):
            files['package/' + relative] = package_files[relative].read_bytes()
    if sum(len(data) for data in files.values()) > MAX_UPLOAD_BYTES:
        raise ValueError('节目包超过 256 MiB 上传上限')
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    release = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:24]
    return {'schema': 'vf-ssh-deployment-1', 'release': release,
            'files': [{'path': name, 'sha256': hashes[name], 'data': base64.b64encode(data).decode('ascii')}
                      for name, data in files.items()]}


# Deliberately no tar/zip extraction: every byte is checked before it is written.
REMOTE_INSTALL = r'''
import base64, hashlib, json, os, pathlib, shutil, sys, tempfile
root = pathlib.Path(sys.argv[1])
if not root.is_absolute() or '..' in root.parts or str(root) == '/':
    raise ValueError('invalid deployment root')
for part in [root, *root.parents]:
    if part.is_symlink(): raise ValueError('symlink in deployment path')
payload = json.load(sys.stdin)
if payload.get('schema') != 'vf-ssh-deployment-1': raise ValueError('invalid schema')
files = {}
hashes = {}
total = 0
for row in payload['files']:
    name = row['path']; path = pathlib.PurePosixPath(name)
    if (path.is_absolute() or '..' in path.parts or '\\' in name or not path.parts
        or path.parts[0] not in ('performance', 'package') or name in files):
        raise ValueError('invalid or duplicate asset path')
    if path.parts[0] == 'performance' and name not in (
        'performance/__init__.py', 'performance/program.py', 'performance/robot_runtime.py',
        'performance/body_program.py', 'performance/mouth_program.py',
        'performance/form_catalog.py', 'performance/robot_mouth_overlay.py'):
        raise ValueError('unexpected runtime file')
    if path.parts[0] == 'package' and (any(p.startswith('.') for p in path.parts)
        or path.suffix.lower() not in ('.json', '.wav', '.mp3', '.csv')):
        raise ValueError('unexpected program asset')
    data = base64.b64decode(row['data'], validate=True)
    total += len(data)
    if total > 256 * 1024 * 1024: raise ValueError('upload too large')
    digest = hashlib.sha256(data).hexdigest()
    if digest != row['sha256']: raise ValueError('asset hash mismatch')
    files[name] = data; hashes[name] = digest
release = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:24]
if release != payload['release']: raise ValueError('release hash mismatch')
root.mkdir(parents=True, exist_ok=True)
for folder in ('releases', 'controls', 'logs'):
    target = root / folder
    if target.is_symlink(): raise ValueError('symlink in deployment directory')
    target.mkdir(exist_ok=True)
destination = root / 'releases' / release
if destination.exists():
    if destination.is_symlink(): raise ValueError('symlink release')
    for name, digest in hashes.items():
        target = destination / name
        if target.is_symlink() or not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('existing release differs')
else:
    temporary = pathlib.Path(tempfile.mkdtemp(prefix='.upload-', dir=str(root / 'releases')))
    try:
        for name, data in files.items():
            target = temporary / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as stream: stream.write(data)
        os.rename(str(temporary), str(destination))
    finally:
        if temporary.exists(): shutil.rmtree(str(temporary))
print(json.dumps({'status':'uploaded', 'release':release, 'path':str(destination), 'files':len(files)}))
'''


def install_script(config: RobotConnection) -> str:
    return shlex.join(['python3', '-c', REMOTE_INSTALL, remote_path(config.remote_root)])


def environment_script(config: RobotConnection, release: str, arguments: list[str]) -> str:
    if not re.fullmatch('[0-9a-f]{24}', release):
        raise ValueError('无效的部署版本')
    sdk_setup = config.remote_sdk.rstrip('/') + '/hal_gateway_dispatch/client_examples/ros2_install/local_setup.bash'
    lines = ['set -e', 'test -f /opt/ros/humble/setup.bash || { echo "ROS2 Humble missing" >&2; exit 3; }',
             'source /opt/ros/humble/setup.bash',
             f'test -f {shlex.quote(sdk_setup)} || {{ echo "HAL SDK setup missing" >&2; exit 3; }}',
             f'source {shlex.quote(sdk_setup)}',
             'if [ -f /data/program/em/ros2/install/local_setup.bash ]; then source /data/program/em/ros2/install/local_setup.bash; fi',
             'VF_HEAD_MSGS=""',
             'if [ -d /opt/nezhahal/install/head_msgs ]; then VF_HEAD_MSGS=/opt/nezhahal/install/head_msgs; else '
             'for _p in /proc/[0-9]*; do '
             'if [ -d "$_p/root/opt/nezhahal/install/head_msgs" ]; then VF_HEAD_MSGS="$_p/root/opt/nezhahal/install/head_msgs"; break; fi; done; fi',
             'if [ -n "$VF_HEAD_MSGS" ]; then '
             'export PYTHONPATH="$VF_HEAD_MSGS/local/lib/python3.10/dist-packages:$VF_HEAD_MSGS/lib/python3.10/site-packages:${PYTHONPATH:-}"; '
             'export LD_LIBRARY_PATH="$VF_HEAD_MSGS/lib:${LD_LIBRARY_PATH:-}"; '
             'export AMENT_PREFIX_PATH="$VF_HEAD_MSGS:${AMENT_PREFIX_PATH:-}"; fi',
             f'export ROS_DOMAIN_ID={config.domain_id}',
             'export ROS_LOCALHOST_ONLY=0']
    if config.dds_profile:
        lines += [f'test -f {shlex.quote(config.dds_profile)}',
                  'export FASTRTPS_DEFAULT_PROFILES_FILE=' + shlex.quote(config.dds_profile)]
    else:
        lines += ['unset FASTRTPS_DEFAULT_PROFILES_FILE']
    lines += ['cd ' + shlex.quote(config.remote_root.rstrip('/') + '/releases/' + release),
              shlex.join(['python3', '-m', 'performance.robot_runtime', *arguments,
                          '--sdk-root', config.remote_sdk, '--domain-id', str(config.domain_id),
                          *(['--dds-profile', config.dds_profile] if config.dds_profile else [])])]
    return '\n'.join(lines)


class RobotDeployer:
    def __init__(self, config: RobotConnection, *, run: Callable = subprocess.run,
                 popen: Callable = subprocess.Popen, telemetry: Path = DEFAULT_TELEMETRY,
                 on_event: Callable[[dict], None] | None = None):
        self.config = config
        self.run = run
        self.popen = popen
        self.telemetry = Path(telemetry)
        self.on_event = on_event

    def upload(self, deployment: dict, *, dry_run: bool = False) -> dict:
        command = self.config.ssh(install_script(self.config))
        if dry_run:
            return {'status': 'planned', 'release': deployment['release'], 'command': command,
                    'file_count': len(deployment['files']), 'note': 'No connection or transfer performed'}
        try:
            result = self.run(command, input=json.dumps(deployment).encode('utf-8'), capture_output=True,
                              timeout=180, check=True)
        except subprocess.CalledProcessError as error:
            raise RuntimeError('上传失败: ' + _process_error(error)) from error
        # A receipt is mandatory: SSH success alone is not hash verification.
        receipt = json.loads(result.stdout.decode('utf-8').strip().splitlines()[-1])
        if receipt.get('release') != deployment['release'] or receipt.get('status') != 'uploaded':
            raise RuntimeError('远端上传校验回执不匹配')
        return receipt

    def check(self, deployment: dict, *, program: bool = False, dry_run: bool = False, transport: str = 'auto') -> dict:
        arguments = ['check', '--transport', transport, '--audio-backend', 'local'] + (['--program', 'package'] if program else [])
        script = environment_script(self.config, deployment['release'], arguments)
        return self._invoke(script, dry_run=dry_run, timeout=60)

    def play(self, deployment: dict, *, dry_run: bool = False, allow_unreviewed_safe: bool = False,
             transport: str = 'auto', reset_stop_marker: bool = True) -> dict:
        root = self.config.remote_root.rstrip('/')
        stop = root + '/controls/playback.stop'
        run_id = deployment['release'] + '-' + uuid4().hex[:12]
        arguments = ['play', '--program', 'package', '--transport', transport, '--audio-backend', 'local', '--stop-file', stop,
                     '--report', root + '/logs/' + run_id + '.report.json',
                     '--events', root + '/logs/' + run_id + '.events.jsonl']
        if allow_unreviewed_safe:
            arguments.append('--allow-unreviewed-safe')
        play = environment_script(self.config, deployment['release'], arguments)
        # Lock covers marker reset and playback so two callers cannot clear a running stop request.
        reset = shlex.join(['python3', '-c',
                'from pathlib import Path; import sys; p=Path(sys.argv[1]); '
                'assert not p.is_symlink(), "symlink stop marker"; p.unlink(missing_ok=True)', stop])
        inner = 'set -e\n' + (reset+'\n' if reset_stop_marker else '') + play
        script = shlex.join(['flock', '-n', root + '/play.lock', 'bash', '-lc', inner])
        identity = next((row['sha256'] for row in deployment['files']
                         if row['path'] == 'package/program_manifest.json'), '')
        return {**self._invoke(script, dry_run=dry_run, timeout=None, stream=True, program_id=identity),
                'run_id': run_id, 'report': root + '/logs/' + run_id + '.report.json',
                'events': root + '/logs/' + run_id + '.events.jsonl'}

    def prepare_playback(self) -> dict:
        """Clear an earlier stop before queueing an explicit new console playback."""
        script=shlex.join(['python3','-c',
            'from pathlib import Path; import sys; p=Path(sys.argv[1]); '
            'assert all(not q.is_symlink() for q in [p,*p.parents]), "symlink stop path"; '
            'p.unlink(missing_ok=True)',self.config.remote_root.rstrip('/')+'/controls/playback.stop'])
        return self._invoke(script,dry_run=False,timeout=20)

    def stop(self, *, dry_run: bool = False) -> dict:
        script = shlex.join(['python3', '-c',
            'from pathlib import Path; import sys; p=Path(sys.argv[1]); '
            'assert all(not q.is_symlink() for q in [p,*p.parents]), "symlink stop path"; '
            'p.parent.mkdir(parents=True,exist_ok=True); p.touch(); '
            'print("Stop requested; await player report for completion")',
            self.config.remote_root.rstrip('/') + '/controls/playback.stop'])
        return self._invoke(script, dry_run=dry_run, timeout=20)

    def _invoke(self, script: str, *, dry_run: bool, timeout: float | None, stream: bool = False,
                program_id: str = '') -> dict:
        command = self.config.ssh(script)
        if dry_run:
            return {'status': 'planned', 'command': command, 'note': 'No robot command sent'}
        if stream:
            return self._stream(command, program_id)
        try:
            result = self.run(command, check=True, timeout=timeout,
                              **({} if stream else {'capture_output': True, 'text': True}))
        except subprocess.CalledProcessError as error:
            raise RuntimeError('远端操作失败: ' + _process_error(error)) from error
        return {'status': 'remote_command_completed', 'exit_code': result.returncode,
                **({'output': result.stdout} if not stream else {}),
                'note': 'See runtime report for accepted commands and observed device feedback'}

    def _stream(self, command: list[str], program_id: str) -> dict:
        """Read SSH stdout continuously; the journal is updated before the next line."""
        from .robot_runtime import TelemetryJournal, utc_now
        journal = TelemetryJournal(self.telemetry)
        context = {'schema': 'vf-runtime-event-1', 'session_id': 'ssh-' + uuid4().hex,
                   'program_id': program_id, 'program_manifest_sha256': program_id,
                   'mode': 'live_ros2', 'elapsed_s': 0.0, 'duration_s': 0.0, 'host': self.config.host,
                   'source': 'ssh_transport', 'physical_execution_verified': False}

        def record(event):
            row = journal.append({**context, 'time_utc': utc_now(), **event,
                                  'host': self.config.host, 'received_utc': utc_now()})
            if self.on_event:
                try:
                    self.on_event(row)
                except Exception:
                    pass
            return row

        record({'event': 'connection_opened'})
        process = None
        tail = []
        final_event = None
        try:
            process = self.popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding='utf-8', errors='replace', bufsize=1)
            for line in process.stdout:
                line = line.rstrip('\r\n')
                tail = (tail + [line])[-12:]
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    event = None
                if isinstance(event, dict) and event.get('schema') == 'vf-runtime-event-1':
                    if program_id and event.get('program_id') != program_id:
                        raise RuntimeError('Robot telemetry identifies a different program manifest')
                    context.update({key: event[key] for key in (
                        'session_id', 'elapsed_s', 'duration_s', 'mode') if key in event})
                    record(event)
                    if event.get('event') in ('finished', 'failed'):
                        final_event = event
                else:
                    record({'event': 'transport_log', 'message': line[:4000]})
                try:
                    print(line, flush=True)
                except BrokenPipeError:
                    # The local debug journal keeps running if only its console disappears.
                    sys.stdout = open(__import__('os').devnull, 'w')
            code = process.wait()
            if code:
                raise RuntimeError(f'exit_code={code}; ' + '\n'.join(tail))
            if final_event is None:
                raise RuntimeError('SSH ended without a terminal robot telemetry event')
            record({'event': 'connection_closed', 'exit_code': code,
                    'status': final_event.get('status', 'unknown')})
            return {'status': 'remote_command_completed', 'exit_code': code,
                    'telemetry': str(self.telemetry), 'session_id': context['session_id'],
                    'runtime_status': final_event.get('status'),
                    'note': 'Live JSONL contains commands and actual HAL receipts; targets are not sensor measurements'}
        except (Exception, KeyboardInterrupt) as error:
            record({'event': 'connection_failed', 'status': 'failed', 'error': str(error)})
            raise
        finally:
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                if process.stdout:
                    process.stdout.close()


def _process_error(error: subprocess.CalledProcessError) -> str:
    pieces = []
    for value in (error.stdout, error.stderr):
        if value:
            pieces.append(value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value)
    return '\n'.join(pieces).strip() or f'exit_code={error.returncode}; see streamed runtime output'
