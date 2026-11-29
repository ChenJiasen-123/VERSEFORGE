import contextlib
import io
import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
import robot_read


class RobotReaderTests(unittest.TestCase):
    def test_robot_sdk_backend_is_rejected_without_playback(self):
        with tempfile.TemporaryDirectory() as folder:
            audio, report = self.fixture(folder)
            with patch('sys.argv', ['robot_read', str(audio), '--backend', 'hal-stream', '--execute']), \
                 patch('robot_read.subprocess.run') as player, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    robot_read.main()
            player.assert_not_called()

    def fixture(self, folder, rate=24000):
        audio = Path(folder) / 'poem.wav'
        report = Path(folder) / 'report.json'
        with wave.open(str(audio), 'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(rate)
            wav.writeframes(b'\x10\x00' * 160)
        return audio, report

    def test_pulse_execute_uses_wav_player_without_ros_or_motion(self):
        with tempfile.TemporaryDirectory() as folder:
            audio, report = self.fixture(folder)
            with patch('sys.argv', ['robot_read', str(audio), '--backend', 'pulse', '--execute', '--report', str(report)]), \
                 patch('robot_read.subprocess.run') as player, contextlib.redirect_stdout(io.StringIO()):
                robot_read.main()
            player.assert_called_once()
            self.assertEqual(player.call_args.args[0][0], 'paplay')
            self.assertEqual(player.call_args.args[0][-1], str(audio.resolve()))
            saved = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(saved['status'], 'playback_finished')
            self.assertEqual(saved['motion_commands_sent'], 0)
            self.assertFalse(saved['speaker_audibility_verified'])

    def test_dry_run_never_invokes_player(self):
        with tempfile.TemporaryDirectory() as folder:
            audio, report = self.fixture(folder)
            with patch('sys.argv', ['robot_read', str(audio), '--report', str(report)]), \
                 patch('robot_read.subprocess.run') as player, contextlib.redirect_stdout(io.StringIO()):
                robot_read.main()
            player.assert_not_called()
            saved = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(saved['status'], 'validated')
            self.assertEqual(saved['backend'], 'pulse')
            self.assertFalse(saved['robot_sdk_used'])
            self.assertEqual(saved['audio']['sample_rate'], 24000)

    def test_player_failure_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory() as folder:
            audio, report = self.fixture(folder)
            with patch('sys.argv', ['robot_read', str(audio), '--backend', 'pulse', '--execute', '--report', str(report)]), \
                 patch('robot_read.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'paplay')), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(subprocess.CalledProcessError):
                    robot_read.main()
            saved = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(saved['status'], 'failed')
            self.assertFalse(saved['speaker_audibility_verified'])
