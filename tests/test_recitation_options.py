import copy
import json
import time
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from performance.recitation_options import normalize_options, request_payload, public_options
from tests import test_all_in_one_console as console_tests
from tests.test_audio_auditions import fake_batch


class RecitationOptionsTests(unittest.TestCase):
    def test_atomic_batch_publication_retries_windows_reader_lock(self):
        from performance.audio_auditions import write
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/'batch.json'
            target.write_text('{"status":"running"}', encoding='utf-8')
            original_replace = Path.replace
            attempts = []
            def replace(source, destination):
                attempts.append(source)
                if len(attempts) < 3:
                    raise PermissionError('reader holds file')
                return original_replace(source, destination)
            with patch.object(Path, 'replace', replace):
                write(target, {'status': 'completed'})
            self.assertEqual(json.loads(target.read_text())['status'], 'completed')
            self.assertEqual(len(attempts), 3)

    def test_server_function_receipt_handles_dictionary_segments(self):
        from performance.recitation_audio import GENERATE
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root/'recitation.py'
            script.write_text('def generate(request, out):\n    return {"params": request["overrides"]}\n', encoding='utf-8')
            payload = request_payload(['海风'], {'voice': 'dongqing'})
            request = root/'request.json'
            request.write_text(json.dumps(payload), encoding='utf-8')
            run = subprocess.run([sys.executable, '-c', GENERATE, str(script), str(request), str(root/'take')],
                                 capture_output=True, text=True, encoding='utf-8', check=True)
            result = json.loads(run.stdout)
            self.assertEqual(result['segments'], ['海风'])
            self.assertEqual(result['params'], payload['overrides'])

    def test_preset_controls_map_to_server_request(self):
        opt = normalize_options({'voice': 'dongqing', 'emotion': '轻快', 'speed': '快',
                                 'candidate_count': 2, 'emo_alpha': .6, 'duration_factor': 1.5})
        request = request_payload(['春风来了', '山色正好'], opt)
        self.assertEqual(request['voice'], 'dongqing')
        self.assertEqual(request['overrides']['duration_factor'], 1.5)
        self.assertEqual(request['overrides']['emo_alpha'], .6)
        self.assertEqual(request['overrides']['gain'], .75)
        self.assertNotIn('loudness_lufs', request['overrides'])
        self.assertEqual(request['overrides']['segments'][0], {'text': '春风来了', 'gap': .06})
        self.assertNotIn('spk_audio_prompt', request['overrides'])
        self.assertEqual({v['id'] for v in public_options()['voices']}, {'xiamu', 'dongqing'})

    def test_invalid_or_arbitrary_paths_are_rejected(self):
        for value in [{'voice': 'unknown'}, {'voice': []}, {'model_dir': '/tmp/other'},
                      {'spk_audio_prompt': '/secret'}, {'candidate_count': True},
                      {'candidate_count': 4}, {'emo_alpha': float('nan')},
                      {'emo_alpha': 2}, {'duration_factor': 1.1}, {'gain': 2}, {'gain': float('nan')}, {'loudness_lufs': -23}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_options(value)


class AudioSettingsRoutesTests(unittest.TestCase):
    setUp = console_tests.AllInOneConsoleTests.setUp
    tearDown = console_tests.AllInOneConsoleTests.tearDown
    request = console_tests.AllInOneConsoleTests.request
    create = console_tests.AllInOneConsoleTests.create

    def test_saved_import_restores_dongqing_without_generating_audio(self):
        from performance.audio_auditions import write, fingerprint
        from performance.recitation_options import PIPELINE_REVISION
        job = self.create()
        poem = {'title': '录音', 'lines': ['海风吹来']}
        batch_id = 'b'*32
        root = self.server.studio.auditions.root/batch_id
        root.mkdir(parents=True)
        candidate = next(fake_batch(poem, root))
        report_path = root/'cand001/audio_report.json'
        report = json.loads(report_path.read_text())
        report['voice'] = 'dongqing'
        report_path.write_text(json.dumps(report))
        write(root/'batch.json', {'id': batch_id, 'job_id': job['id'], 'status': 'completed',
                                 'poem_sha256': fingerprint(poem), 'candidates': [candidate],
                                 'pipeline_revision': PIPELINE_REVISION,
                                 'settings': normalize_options({'voice': 'dongqing'})})
        self.server.studio.update(job['id'], 'completed', {'source': 'user_import', 'poem': poem,
                                                         'imported_audio_batch_id': batch_id})
        with patch('performance.audio_auditions.render_configured_batch') as renderer:
            status, body, _ = self.request('GET', '/api/jobs/'+job['id']+'/saved-audio')
            self.assertEqual(status, 200)
            self.assertEqual(body['batch']['id'], batch_id)
            self.assertEqual(body['batch']['settings']['voice'], 'dongqing')
            renderer.assert_not_called()

    def wait_batch(self, identity):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            _, data, _ = self.request('GET', '/api/audio-batches/'+identity)
            if data['status'] != 'running':
                return data
            time.sleep(.02)
        self.fail('audio batch did not finish: '+repr(data))

    def test_settings_reach_renderer_and_are_part_of_cache_identity(self):
        job = self.create()
        calls = []

        def render(poem, folder, options):
            calls.append(copy.deepcopy(options))
            for row in fake_batch(poem, folder):
                if int(row['id'][-1]) > options['candidate_count']:
                    break
                report_path = folder/row['id']/'audio_report.json'
                report = json.loads(report_path.read_text())
                report['voice'] = 'dongqing' if options['voice']=='dongqing' else 'xiamu-poetry'
                report_path.write_text(json.dumps(report))
                yield {**row, 'settings': options}

        endpoint = '/api/jobs/'+job['id']+'/audio-batch'
        options = {'voice': 'dongqing', 'emotion': '力量', 'speed': '快',
                   'candidate_count': 1, 'emo_alpha': .65}
        with patch('performance.cangwu_audio.enabled', return_value=True), patch(
                'performance.audio_auditions.render_configured_batch', side_effect=render):
            _, first, _ = self.request('POST', endpoint, {'candidate_id': 'Gen04-2', 'audio_settings': options})
            done = self.wait_batch(first['id'])
            self.assertEqual(done['status'], 'completed', done)
            self.assertEqual(done['settings']['voice'], 'dongqing')
            self.assertEqual(calls[0]['emo_alpha'], .65)
            _, same, _ = self.request('POST', endpoint, {'candidate_id': 'Gen04-2', 'audio_settings': options})
            self.assertEqual(first['id'], same['id'])
            changed = {**options, 'voice': 'xiamu'}
            _, second, _ = self.request('POST', endpoint, {'candidate_id': 'Gen04-2', 'audio_settings': changed})
            self.assertNotEqual(first['id'], second['id'])
            self.assertEqual(self.wait_batch(second['id'])['status'], 'completed')
            service = console_tests.FakePerformance()
            self.server.studio.performance = service
            code, _, _ = self.request('POST', '/api/jobs/'+job['id']+'/preview', {
                'candidate_id': 'Gen04-2', 'audio_batch_id': first['id'], 'audio_candidate_id': 'cand001'})
            self.assertEqual(code, 202)
            self.assertEqual(service.calls[0]['options']['voice_engine'], 'auto')

    def test_invalid_settings_do_not_start_any_gpu_work(self):
        job = self.create()
        with patch('performance.cangwu_audio.enabled', return_value=True), patch(
                'performance.audio_auditions.render_configured_batch') as renderer:
            code, _, _ = self.request('POST', '/api/jobs/'+job['id']+'/audio-batch',
                                     {'audio_settings': {'model_dir': '/tmp/arbitrary'}})
            self.assertEqual(code, 400)
            renderer.assert_not_called()


if __name__ == '__main__':
    unittest.main()
