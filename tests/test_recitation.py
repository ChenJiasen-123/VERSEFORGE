import json
import tempfile
import unittest
import wave
from pathlib import Path
import xml.etree.ElementTree as ET
from poetry_agent.recitation import validate_plan, to_ssml, plan_recitation, deliberate_delivery, balanced_seven_delivery
from poetry_agent.audio_pcm import convert_wav, read_robot_wav, playback_packets


def plan(text):
    return {'line_plans': [{'segments': [{'text': text, 'pause_ms': 400,
            'rate_percent': -5, 'pitch_st': 1, 'volume': 80}]}]}


class RecitationTests(unittest.TestCase):
    def test_balanced_seven_rhythm_keeps_punctuation_and_symmetric_pauses(self):
        poem = {'lines': ['莫忘桥西霜更重，']}
        result = balanced_seven_delivery(poem, plan(poem['lines'][0]))
        parts = result['line_plans'][0]['segments']
        self.assertEqual([p['text'] for p in parts], ['莫忘', '桥西', '霜更重，'])
        self.assertEqual([p['pause_ms'] for p in parts[:2]], [350, 350])
        self.assertEqual(''.join(p['text'] for p in parts), poem['lines'][0])

    def test_slower_profile_preserves_words_pitch_and_original_plan(self):
        original = plan('莫忘桥西霜更重')
        result = deliberate_delivery({'lines': ['莫忘桥西霜更重']}, original, 'qijue')
        part = result['line_plans'][0]['segments'][0]
        self.assertEqual(part['text'], '莫忘桥西霜更重')
        self.assertEqual(part['pitch_st'], 1)
        self.assertLess(part['rate_percent'], -5)
        self.assertEqual(part['pause_ms'], 1800)
        self.assertEqual(original['line_plans'][0]['segments'][0]['pause_ms'], 400)

    def test_model_cannot_silently_rewrite_poem_for_reading(self):
        class Client:
            def complete(self, *args, **kwargs):
                return {'content': json.dumps(plan('已经改写'))}
        with self.assertRaisesRegex(ValueError, '改动或遗漏'):
            plan_recitation({'lines': ['原稿未改']}, 'modern', Client())

    def test_poem_markup_is_escaped_and_flat_version_keeps_all_words(self):
        text = '雨<停>&风'
        poem = {'lines': [text]}
        ssml = ET.fromstring(to_ssml(poem, plan(text)))
        self.assertEqual(''.join(ssml.itertext()), text)
        self.assertEqual(''.join(ET.fromstring(to_ssml(poem, plan(text), flat=True)).itertext()), text)
        self.assertEqual(len(list(ssml.iter())), 3)

    def test_control_bounds_and_boolean_are_rejected(self):
        for key, value in [('pause_ms', 9000), ('volume', True), ('pitch_st', 99)]:
            value_plan = plan('原稿')
            value_plan['line_plans'][0]['segments'][0][key] = value
            with self.assertRaises(ValueError):
                validate_plan({'lines': ['原稿']}, value_plan)

    def test_reading_alias_keeps_original_transcript(self):
        root = ET.fromstring(to_ssml({'lines': ['更声欲尽']}, plan('更声欲尽'),
                                   pronunciation_aliases={'更声': '耕声'}))
        self.assertEqual(''.join(root.itertext()), '更声欲尽')
        self.assertEqual(list(root.iter())[-2].attrib['alias'], '耕声')


class PCMTests(unittest.TestCase):
    def test_24k_conversion_preserves_duration_and_packet_timing(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder)/'src.wav', Path(folder)/'24k.wav'
            with wave.open(str(src), 'wb') as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                wav.writeframes(b'\x00\x20' * 16000)
            metadata = convert_wav(src, dst, target_rate=24000)
            data, info = read_robot_wav(dst)
            self.assertEqual(info['sample_rate'], 24000)
            self.assertAlmostEqual(info['duration_seconds'], 1, places=3)
            packets = list(playback_packets(data, sample_rate=24000))
            self.assertEqual(len(packets[1][1]), 1920)
            self.assertAlmostEqual(sum(len(p) for _, p in packets)/48000, 1, places=3)

    def test_boost_is_limited_before_16bit_clipping(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder)/'src.wav', Path(folder)/'robot.wav'
            with wave.open(str(src), 'wb') as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                wav.writeframes(b'\x00\x40' * 160)
            metadata = convert_wav(src, dst, gain=4)
            self.assertLessEqual(metadata['peak'], int(32767 * 0.9) + 1)
            self.assertLess(metadata['gain'], 4)
            self.assertEqual(metadata['requested_gain'], 4)

    def test_packet_state_order_and_bytes_are_exact(self):
        pcm = b'\x12\x34' * 1681
        packets = list(playback_packets(pcm))
        self.assertEqual((packets[0][0], packets[-1][0]), (1, 3))
        self.assertTrue(all(state == 2 for state, _ in packets[1:-1]))
        self.assertEqual(b''.join(payload for _, payload in packets[1:-1]), pcm)

    def test_invalid_pcm_does_not_open_session(self):
        for pcm in (b'', b'odd'):
            with self.assertRaises(ValueError):
                next(playback_packets(pcm))

    def test_convert_stereo_and_reject_wrong_robot_format(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder)/'src.wav', Path(folder)/'robot.wav'
            with wave.open(str(src), 'wb') as wav:
                wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(22050)
                wav.writeframes(b'\x00\x20\x00\x20' * 2205)
            with self.assertRaises(ValueError):
                read_robot_wav(src)
            metadata = convert_wav(src, dst)
            self.assertEqual(metadata['sample_rate'], 16000)
            self.assertEqual(metadata['channels'], 1)
            self.assertGreater(metadata['rms'], 0)
            self.assertLess(metadata['peak'], 32767)
