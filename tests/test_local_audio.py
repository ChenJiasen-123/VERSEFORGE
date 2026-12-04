import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from performance.robot_runtime import LocalAudioPlayer, play_program
from tests import test_robot_runtime as runtime_tests


class LocalAudioTimelineTests(unittest.TestCase):
    setUp = runtime_tests.RobotRuntimeTests.setUp

    def play(self, player, **kw):
        return play_program(self.program, self.tx, clock=self.clock,
                            sleep=self.clock.sleep, local_audio=player, **kw)

    def test_direct_audio_retains_motion_without_hal_audio(self):
        player = MagicMock()
        player.preflight.return_value = {'backend': 'local_paplay'}
        player.finished.return_value = True
        result = self.play(player)
        self.assertEqual(result['status'], 'dispatched')
        self.assertTrue(result['audio_process_completed'])
        self.assertEqual(result['counts']['audio_files'], 1)
        self.assertEqual(result['counts']['audio_chunks'], 0)
        self.assertEqual(result['counts']['face'], 2)
        self.assertFalse(any(m['msg_type'] == 'audio_play' for m in self.tx.messages))
        player.start.assert_called_once_with(self.program['audio']['path'])
        player.close.assert_called_once()

    def test_stop_terminates_local_player_and_restores_head(self):
        player = MagicMock()
        result = self.play(player, stop_requested=lambda: self.clock.now >= .2)
        self.assertEqual(result['status'], 'stopped')
        self.assertFalse(result['audio_process_completed'])
        player.close.assert_called_once()
        self.assertEqual(self.tx.calls[-1][1]['str_args'][-1], 'True')

    def test_player_failure_has_no_hal_fallback(self):
        player = MagicMock()
        player.poll.side_effect = RuntimeError('paplay failed')
        result = self.play(player)
        self.assertEqual(result['status'], 'failed')
        self.assertFalse(any(m['msg_type'] == 'audio_play' for m in self.tx.messages))
        player.close.assert_called_once()

    def test_player_hang_fails_and_is_cleaned_up(self):
        player = MagicMock()
        player.finished.return_value = False
        result = self.play(player)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('drain timeout', result['error'])
        player.close.assert_called_once()


class LocalAudioProcessTests(unittest.TestCase):
    @patch('performance.robot_runtime.shutil.which', return_value='/usr/bin/tool')
    @patch('performance.robot_runtime.subprocess.run')
    def test_preflight_requires_ape_not_hdmi(self, run, which):
        run.return_value = SimpleNamespace(stdout='0 alsa_output.hdmi module s16le\n')
        with self.assertRaisesRegex(RuntimeError, 'APE'):
            LocalAudioPlayer().preflight()

    @patch('performance.robot_runtime.shutil.which', return_value='/usr/bin/tool')
    @patch('performance.robot_runtime.subprocess.run')
    @patch('performance.robot_runtime.subprocess.Popen')
    def test_uses_wav_header_explicit_sink_and_owned_process_cleanup(self, popen, run, which):
        sink = 'alsa_output.platform-sound.HiFi__hw_APE__sink'
        run.return_value = SimpleNamespace(stdout='0 ' + sink + ' module s16le\n')
        process = popen.return_value
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired('paplay', 2), 0]
        player = LocalAudioPlayer()
        player.preflight()
        player.start('/tmp/audio with spaces.wav')
        self.assertEqual(popen.call_args.args[0],
                         ['paplay', '--device=' + sink, '/tmp/audio with spaces.wav'])
        self.assertNotIn('shell', popen.call_args.kwargs)
        player.close()
        process.terminate.assert_called_once()
        process.kill.assert_called_once()


if __name__ == '__main__':
    unittest.main()
