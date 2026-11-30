import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'recitation/scripts'))
from common import asset_path, read_json, validate_plan, voice_config
from native_engine import assemble


class NativeRecitationTests(unittest.TestCase):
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


if __name__=='__main__':
    unittest.main()
