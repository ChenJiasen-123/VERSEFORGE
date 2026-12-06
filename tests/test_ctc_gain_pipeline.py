import copy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import wave
from unittest.mock import patch

from performance.ctc_timeline import adapt_ctc
from performance.recitation_options import normalize_options, request_payload, PIPELINE_REVISION
from performance.recitation_audio import publish_take


class CtcGainTests(unittest.TestCase):
    def test_title_is_requested_and_compiled_into_mouth_without_body_pollution(self):
        from performance.recitation_options import request_payload
        from performance.program import build_program
        options=normalize_options({'voice':'dongqing'})
        payload=request_payload(['白马','梦'],options,title='春')
        self.assertEqual(payload['overrides']['segments'][0],{'text':'春','gap':.8})
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            lines,raw,meta=self.fixture(folder)
            raw['chars'].insert(0,{'char':'春','start_s':.01,'end_s':.09,'estimated':False,'seg_index':0})
            (folder/'source_timeline_chars.json').write_text(json.dumps(raw),encoding='utf-8')
            (folder/'source_manifest.json').write_text(json.dumps({'segments':[{'text':t} for t in ['春',*lines]]}),encoding='utf-8')
            publish_take(folder,lines,options,meta,title='春')
            text=json.loads((folder/'text_timeline.json').read_text(encoding='utf-8'))
            self.assertEqual(''.join(r['char'] for r in text['chars']),'白马梦')
            self.assertEqual(text['spoken_title']['text'],'春')
            (folder/'poem.json').write_text(json.dumps({'title':'春','lines':lines}),encoding='utf-8')
            face=json.loads((folder/'face_timeline.json').read_text(encoding='utf-8'))
            face['cues']=[{'t':0,'duration':.1,'positions':[.5]*32}]
            (folder/'face_timeline.json').write_text(json.dumps(face),encoding='utf-8')
            project={'schema':'vf-program-project-1','poem':'poem.json','audio':'robot_16k.wav',
                     'face_timeline':'face_timeline.json','text_timeline':'text_timeline.json'}
            (folder/'project.json').write_text(json.dumps(project),encoding='utf-8')
            program=build_program(folder/'project.json',folder/'program')
            self.assertEqual(''.join(e['char'] for e in program['mouth']['events']),'春白马梦')
            self.assertEqual(''.join(r['char'] for r in program['text']['chars']),'白马梦')

    def test_import_can_preserve_poem_lines_with_different_source_segments(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lines, _, meta = self.fixture(folder)
            (folder/'source_manifest.json').write_text(json.dumps({'segments': [{'text': '白'}, {'text': '马梦'}]}), encoding='utf-8')
            options = normalize_options({'voice': 'dongqing'})
            with self.assertRaises(ValueError):
                publish_take(folder, lines, options, meta)
            publish_take(folder, lines, options, meta, allow_reline=True)
            text = json.loads((folder/'text_timeline.json').read_text(encoding='utf-8'))
            self.assertEqual([r['line_index'] for r in text['chars']], [0, 0, 1])

    def fixture(self, folder):
        lines = ['白马', '梦']
        for name, value in [('full.wav', 2000), ('full_out.wav', 32440)]:
            with wave.open(str(folder/('source_'+name)), 'wb') as w:
                w.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
                w.writeframes(struct.pack('<h', value)*(22050 if name=='full.wav' else round(22050/2**(2/12))))
        sha = hashlib.sha256((folder/'source_full_out.wav').read_bytes()).hexdigest()
        raw = {'check': {'audio_sha256': sha, 'audio_duration_s': round(22050/2**(2/12))/22050, 'out_of_bounds_ok': True},
               'chars': [{'char': c, 'start_s': a, 'end_s': b, 'estimated': i == 2,
                          'seg_index': i//2, 'pause_after_s': .1}
                         for i, (c, a, b) in enumerate([('白', .1, .3), ('马', .3, .6), ('梦', .6, .8)])],
               'pauses': [{'start_s': .8, 'end_s': .89, 'type': '长断句'}]}
        (folder/'source_timeline_chars.json').write_text(json.dumps(raw), encoding='utf-8')
        (folder/'source_manifest.json').write_text(json.dumps({'segments': [{'text': t} for t in lines]}), encoding='utf-8')
        files = {n: {'sha256': hashlib.sha256((folder/('source_'+n)).read_bytes()).hexdigest()}
                 for n in ['full.wav', 'full_out.wav', 'timeline_chars.json']}
        metadata = {'actual': {'voice': 'dongqing', 'duration_factor': 1.65, 'emo_alpha': .8, 'pitch_semitones': 2., 'peak_target': .99}, 'files': files}
        return lines, raw, metadata

    def test_gain_take_uses_ctc_for_mouth_and_caption(self):
        from performance.program import build_program
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lines, raw, meta = self.fixture(folder)
            row = publish_take(folder, lines, normalize_options({'voice': 'dongqing'}), meta)
            self.assertEqual(row['timeline_level'], 'ctc')
            self.assertEqual(row['estimated_chars'], 1)
            face_path = folder/'face_timeline.json'
            face = json.loads(face_path.read_text(encoding='utf-8'))
            face['cues'] = [{'t': 0, 'duration': .2, 'positions': [.5]*32}]
            face_path.write_text(json.dumps(face), encoding='utf-8')
            (folder/'poem.json').write_text(json.dumps({'title': '测试', 'lines': lines}), encoding='utf-8')
            project = {'schema': 'vf-program-project-1', 'poem': 'poem.json', 'audio': 'robot_16k.wav', 'face_timeline': 'face_timeline.json',
                       'text_timeline': 'text_timeline.json', 'audio_pipeline_revision': PIPELINE_REVISION}
            (folder/'project.json').write_text(json.dumps(project), encoding='utf-8')
            program = build_program(folder/'project.json', folder/'program')
            events = program['mouth']['events']
            self.assertEqual([e['t'] for e in events], [.1, .3, .6])
            self.assertEqual([round(e['t']+e['duration_s'],6) for e in events], [.3, .6, .8])
            self.assertTrue(all(e['initial'] in ('b', 'm') for e in events))
            self.assertTrue(all(e['closure_s'] > 0 for e in events))
            sidecar = json.loads((folder/'text_timeline.json').read_text(encoding='utf-8'))
            self.assertEqual(sidecar['chars'][2]['estimated'], True)
            self.assertEqual(program['provenance']['audio_pipeline_revision'], PIPELINE_REVISION)

    def test_pronunciation_annotation_is_sent_but_display_text_is_kept(self):
        options = normalize_options({'pronunciations': [{'from': '还无', 'to': '<还|HUAN2>无'}]})
        payload = request_payload(['还无'], options)
        self.assertEqual(payload['text'], '<还|HUAN2>无')
        self.assertEqual(payload['overrides']['segments'][0]['text'], '<还|HUAN2>无')

    def test_annotated_manifest_still_matches_display_poem(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lines, raw, meta = self.fixture(folder)
            (folder/'source_manifest.json').write_text(
                json.dumps({'segments': [{'text': '<白|BAI2>马'}, {'text': '梦'}]}), encoding='utf-8')
            row = publish_take(folder, lines, normalize_options({'voice': 'dongqing'}), meta)
            self.assertEqual(row['timeline_level'], 'ctc')
            text = json.loads((folder/'text_timeline.json').read_text(encoding='utf-8'))
            self.assertEqual([r['char'] for r in text['chars']], ['白', '马', '梦'])

    def test_server_punctuation_rows_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines, raw, meta = self.fixture(Path(tmp))
            sha = raw['check']['audio_sha256']
            raw['chars'].insert(0, {'char': '·', 'start_s': .05, 'end_s': .1,
                                    'estimated': False, 'seg_index': 0, 'pause_after_s': 0.0})
            text, face = adapt_ctc(raw, lines, raw['check']['audio_duration_s'], sha, 'robot-hash')
            self.assertEqual([row['char'] for row in text['chars']], ['白', '马', '梦'])
            self.assertEqual(len(face['onsets']), 2)

    def test_wrong_audio_wrong_text_or_bad_timing_never_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines, raw, meta = self.fixture(Path(tmp))
            sha = meta['files']['full.wav']['sha256']
            for change in ['hash', 'text', 'order', 'bounds']:
                value = copy.deepcopy(raw)
                if change == 'hash':value['check']['audio_sha256'] = 'wrong'
                if change == 'text':value['chars'][0]['char'] = '错'
                if change == 'order':value['chars'][1]['start_s'] = .05
                if change == 'bounds':value['chars'][-1]['end_s'] = 2
                with self.subTest(change=change), self.assertRaises(ValueError):
                    adapt_ctc(value, lines, 1, sha, 'robot-hash')

    def test_old_lufs_batch_is_not_reused(self):
        from performance.audio_auditions import Auditions, fingerprint, write
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audition = Auditions(root/'studio.sqlite3', None)
            batch = audition.root/('a'*32);batch.mkdir(parents=True)
            poem = {'lines': ['春风']}
            write(batch/'batch.json', {'id': 'a'*32, 'status': 'completed', 'poem_sha256': fingerprint(poem),
                                      'settings': None, 'candidates': [{'id': 'cand001'}]})
            self.assertIsNone(audition.find('job', poem))

    def test_default_render_uses_new_pipeline_without_explicit_settings(self):
        from performance.audio_auditions import render_batch
        with patch('performance.audio_auditions.render_configured_batch', return_value=iter([{'id':'cand001'}])) as new:
            self.assertEqual(list(render_batch({'lines':['春风']}, Path('unused'))), [{'id':'cand001'}])
            self.assertEqual(new.call_args.args[2], {})
