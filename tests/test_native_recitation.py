import hashlib
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'recitation/scripts'))
from common import asset_path, read_json, validate_plan, voice_config
from native_engine import assemble, write_pcm
from serve import make_server, request_plan


class NativeRecitationTests(unittest.TestCase):
    def test_http_success_returns_downloadable_wav(self):
        class FakeModel:
            def render(self, plan, directory, fresh=False):
                write_pcm(directory / 'performance.wav', array.array('h', [1000] * 2205), 22050)
                return {'duration_seconds': .1}
        with tempfile.TemporaryDirectory() as folder:
            server = make_server('127.0.0.1', 0, FakeModel(), folder, 'test-secret')
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f'http://127.0.0.1:{server.server_port}'
            headers = {'Authorization': 'Bearer test-secret', 'Content-Type': 'application/json'}
            try:
                request = urllib.request.Request(base + '/synthesize', b'{"text":"sample"}', headers=headers)
                with urllib.request.urlopen(request, timeout=3) as response:
                    result = json.load(response)
                with urllib.request.urlopen(urllib.request.Request(base + result['audio_url'], headers=headers), timeout=3) as response:
                    self.assertEqual(response.headers['Content-Type'], 'audio/wav')
                    self.assertEqual(response.read(4), b'RIFF')
                self.assertEqual(result['voice'], 'xiamu-poetry')
            finally:
                server.shutdown(); server.server_close(); worker.join(timeout=3)

    def test_only_approved_voice_and_registers_are_accepted(self):
        self.assertEqual(voice_config()['id'], 'xiamu-poetry')
        with self.assertRaises(ValueError):
            validate_plan({'voice': 'other', 'lines': [{'text': '诗'}]})
        with self.assertRaises(ValueError):
            validate_plan({'lines': [{'text': '诗', 'register': 'other-speaker'}]})
        with self.assertRaises(ValueError):
            asset_path('../outside.wav')

    def test_approved_replay_is_byte_identical(self):
        plan = read_json(ROOT / 'recitation/configs/jianggan.json')
        takes = [asset_path(line['approved_audio']) for line in plan['lines']]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'performance.wav'
            report = assemble(plan, takes, output)
            expected = ROOT / 'recitation/audio/jianggan-approved.wav'
            self.assertEqual(hashlib.sha256(output.read_bytes()).digest(),
                             hashlib.sha256(expected.read_bytes()).digest())
            self.assertEqual(report['clipped_samples'], 0)

    def test_http_cannot_override_speaker_or_read_a_cached_file(self):
        for field in ('speaker', 'approved_audio', 'reuse_approved'):
            with self.assertRaises(ValueError):
                request_plan({'lines': [{'text': '诗', field: 'outside.wav'}]})
        plan = request_plan({'text': '一\n二\n三\n四'})
        self.assertEqual([x['expression'] for x in plan['lines']],
                         ['opening', 'development', 'turn', 'closing'])

    def test_authenticated_http_rejects_unauthorized_and_invalid_jobs(self):
        class NoModel:
            def render(self, *args, **kwargs):
                raise AssertionError('Invalid jobs must never reach the model')
        with tempfile.TemporaryDirectory() as folder:
            server = make_server('127.0.0.1', 0, NoModel(), folder, 'test-secret')
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            url = f'http://127.0.0.1:{server.server_port}/synthesize'
            try:
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(urllib.request.Request(url, b'{"text":"x"}'), timeout=3)
                self.assertEqual(error.exception.code, 401)
                request = urllib.request.Request(url, b'{"lines":[{"text":"x","speaker":"z"}]}',
                                                 headers={'Authorization': 'Bearer test-secret'})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
