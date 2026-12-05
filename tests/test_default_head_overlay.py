import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest

from performance.robot_mouth_overlay import MouthBodyOverlay, MOUTH_CHANNELS, BODY_CHANNELS
from performance.robot_runtime import DryRunTransport, NativeRosHalTransport, play_program, AUTONOMOUS_HEAD_MODE
from scripts.install_mouth_only_overlay import patch_body, patch_node
from tests import test_robot_runtime as baseline
Clock = baseline.Clock


class OverlayTests(unittest.TestCase):
    def test_default_head_keeps_changing_while_only_mouth_is_overlaid(self):
        clock = Clock()
        overlay = MouthBodyOverlay(clock)
        overlay.update("mouth", [.2] * 12)
        overlay.update("body", [.7] * 9)
        for value in (.3, .4, .6):
            head, body = [value] * 32, [.5] * 10
            merged, result, skip = overlay.compose(head, body)
            self.assertEqual(merged, [.2 if i in MOUTH_CHANNELS else value for i in range(32)])
            self.assertEqual(result, [.7 if i in BODY_CHANNELS else .5 for i in range(10)])
            self.assertEqual(head, [value] * 32)  # no mutation of default controller
            self.assertEqual(skip, (4,))
        clock.now = .51
        self.assertEqual(overlay.compose(head, body), (head, body, ()))

    def test_release_and_bad_input(self):
        overlay = MouthBodyOverlay()
        for values in ([0] * 11, [float('nan')] * 12, [-1] * 12, [2] * 12):
            with self.assertRaises(ValueError):
                overlay.update("mouth", values)
        overlay.update("mouth", [.1] * 12)
        overlay.update("mouth", [])
        self.assertEqual(overlay.compose([.5]*32, [.5]*10), ([.5]*32, [.5]*10, ()))


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        baseline.RobotRuntimeTests.setUp(self)
        self.program['head_control_mode'] = AUTONOMOUS_HEAD_MODE
        self.program['hardware'] = {'reviewed_for_hardware': True}
        self.program['body']['neck_owner'] = 'body'
        self.program['body']['profile']['reviewed_for_hardware'] = True
        for frame in self.program['face']['frames']:
            frame['positions'][26:29] = [.5]*3

    def test_no_full_head_command_and_release_on_success_or_failure(self):
        class Native(DryRunTransport):
            uses_native_motion = True
            autonomous_mouth = True

            def __init__(self, fail):
                super().__init__()
                self.fail = fail
                self.mouth, self.body, self.released = [], [], False

            def set_head_control(self, *args):
                raise AssertionError('must not suspend or reset default head')

            def publish_face(self, *args):
                raise AssertionError('must not send full face')

            def publish_body_frame(self, *args):
                raise AssertionError('must not send body neck')

            def publish_mouth_only(self, positions):
                if self.fail:
                    raise RuntimeError('connection lost')
                self.mouth.append([positions[i] for i in MOUTH_CHANNELS])

            def publish_body_without_neck(self, positions):
                self.body.append([positions[i] for i in BODY_CHANNELS])

            def release_mouth_body(self):
                self.released = True

        for fail in (False, True):
            tx = Native(fail)
            result = play_program(copy.deepcopy(self.program), tx, realtime=False)
            self.assertEqual(result['status'], 'failed' if fail else 'dispatched')
            self.assertTrue(tx.released)
            self.assertFalse(tx.calls)
            if not fail:
                self.assertTrue(tx.mouth and tx.body)
                self.assertTrue(all(len(frame) == 12 for frame in tx.mouth))
                self.assertTrue(all(len(frame) == 9 for frame in tx.body))

    def test_no_unsafe_gateway_fallback(self):
        tx = DryRunTransport()
        with self.assertRaisesRegex(RuntimeError, 'full-head fallback is disabled'):
            play_program(self.program, tx, realtime=False)
        self.assertFalse(tx.messages)

    def test_native_preflight_does_not_call_unused_hal_catalogs(self):
        import time
        tx = object.__new__(NativeRosHalTransport)
        tx.autonomous_mouth = True
        tx._default_head_seen_at = 0
        tx.mouth_only_pub = SimpleNamespace(get_subscription_count=lambda: 1)
        tx.body_only_pub = SimpleNamespace(get_subscription_count=lambda: 1)
        tx.node = SimpleNamespace(get_node_names=lambda: ['head_node', 'motor_controller_node'])
        def poll(timeout):
            tx._default_head_seen_at = time.monotonic()
        tx.poll = poll
        tx.call = lambda *a, **k: self.fail('unused HAL service must not be called')
        result = tx.preflight(timeout=.1)
        self.assertTrue(result['ready'])
        self.assertFalse(result['hal_catalog_required'])
        tx.body_only_pub = SimpleNamespace(get_subscription_count=lambda: 0)
        self.assertFalse(tx.preflight(timeout=0)['ready'])


class DriverPatchTests(unittest.TestCase):
    def test_actual_driver_patch_excludes_neck_from_batch_dispatch(self):
        # Exercise the real method body captured from this robot, without hardware imports.
        fixture = Path('var/default-head/body_controller.py')
        if not fixture.exists():
            self.skipTest('robot snapshot not present')
        patched = patch_body(fixture.read_text(encoding='utf-8'))
        tree = ast.parse(patched)
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and n.name == 'set_body_action_by_normal')
        ns = {'STANDBY_CNT_MAX': 5, 'FT_ACCELERATION_MAX': 200,
              'FT_ACCELERATION_GIMBAL_MAX': 200, 'FT_ACCELERATION_NECK_MAX': 200}
        exec(compile(ast.Module(body=[method], type_ignores=[]), '<actual-driver>', 'exec'), ns)
        sent = []
        motors = [SimpleNamespace(normal_to_angle=lambda x: x, motor_type='gdc', idx=(1,i),
                                  motor_name='neck_yaw' if i==4 else 'arm') for i in range(10)]
        driver = SimpleNamespace(body_motors=motors, history_angle_list=[None]*10,
                                 history_angle_count=[0]*10,
                                 body_history_buf=SimpleNamespace(buf_index=0, history_buf=[None]*10),
                                 _batch_control_by_ports=lambda motor_list,*a,**k: sent.extend(motor_list))
        ns['set_body_action_by_normal'](driver, [.5]*10, all_control=True, skip_indices=(4,))
        self.assertEqual([m.idx[1] for m in sent], [0,1,2,3,5,6,7,8,9])
        self.assertIsNone(driver.history_angle_list[4])

    def test_patch_is_fail_closed_on_unexpected_source(self):
        with self.assertRaises(ValueError):
            patch_node('class Unexpected: pass')


if __name__ == '__main__':
    unittest.main()
