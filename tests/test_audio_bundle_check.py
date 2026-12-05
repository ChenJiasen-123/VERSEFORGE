import hashlib
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
import wave

from scripts.fetch_gpu_audio import check_timeline


class AudioBundleCheckTests(unittest.TestCase):
    def test_new_gain_and_ctc_method_are_in_remote_download_inventory(self):
        from scripts.fetch_gpu_audio import REMOTE_INDEX
        take=self.root/'work/requests/20261205-014722'
        take.mkdir(parents=True)
        for name in ['full.wav','full_out.wav','full_lufs.wav']:
            (take/name).write_bytes((self.root/'full.wav').read_bytes())
        for name in ['gen_timeline_ctc.py','gen_timeline_request.py']:
            (self.root/name).write_text('# method snapshot',encoding='utf-8')
        output=subprocess.check_output([sys.executable,'-c',REMOTE_INDEX,str(self.root),'20261205-014722'])
        inventory={row['local']:row for row in json.loads(output)['files']}
        self.assertTrue({'full_out.wav','full_lufs.wav','method/gen_timeline_ctc.py',
                         'method/gen_timeline_request.py'} <= set(inventory))
        for row in inventory.values():
            self.assertEqual(row['sha256'],hashlib.sha256(Path(row['remote']).read_bytes()).hexdigest())

    def test_new_gain_is_preferred_and_missing_outputs_are_reported(self):
        self.assertIn('full_out.wav or full_lufs.wav', check_timeline(self.root)['missing'])
        (self.root/'full_out.wav').write_bytes((self.root/'full.wav').read_bytes())
        result=check_timeline(self.root)
        self.assertEqual(result['preferred_output'], 'full_out.wav')
        self.assertNotIn('full_out.wav or full_lufs.wav', result['missing'])

    def test_numeric_ctc_segment_index_is_checked(self):
        self.timeline['chars'][0]['seg_index']={'index':0}
        self.assertTrue(any('invalid CTC segment index' in s for s in self.check()['issues']))

    def test_final_output_binding_uses_its_own_shorter_duration(self):
        output=self.root/'full_out.wav'
        with wave.open(str(output),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
            w.writeframes(b'\1\0'*12000)
        self.timeline['total_s']=.75
        self.timeline['check']['audio_sha256']=hashlib.sha256(output.read_bytes()).hexdigest()
        result=self.check()
        self.assertEqual(result['bound_audio'],'full_out.wav')
        self.assertEqual(result['bound_audio_seconds'],.75)
        self.assertEqual(result['issues'],[])
        self.assertTrue(result['hash_binding_verified'])
        self.assertFalse(result['acoustic_accuracy_verified'])
        self.timeline['chars'][1]['end_s']=.9
        self.assertTrue(any('out-of-audio bounds' in x for x in self.check()['issues']))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        with wave.open(str(self.root/'full.wav'), 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b'\0\0'*16000)
        self.write('manifest.json', {'text': '海风', 'segments': [{'text': '海风'}]})
        self.timeline = {'total_s': 1.0,
                         'check': {'audio_sha256': hashlib.sha256((self.root/'full.wav').read_bytes()).hexdigest()},
                         'segments': [{'start_s': 0, 'end_s': .8}],
                         'chars': [{'char': '海', 'start_s': .1, 'end_s': .3, 'seg': 0},
                                   {'char': '风', 'start_s': .4, 'end_s': .6, 'seg': 0}]}

    def write(self, name, data):
        (self.root/name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def check(self):
        self.write('timeline_chars.json', self.timeline)
        return check_timeline(self.root)['timelines'][0]

    def test_structural_pass_is_never_acoustic_certification(self):
        result = self.check()
        self.assertEqual(result['issues'], [])
        self.assertFalse(result['acoustic_accuracy_verified'])

    def test_duration_and_audio_hash_mismatch_are_reported(self):
        self.timeline['total_s'] = 3.0
        self.timeline['check']['audio_sha256'] = '0'*64
        issues = self.check()['issues']
        self.assertTrue(any('duration differs' in x for x in issues))
        self.assertTrue(any('hash differs' in x for x in issues))

    def test_character_and_segment_contract_mismatches_are_reported(self):
        self.timeline['chars'][0]['char'] = '山'
        self.timeline['chars'][0]['seg'] = {'text': '海风'}
        self.timeline['segments'][0]['end_s'] = .5
        issues = self.check()['issues']
        self.assertTrue(any('sequence differs' in x for x in issues))
        self.assertTrue(any('invalid segment index' in x for x in issues))
        self.assertTrue(any('outside its generation segment' in x for x in issues))

    def test_out_of_audio_nonpositive_and_overlap_are_reported(self):
        self.timeline['chars'][0].update(start_s=.2, end_s=.8)
        self.timeline['chars'][1].update(start_s=.4, end_s=1.4)
        issues = self.check()['issues']
        self.assertTrue(any('overlap' in x for x in issues))
        self.assertTrue(any('out-of-audio bounds' in x for x in issues))


if __name__ == '__main__':
    unittest.main()
