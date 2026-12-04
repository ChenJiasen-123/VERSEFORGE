import copy
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
import wave

from performance.body_program import compile_body_program
from performance.mouth_program import build_mouth_input, compile_mouth_program
from performance.preview_server import PreviewSnapshot, ProgramCatalog, make_preview_server, parse_range, waveform_peaks


def create_program(root, title='三轨测试', mouth=None):
    root.mkdir()
    (root / 'audio').mkdir()
    (root / 'tracks').mkdir()
    pcm = b'\0\x40' * 16000
    with wave.open(str(root / 'audio/robot.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
    poem = {'title': title, 'lines': ['一行诗']}
    body_input = {'clips': [], 'neck_owner': 'face'}
    anchors = {'program.start': 0, 'program.end': 1, 'line.1.start': 0}
    body = compile_body_program(body_input, anchors, 1)
    timeline = {'anchors': anchors, 'face': {'duration': 1, 'onsets': [0], 'cues': []}, 'body': body_input}
    assets = {
        'poem.json': poem,
        'timeline.json': timeline,
        'face_presets.json': {'neutral': [.5] * 32, 'presets': []},
        'tracks/face.json': {'frames': [{'t': i / 30, 'positions': [.5] * 32} for i in range(31)]},
        'tracks/body.json': body,
    }
    tracks = {'face': 'tracks/face.json', 'body': 'tracks/body.json'}
    if mouth is not None:
        timeline['mouth'] = mouth
        assets['tracks/mouth.json'] = compile_mouth_program(mouth, 1, 30)
        tracks['mouth'] = 'tracks/mouth.json'
    for name, data in assets.items():
        (root / name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    manifest = {'schema': 'vf-robot-program-1', 'title': poem['title'], 'duration_s': 1, 'fps': 30,
                'body_sha256': hashlib.sha256(json.dumps(poem['lines'], ensure_ascii=False).encode()).hexdigest(),
                'audio': {'path': 'audio/robot.wav', 'sample_rate': 16000, 'duration_s': 1,
                          'pcm_sha256': hashlib.sha256(pcm).hexdigest()},
                'hardware': {'reviewed_for_hardware': False, 'body_enabled': False},
                'tracks': tracks,
                'assets': {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in root.rglob('*') if p.is_file()}}
    (root / 'program_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')


class PreviewServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.program = cls.root / 'program'
        create_program(cls.program)
        cls.assets = cls.root / 'static'
        cls.assets.mkdir()
        for name in ('index.html', 'app.js', 'style.css', 'face-renderer.js', 'timeline-core.js', 'face.svg'):
            (cls.assets / name).write_text('public ' + name, encoding='utf-8')
        (cls.root / '.env').write_text('SECRET_MUST_NOT_LEAK')
        cls.catalog = cls.root / 'catalog'
        cls.catalog.mkdir()
        cls.runtime = cls.root / 'runtime'
        cls.runtime.mkdir()
        cls.server = make_preview_server(cls.program, 0, asset_root=cls.assets,
                                         programs_root=cls.catalog, runtime_root=cls.runtime)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(timeout=3)
        cls.temp.cleanup()

    def request(self, path, method='GET', headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        status, reply_headers, body = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return status, reply_headers, body

    def test_program_exposes_genuine_compiled_tracks_without_local_paths(self):
        status, headers, raw = self.request('/api/program')
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(data['poem']['lines'], ['一行诗'])
        self.assertEqual(len(data['program']['face']['frames']), 31)
        self.assertEqual(data['program']['body']['events'], [])
        self.assertNotIn('mouth', data['program'])  # old packages predate mouth events
        self.assertEqual(len(data['waveform']['peaks']), 1200)
        self.assertEqual(set(data['waveform']['peaks']), {.5})
        self.assertEqual(data['audio_url'], '/api/audio')
        self.assertNotIn(str(self.root).encode(), raw)
        self.assertNotIn(b'SECRET_MUST_NOT_LEAK', raw)
        self.assertNotIn('path', data['program']['audio'])
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')

    def test_optional_mouth_track_is_exposed_without_local_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'program'
            mouth = build_mouth_input(['一行诗'], {'line.1.start': 0}, None, 1.0)
            create_program(folder, title='口型节目', mouth=mouth)
            snapshot = PreviewSnapshot(folder)
            exposed = snapshot.payload['program']['mouth']
            self.assertEqual(exposed['schema_version'], 'vf-mouth-program-1')
            self.assertEqual(exposed['events'][0]['char'], '一')
            self.assertTrue(exposed['events'][0]['final'])
            raw = snapshot.json_bytes
            self.assertNotIn(str(folder).encode(), raw)
            self.assertIn(b'"mouth"', raw)

    def test_audio_full_head_and_single_seek_ranges(self):
        status, headers, full = self.request('/api/audio')
        self.assertEqual(status, 200)
        self.assertTrue(full.startswith(b'RIFF'))
        self.assertEqual(headers['Accept-Ranges'], 'bytes')
        status, head, body = self.request('/api/audio', 'HEAD')
        self.assertEqual(status, 200); self.assertEqual(body, b'')
        self.assertEqual(int(head['Content-Length']), len(full))
        for span, expected in [('bytes=0-19', full[:20]), ('bytes=44-', full[44:]),
                               ('bytes=-10', full[-10:]), ('bytes=0-9999999', full)]:
            with self.subTest(span=span):
                status, response_headers, body = self.request('/api/audio', headers={'Range': span})
                self.assertEqual(status, 206)
                self.assertEqual(body, expected)
                self.assertEqual(int(response_headers['Content-Length']), len(expected))
                self.assertTrue(response_headers['Content-Range'].endswith('/' + str(len(full))))
        status, headers, body = self.request('/api/audio', 'HEAD', {'Range': 'bytes=0-3'})
        self.assertEqual(status, 206); self.assertEqual(body, b'')
        self.assertEqual(headers['Content-Length'], '4')

    def test_unsatisfiable_malformed_and_multiple_ranges(self):
        size = len(self.server.snapshot.audio)
        for value in ('bytes=999999-', 'bytes=10-2', 'bytes=-0', 'bytes=-',
                      'items=0-2', 'bytes=0-2,4-6', 'bytes=NaN-2'):
            with self.subTest(value=value):
                status, headers, body = self.request('/api/audio', headers={'Range': value})
                self.assertEqual(status, 416)
                self.assertEqual(headers['Content-Range'], f'bytes */{size}')
                self.assertEqual(body, b'')
        status, _, body = self.request('/api/audio', headers={'Range': 'bytes=0-2', 'If-Range': 'wrong-etag'})
        self.assertEqual(status, 200)
        self.assertEqual(len(body), size)

    def test_exact_static_allowlist_and_no_write_or_remote_host(self):
        for path in ('/', '/app.js', '/style.css', '/face-renderer.js', '/timeline-core.js', '/face.svg'):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 200)
        for path in ('/.env', '/../.env', '/%2e%2e/.env', '/program_manifest.json', '/index.html', '/api/robot', '/unknown'):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b'SECRET_MUST_NOT_LEAK', body)
        self.assertEqual(self.request('/api/program', headers={'Host': 'external.example'})[0], 403)
        self.assertEqual(self.request('/api/program', 'POST')[0], 405)
        status, _, body = self.request('/health')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['application'], 'VF-Preview')

    def test_verified_metadata_required_and_tampered_audio_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'program'
            create_program(folder)
            audio = folder / 'audio/robot.wav'
            audio.write_bytes(audio.read_bytes() + b'tampered')
            with self.assertRaises(ValueError):
                PreviewSnapshot(folder)
            catalog = ProgramCatalog(folder, Path(temp))
            self.assertEqual(catalog.refresh()['programs'], [])

    def test_waveform_and_range_helpers_edge_cases(self):
        self.assertEqual(waveform_peaks(b'\0\x80\xff\x7f', 2), [1, .999969])
        self.assertEqual(parse_range('bytes=-999', 10), (0, 9))
        with self.assertRaises(ValueError):
            waveform_peaks(b'\0')

    def test_catalog_refresh_and_hash_ids_select_frozen_programs(self):
        status, _, raw = self.request('/api/programs')
        self.assertEqual(status, 200)
        before = json.loads(raw)
        self.assertEqual(len(before['programs']), 1)
        second = self.catalog / 'fresh-program'
        create_program(second, title='新生成节目')
        invalid = self.catalog / 'half-written'
        invalid.mkdir(); (invalid / 'program_manifest.json').write_text('{broken')
        status, _, raw = self.request('/api/programs')
        after = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(len(after['programs']), 2)
        entry = next(item for item in after['programs'] if item['title'] == '新生成节目')
        self.assertEqual(len(entry['id']), 64)
        status, _, raw = self.request('/api/program?id=' + entry['id'])
        program = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(program['program']['title'], '新生成节目')
        self.assertEqual(program['program_id'], entry['id'])
        self.assertEqual(program['audio_url'], '/api/audio?id=' + entry['id'])
        status, _, original_audio = self.request(program['audio_url'])
        self.assertEqual(status, 200)
        (second / 'audio/robot.wav').write_bytes(b'changed-on-disk')
        self.assertEqual(self.request(program['audio_url'])[2], original_audio)
        # Invalid replacement is not advertised as a newly valid package.
        listed = json.loads(self.request('/api/programs')[2])['programs']
        self.assertFalse(any(item['id'] == entry['id'] for item in listed))
        for identity in ('../.env', '/etc/passwd', '%2e%2e%2f.env', '', 'a' * 64):
            with self.subTest(identity=identity):
                self.assertEqual(self.request('/api/program?id=' + identity)[0], 404)
                self.assertEqual(self.request('/api/audio?id=' + identity)[0], 404)
        self.assertEqual(self.request('/api/program?id=a&id=b')[0], 404)

    def test_runtime_cursor_partial_lines_and_modes_are_not_sensor_feedback(self):
        path = self.runtime / 'telemetry.jsonl'
        identity = self.server.snapshot.program_id
        now = datetime.now(timezone.utc)
        def event(kind='progress', mode='dry_run', seconds_ago=0):
            return {'schema': 'vf-runtime-event-1', 'event': kind, 'session_id': 's1',
                    'program_id': identity, 'mode': mode,
                    'time_utc': (now - timedelta(seconds=seconds_ago)).isoformat(),
                    'elapsed_s': .3, 'duration_s': 1, 'source': 'robot_runtime',
                    'physical_execution_verified': True}
        path.write_text(json.dumps(event()) + '\n', encoding='utf-8')
        data = json.loads(self.request('/api/runtime?after=0')[2])
        self.assertEqual(data['status'], 'dry_run')
        self.assertEqual(data['session']['program_id'], identity)
        self.assertFalse(data['events'][0]['physical_execution_verified'])
        self.assertFalse(data['session']['physical_execution_verified'])
        cursor = data['cursor']
        line = json.dumps(event(mode='live_ros2'))
        with path.open('a', encoding='utf-8') as output:
            output.write(line[:20])
        pending = json.loads(self.request('/api/runtime?after=' + str(cursor))[2])
        self.assertEqual(pending['events'], [])
        self.assertEqual(pending['cursor'], cursor)
        with path.open('a', encoding='utf-8') as output:
            output.write(line[20:] + '\n')
        fresh = json.loads(self.request('/api/runtime?after=' + str(cursor))[2])
        self.assertEqual(fresh['status'], 'live')
        self.assertEqual(len(fresh['events']), 1)
        with path.open('a', encoding='utf-8') as output:
            output.write(json.dumps(event(seconds_ago=10)) + '\n')
        stale = json.loads(self.request('/api/runtime?after=0')[2])
        self.assertEqual(stale['status'], 'stale')
        self.assertTrue(stale['session']['stale'])
        path.write_text(json.dumps(event('finished')) + '\n', encoding='utf-8')
        finished = json.loads(self.request('/api/runtime?after=' + str(fresh['cursor']))[2])
        self.assertTrue(finished['reset'])
        self.assertTrue(finished['session']['finished'])
        self.assertEqual(finished['status'], 'idle')
        for cursor in ('-1', '1.2', '../.env', '0&after=2'):
            self.assertEqual(self.request('/api/runtime?after=' + cursor)[0], 400)
        path.unlink()
        self.assertIsNone(json.loads(self.request('/api/runtime')[2])['session'])

    def test_empty_catalog_can_start_and_load_first_new_program(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            catalog = ProgramCatalog(root / 'not-created-yet', root)
            self.assertIsNone(catalog.refresh()['default_id'])
            with self.assertRaises(KeyError):
                catalog.get()
            create_program(root / 'first', title='第一个新节目')
            listing = catalog.refresh()
            self.assertEqual(len(listing['programs']), 1)
            self.assertEqual(catalog.get().payload['program']['title'], '第一个新节目')

            second_dir = root / 'second'
            create_program(second_dir, title='第二个新节目')
            second_id = catalog.set_default(second_dir)
            refreshed = catalog.refresh()
            self.assertEqual(refreshed['default_id'], second_id)
            self.assertEqual(catalog.get().payload['program']['title'], '第二个新节目')


if __name__ == '__main__':
    unittest.main()
