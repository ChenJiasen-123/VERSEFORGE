import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('training_audio_audit', Path(__file__).resolve().parents[1] / 'recitation/scripts/audit_training_audio.py')
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class TrainingAudioAuditTests(unittest.TestCase):
    def test_empty_or_punctuation_only_is_not_reading_text(self):
        for text in ['', '……', '——。']:
            self.assertIn('no_recognized_words', audit.classify(text))

    def test_low_confidence_words_are_not_mislabeled_as_no_speech(self):
        flags = audit.classify('谢谢', -1.5)
        self.assertIn('low_asr_confidence_review', flags)
        self.assertNotIn('no_recognized_words', flags)

    def test_unavailable_ctc_confidence_is_not_invented_or_rejected(self):
        self.assertEqual(audit.classify('我在灯下读书。', None), [])


if __name__ == '__main__':
    unittest.main()
