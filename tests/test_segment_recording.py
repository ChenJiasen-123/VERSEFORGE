import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('segment_recording', Path(__file__).resolve().parents[1] / 'recitation/scripts/segment_recording.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class SegmentationTests(unittest.TestCase):
    def test_short_pauses_do_not_create_overlapping_clips_or_cut_speech(self):
        pauses = [(0, 1), (5, 5.3), (9, 9.65), (14, 14.4), (20, 22), (27, 30)]
        rows = module.plan_segments(pauses, 30)
        self.assertTrue(rows)
        for row in rows:
            self.assertLessEqual(row['start_s'], row['speech_start_s'])
            self.assertGreaterEqual(row['end_s'], row['speech_end_s'])
            self.assertGreater(row['end_s'], row['start_s'])
            self.assertTrue(any(a <= row['start_s'] <= b for a, b in pauses))
            self.assertTrue(any(a <= row['end_s'] <= b for a, b in pauses))
        self.assertTrue(all(a['end_s'] <= b['start_s'] for a, b in zip(rows, rows[1:])))
        self.assertFalse(any(row['speech_start_s'] < 20 and row['speech_end_s'] > 22 for row in rows))

    def test_long_speech_without_pause_is_preserved_and_flagged(self):
        rows = module.plan_segments([(0, 1), (31, 33)], 33)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['speech_start_s'], 1)
        self.assertEqual(rows[0]['speech_end_s'], 31)
        self.assertIn('long_span_preserved_no_safe_pause', rows[0]['review_flags'])

    def test_parser_handles_trailing_silence_and_merges_overlaps(self):
        text = 'silence_start: 0\nsilence_end: 1\nsilence_start: 0.8\nsilence_end: 1.2\nsilence_start: 9\n'
        self.assertEqual(module.silence_spans(text, 10), [(0, 1.2), (9, 10)])


if __name__ == '__main__':
    unittest.main()
