"""Read-only loopback preview of an already verified three-track program."""
from __future__ import annotations

import array
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import sys
import threading
from urllib.parse import parse_qs, urlsplit

from .program import file_hash, load_program, read_json, wav_data


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROGRAM = ROOT / 'var/programs/jianggan-native-v1'
DEFAULT_PROGRAMS_ROOT = ROOT / 'var/programs'
DEFAULT_RUNTIME_ROOT = ROOT / 'var/runtime'
ASSET_ROOT = Path(__file__).resolve().parent / 'preview_web'
STATIC_FILES = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/body-renderer.js': ('body-renderer.js', 'text/javascript; charset=utf-8'),
    '/body-calibration.js': ('body-calibration.js', 'text/javascript; charset=utf-8'),
    '/robot-body-renderer.js': ('robot-body-renderer.js', 'text/javascript; charset=utf-8'),
    '/robot-body-model.json': ('robot-body-model.json', 'application/json; charset=utf-8'),
    '/body-rig-3d.js': ('body-rig-3d.js', 'text/javascript; charset=utf-8'),
    '/body-model-3d.js': ('body-model-3d.js', 'text/javascript; charset=utf-8'),
    '/robot-head-texture.jpg': ('robot-head-texture.jpg', 'image/jpeg'),
    '/robot-head-albedo.jpg': ('robot-head-albedo.jpg', 'image/jpeg'),
    '/robot-face-fit.jpg': ('robot-face-fit.jpg', 'image/jpeg'),
    '/robot-face-geometry.json': ('robot-face-geometry.json', 'application/json; charset=utf-8'),
    '/robot-hand-geometry.json': ('robot-hand-geometry.json', 'application/json; charset=utf-8'),
    '/hand-surface.js': ('hand-surface.js', 'text/javascript; charset=utf-8'),
    '/vendor/WEBXR-HAND-LICENSE.txt': ('vendor/WEBXR-HAND-LICENSE.txt', 'text/plain; charset=utf-8'),
    '/vendor/three.module.js': ('vendor/three.module.js', 'text/javascript; charset=utf-8'),
    '/vendor/GLTFExporter.js': ('vendor/GLTFExporter.js', 'text/javascript; charset=utf-8'),
    '/vendor/GLTFLoader.js': ('vendor/GLTFLoader.js', 'text/javascript; charset=utf-8'),
    '/vendor/BufferGeometryUtils.js': ('vendor/BufferGeometryUtils.js', 'text/javascript; charset=utf-8'),
    '/vendor/OrbitControls.js': ('vendor/OrbitControls.js', 'text/javascript; charset=utf-8'),
    '/vendor/RoomEnvironment.js': ('vendor/RoomEnvironment.js', 'text/javascript; charset=utf-8'),
    '/robot-native10.glb': ('robot-native10.glb', 'model/gltf-binary'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/face-renderer.js': ('face-renderer.js', 'text/javascript; charset=utf-8'),
    '/robot-face-renderer.js': ('robot-face-renderer.js', 'text/javascript; charset=utf-8'),
    '/robot-reference.jpg': ('robot-reference.jpg', 'image/jpeg'),
    '/timeline-core.js': ('timeline-core.js', 'text/javascript; charset=utf-8'),
    '/face.svg': ('face.svg', 'image/svg+xml'),
}
for _phase in ('low','probe-low','return','probe-high','high'):
    STATIC_FILES['/robot-body-'+_phase+'.png']=('robot-body-'+_phase+'.png','image/png')
for _phase in ('low','return','high'):
    STATIC_FILES['/robot-body-surface-'+_phase+'.jpg']=('robot-body-surface-'+_phase+'.jpg','image/jpeg')
for _channel in (3,9):
    for _value in ('0','0p35','0p65','1'):
        _name=f'robot-body-wrist-{_channel}-{_value}.jpg'
        STATIC_FILES['/'+_name]=(_name,'image/jpeg')


def waveform_peaks(pcm: bytes, bins: int = 1200) -> list[float]:
    """Per-bin absolute PCM peaks, normalized against signed 16-bit full scale."""
    if type(bins) is not int or not 1 <= bins <= 10000 or not pcm or len(pcm) % 2:
        raise ValueError('Invalid waveform input')
    samples = array.array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    count = min(bins, len(samples))
    return [round(max(abs(v) for v in samples[i * len(samples) // count:(i + 1) * len(samples) // count]) / 32768, 6)
            for i in range(count)]


class PreviewSnapshot:
    """Freeze all execution assets at startup, including audio, to avoid mid-play drift."""

    def __init__(self, program_directory: Path):
        self.directory = Path(program_directory).resolve()
        program = load_program(self.directory)
        self.program_id = file_hash(self.directory / 'program_manifest.json')
        def verified_json(name):
            expected = program['assets'].get(name)
            path = self.directory / name
            if expected is None or path.is_symlink() or file_hash(path) != expected:
                raise ValueError('Preview metadata is not a verified program asset: ' + name)
            return read_json(path)
        poem = verified_json('poem.json')
        timeline = verified_json('timeline.json')
        presets = verified_json('face_presets.json')
        audio_path = Path(program['audio']['path'])
        self.audio = audio_path.read_bytes()
        # Re-read the bytes that are actually served, not a mutable file path later.
        expected_audio = next((digest for name, digest in program['assets'].items()
                               if (self.directory / name).resolve() == audio_path.resolve()), None)
        self.audio_etag = '"' + hashlib.sha256(self.audio).hexdigest() + '"'
        if expected_audio is None or self.audio_etag.strip('"') != expected_audio:
            raise ValueError('Preview audio checksum changed during startup')
        pcm, metadata = wav_data(audio_path)
        if metadata['pcm_sha256'] != program['audio']['pcm_sha256']:
            raise ValueError('Preview PCM differs from program')
        public_program = {name: copy.deepcopy(program[name]) for name in
                          ('schema', 'title', 'duration_s', 'fps', 'body_sha256', 'face', 'body', 'hardware')}
        public_program["head_control_mode"] = program.get("head_control_mode", "legacy_scripted")
        motion = (program.get('provenance') or {}).get('motion_reference')
        if motion is not None:
            # Expose amplitude metadata, never server filesystem provenance.
            public_program['provenance'] = {'motion_reference': copy.deepcopy(motion)}
        if program.get('mouth') is not None:
            # Old packages predate mouth events; the client treats them as absent.
            public_program['mouth'] = copy.deepcopy(program['mouth'])
        public_program['audio'] = {key: program['audio'][key] for key in
                                   ('sample_rate', 'duration_s', 'pcm_sha256')}
        self.payload = {
            'program': public_program, 'poem': poem, 'timeline': timeline,
            'face_presets': presets,
            'waveform': {'peaks': waveform_peaks(pcm), 'duration_s': metadata['duration_s'],
                         'sample_rate': metadata['sample_rate']},
            'audio_url': '/api/audio', 'program_id': self.program_id,
        }
        self.json_bytes = json.dumps(self.payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(self.json_bytes) > 16 * 1024 * 1024:
            raise ValueError('Preview program JSON exceeds 16 MiB')


class ProgramCatalog:
    """Discover only validated packages; clients use hashes, never filesystem paths."""

    def __init__(self, default_directory, programs_root):
        self.root = Path(programs_root).resolve()
        self.lock = threading.RLock()
        self.default_directory = Path(default_directory).resolve()
        self.default_id = None
        self.snapshots = {}
        try:
            default = PreviewSnapshot(self.default_directory)
            self.default_id = default.program_id
            self.snapshots[default.program_id] = default
        except (OSError, ValueError, KeyError, TypeError):
            pass  # A generic preview can start before the first valid program exists.

    def _directory_sig(self, directory: Path, asset_names=()) -> tuple:
        names = ['program_manifest.json', *sorted(asset_names)]
        sig = []
        for rel in names:
            target = (directory / rel)
            st = target.stat()
            sig.append((rel, st.st_mtime_ns, st.st_size))
        return tuple(sig)

    def set_default(self, directory: Path) -> str | None:
        resolved = Path(directory).resolve()
        if any(part.is_symlink() for part in [resolved, *resolved.parents]):
            return None
        with self.lock:
            manifest_path = resolved / 'program_manifest.json'
            snapshot = None
            if manifest_path.is_file() and not manifest_path.is_symlink():
                try:
                    identity = file_hash(manifest_path)
                    cached = self.snapshots.get(identity)
                    if cached is not None:
                        asset_names = getattr(cached, '_asset_names', ())
                        if self._directory_sig(resolved, asset_names) == getattr(cached, '_dir_sig', None):
                            snapshot = cached
                except OSError:
                    snapshot = None
            if snapshot is None:
                snapshot = PreviewSnapshot(resolved)
                try:
                    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                    asset_names = tuple(manifest.get('assets', {}).keys())
                    snapshot._asset_names = asset_names
                    snapshot._dir_sig = self._directory_sig(resolved, asset_names)
                except (OSError, ValueError, TypeError):
                    pass
                self.snapshots[snapshot.program_id] = snapshot
            self.default_directory = resolved
            self.default_id = snapshot.program_id
            return snapshot.program_id

    def refresh(self):
        entries = {}
        candidates = [self.default_directory]
        if self.root.is_dir():
            # Path.rglob does not traverse directory symlinks; explicitly reject
            # symlinked ancestors as well before reading a discovered package.
            candidates += sorted(p.parent for p in self.root.rglob('program_manifest.json'))
        with self.lock:
            for directory in candidates:
                if any(part.is_symlink() for part in [directory, *directory.parents]):
                    continue
                try:
                    manifest_path = directory / 'program_manifest.json'
                    if not manifest_path.is_file() or manifest_path.is_symlink():
                        continue
                    identity = file_hash(manifest_path)
                    snapshot = self.snapshots.get(identity)
                    if snapshot is not None:
                        asset_names = getattr(snapshot, '_asset_names', None)
                        dir_sig = getattr(snapshot, '_dir_sig', None)
                        if asset_names is None or dir_sig is None or self._directory_sig(directory, asset_names) != dir_sig:
                            load_program(directory)
                            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                            asset_names = tuple(manifest.get('assets', {}).keys())
                            snapshot._asset_names = asset_names
                            snapshot._dir_sig = self._directory_sig(directory, asset_names)
                    else:
                        snapshot = PreviewSnapshot(directory)
                        identity = snapshot.program_id
                        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                        asset_names = tuple(manifest.get('assets', {}).keys())
                        snapshot._asset_names = asset_names
                        snapshot._dir_sig = self._directory_sig(directory, asset_names)
                        self.snapshots[identity] = snapshot
                    meta = snapshot.payload['program']
                    entries[identity] = {
                        'id': identity, 'title': meta['title'],
                        'duration_s': meta['duration_s'], 'fps': meta['fps'],
                        'reviewed_for_hardware': bool(meta.get('hardware', {}).get('reviewed_for_hardware')),
                    }
                    if self.default_id is None:
                        self.default_id = identity
                except (OSError, ValueError, KeyError, TypeError):
                    continue  # A half-written or invalid package is not a program.
        return {'programs': list(entries.values()), 'default_id': self.default_id}

    def get(self, identity=None):
        if identity is None and self.default_id is None:
            self.refresh()
        identity = self.default_id if identity is None else identity
        if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{64}', identity):
            raise KeyError('Unknown program id')
        with self.lock:
            snapshot = self.snapshots.get(identity)
            if snapshot is None:
                self.refresh()
                snapshot = self.snapshots.get(identity)
            if snapshot is None:
                raise KeyError('Unknown program id')
            return snapshot


class RuntimeJournal:
    """Read real local runtime records. Fresh telemetry is not measured motion."""

    MAX_READ = 2 * 1024 * 1024
    STALE_AFTER_S = 5.0

    def __init__(self, runtime_root):
        self.path = Path(runtime_root).resolve() / 'telemetry.jsonl'

    def _read(self, after):
        if self.path.is_symlink():
            return [], 0, False, False
        try:
            with self.path.open('rb') as stream:
                size = stream.seek(0, 2)
                reset = after > size
                start = 0 if reset else after
                truncated = start == 0 and size > self.MAX_READ
                if truncated:
                    start = size - self.MAX_READ
                if start:
                    stream.seek(start - 1)
                    if stream.read(1) != b'\n':
                        stream.readline(self.MAX_READ)
                        start = stream.tell()
                stream.seek(start)
                data = stream.read(self.MAX_READ)
        except OSError:
            return [], 0, False, False
        last = data.rfind(b'\n')
        if last < 0:
            return [], start, truncated, reset
        cursor = start + last + 1
        events = []
        for raw in data[:last + 1].splitlines():
            if len(raw) > 128 * 1024:
                continue
            try:
                row = json.loads(raw)
                if (not isinstance(row, dict) or row.get('schema') != 'vf-runtime-event-1'
                        or not isinstance(row.get('event'), str)
                        or not isinstance(row.get('session_id'), str)
                        or not re.fullmatch('[0-9a-f]{64}', str(row.get('program_id', '')))
                        or row.get('mode') not in ('live_ros2', 'dry_run')):
                    continue
                datetime.fromisoformat(row['time_utc'].replace('Z', '+00:00'))
                for field in ('elapsed_s', 'duration_s'):
                    number = row[field]
                    if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) or number < 0:
                        raise ValueError('Invalid runtime time')
                # The server cannot establish physical execution independently.
                row['physical_execution_verified'] = False
                events.append(row)
            except (ValueError, KeyError, TypeError, UnicodeError):
                continue
        return events, cursor, truncated, reset

    def read(self, after=0):
        if type(after) is not int or after < 0:
            raise ValueError('Runtime cursor must be a nonnegative byte offset')
        events, cursor, truncated, reset = self._read(after)
        # A new browser can ask at the current offset and still needs a current
        # session summary. The bounded tail is independent of its event cursor.
        try:
            tail_at = max(0, self.path.stat().st_size - self.MAX_READ)
        except OSError:
            tail_at = 0
        tail, _, _, _ = self._read(tail_at)
        session = None
        status = 'idle'
        if tail:
            row = tail[-1]
            stamp = row.get('received_utc') or row['time_utc']
            try:
                then = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                if then.tzinfo is None:
                    then = then.replace(tzinfo=timezone.utc)
                age = max(0, (datetime.now(timezone.utc) - then).total_seconds())
            except (TypeError, ValueError):
                age = float('inf')
            finished = row['event'] in ('finished', 'failed', 'stopped', 'connection_closed', 'connection_failed')
            stale = age > self.STALE_AFTER_S
            status = 'stale' if stale else 'idle' if finished else 'dry_run' if row['mode'] == 'dry_run' else 'live'
            session = {name: row[name] for name in ('session_id', 'program_id', 'mode', 'elapsed_s', 'duration_s', 'time_utc')}
            session.update(last_event=row['event'], stale=stale, finished=finished,
                           age_s=round(age, 3) if math.isfinite(age) else None,
                           physical_execution_verified=False, source=row.get('source', 'robot_runtime'))
            if 'status' in row:
                session['status'] = row['status']
        return {'events': events, 'cursor': cursor, 'status': status, 'session': session,
                'stale_after_s': self.STALE_AFTER_S, 'truncated': truncated, 'reset': reset,
                'note': 'Telemetry and commanded targets only; no measured actuator position is inferred.'}


def parse_range(value: str, length: int) -> tuple[int, int]:
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', value.strip())
    if not match or not any(match.groups()):
        raise ValueError('Only a single bytes range is supported')
    first, last = match.groups()
    if not first:
        suffix = int(last)
        if suffix <= 0:
            raise ValueError('Suffix range is empty')
        return max(0, length - suffix), length - 1
    start = int(first)
    end = min(int(last), length - 1) if last else length - 1
    if start >= length or end < start:
        raise ValueError('Range is outside audio')
    return start, end


class PreviewHandler(BaseHTTPRequestHandler):
    server_version = 'VF-Preview'

    def log_message(self, *_):
        pass

    def send(self, status, body=b'', content_type='application/json; charset=utf-8', *, extra=None, head=False):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        origins=getattr(self.server,'embedding_origins',())
        if not origins:self.send_header('X-Frame-Options', 'DENY')
        ancestors=' '.join(origins) if origins else "'none'"
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self'; img-src 'self' data: blob:; connect-src 'self' blob:; object-src 'none'; frame-ancestors "+ancestors+"; base-uri 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Browser seeking can cancel an earlier audio response.

    def valid_host(self):
        return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}

    def do_HEAD(self):
        self.serve(head=True)

    def do_GET(self):
        self.serve()

    def serve(self, head=False):
        if not self.valid_host():
            return self.send(403, {'error': '仅允许本机预览。'}, head=head)
        target = urlsplit(self.path)
        path = target.path
        query = parse_qs(target.query, keep_blank_values=True)
        snapshot = self.server.snapshot
        if path == '/health':
            try:
                snapshot = self.server.catalog.get()
            except KeyError:
                snapshot = None
            runtime_status = 'idle'
            try:
                runtime_status = self.server.runtime_journal.read(0).get('status', 'idle')
            except Exception:
                pass
            return self.send(200, {'application': 'VF-Preview', 'protocol': 1,
                                  'program_id': snapshot.program_id if snapshot else None,
                                  'title': snapshot.payload['program']['title'] if snapshot else None,
                                  'programs_root': str(self.server.catalog.root),
                                  'runtime_root': str(self.server.runtime_journal.path.parent),
                                  'programs_count': len(self.server.catalog.snapshots),
                                  'runtime_status': runtime_status}, head=head)
        if path == '/api/program':
            try:
                identities = query.get('id', [None])
                if len(identities) != 1:
                    raise KeyError('Duplicate program id')
                snapshot = self.server.catalog.get(identities[0])
            except KeyError:
                return self.send(404, {'error': '未找到有效节目。'}, head=head)
            if identities[0] is None:
                return self.send(200, snapshot.json_bytes, head=head)
            return self.send(200, {**snapshot.payload, 'audio_url': '/api/audio?id=' + snapshot.program_id}, head=head)
        if path == '/api/programs':
            return self.send(200, self.server.catalog.refresh(), head=head)
        if path == '/api/runtime':
            try:
                cursors = query.get('after', ['0'])
                if len(cursors) != 1 or not re.fullmatch('[0-9]{1,18}', cursors[0]):
                    raise ValueError('Invalid cursor')
                data = self.server.runtime_journal.read(int(cursors[0]))
            except ValueError:
                return self.send(400, {'error': '遥测游标无效。'}, head=head)
            return self.send(200, data, head=head)
        if path == '/api/audio':
            try:
                identities = query.get('id', [None])
                if len(identities) != 1:
                    raise KeyError('Duplicate program id')
                snapshot = self.server.catalog.get(identities[0])
            except KeyError:
                return self.send(404, {'error': '未找到有效节目。'}, head=head)
            audio = snapshot.audio
            headers = {'Accept-Ranges': 'bytes', 'ETag': snapshot.audio_etag}
            value = self.headers.get('Range')
            if value and self.headers.get('If-Range', snapshot.audio_etag) == snapshot.audio_etag:
                try:
                    first, last = parse_range(value, len(audio))
                except ValueError:
                    headers['Content-Range'] = f'bytes */{len(audio)}'
                    return self.send(416, b'', 'audio/wav', extra=headers, head=head)
                headers['Content-Range'] = f'bytes {first}-{last}/{len(audio)}'
                return self.send(206, audio[first:last + 1], 'audio/wav', extra=headers, head=head)
            return self.send(200, audio, 'audio/wav', extra=headers, head=head)
        asset = STATIC_FILES.get(path)
        if asset:
            filename, content_type = asset
            file = self.server.asset_root / filename
            if file.is_file() and not file.is_symlink():
                return self.send(200, file.read_bytes(), content_type, head=head)
        return self.send(404, {'error': '未找到预览资源。'}, head=head)

    def do_POST(self):
        self.send(405, {'error': '预览只支持读取，不会修改节目或连接机器人。'},
                  extra={'Allow': 'GET, HEAD'})


def make_preview_server(program_directory=DEFAULT_PROGRAM, port=8766, *, asset_root=ASSET_ROOT,
                        programs_root=DEFAULT_PROGRAMS_ROOT, runtime_root=DEFAULT_RUNTIME_ROOT,embedding_origins=()):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError('Invalid preview port')
    catalog = ProgramCatalog(Path(program_directory), programs_root)
    server = ThreadingHTTPServer(('127.0.0.1', port), PreviewHandler)
    server.daemon_threads = True
    server.catalog = catalog
    try:
        server.snapshot = catalog.get()
    except KeyError:
        server.snapshot = None
    server.runtime_journal = RuntimeJournal(runtime_root)
    server.asset_root = Path(asset_root).resolve()
    from urllib.parse import urlsplit
    for origin in embedding_origins:
        parsed=urlsplit(origin)
        if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}',origin) or parsed.port is None or not 1<=parsed.port<=65535:
            server.server_close();raise ValueError('Embedding requires an explicit loopback origin')
    server.embedding_origins=tuple(embedding_origins)
    return server
