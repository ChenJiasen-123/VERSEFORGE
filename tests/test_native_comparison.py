import copy
import json
from pathlib import Path
import subprocess
import unittest

from experiments.simulator_comparison.native_play import sample_body


class NativeComparisonTests(unittest.TestCase):
    def test_native_body_samples_match_existing_simulator_at_transitions_and_holds(self):
        neutral = [.5] * 10
        target = neutral[:]
        target[5] = .55
        body = {'profile': {'neutral': neutral}, 'events': [
            {'kind': 'pose', 't': 2., 'duration_s': 1., 'smooth_step': 100,
             'step_gap_ms': 10, 'positions': target},
            {'kind': 'pose', 't': 5., 'duration_s': 1., 'smooth_step': 100,
             'step_gap_ms': 10, 'positions': neutral}]}
        times = [0., 1.999, 2., 2.25, 2.5, 3., 4.5, 5., 5.5, 6., 8.]
        core = Path(__file__).resolve().parents[1] / 'performance/preview_web/timeline-core.js'
        js = "const fs=require('fs'),core=require(process.argv[1]);const v=JSON.parse(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(v.times.map(t=>core.sampleBody(v.body.events,v.body.profile,t).positions)));"
        result = subprocess.run(['node', '-e', js, str(core)], input=json.dumps({'body':body,'times':times}),
                                capture_output=True, text=True, check=True)
        expected = json.loads(result.stdout)
        for t, row in zip(times, expected):
            with self.subTest(t=t):
                for actual, reference in zip(sample_body(body,t),row):
                    self.assertAlmostEqual(actual,reference,places=12)
        self.assertEqual(body['profile']['neutral'],neutral)

    def test_native_body_rejects_named_action_without_a_known_trajectory(self):
        with self.assertRaisesRegex(ValueError,'explicit poses'):
            sample_body({'profile':{'neutral':[.5]*10},'events':[{'kind':'action','t':0.}]},0.)


if __name__ == '__main__':
    unittest.main()
