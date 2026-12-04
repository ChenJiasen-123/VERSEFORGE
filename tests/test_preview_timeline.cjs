const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const core = require('../performance/preview_web/timeline-core.js');

const neutral = Array(10).fill(0.5);
const target = (channel, value) => neutral.map((old, i) => i === channel ? value : old);
const profile = { neutral, actions: {} };
const pose = { t: 2, duration_s: 2, kind: 'pose', phase: 'stroke',
  positions: target(6, 0.7), smooth_step: 100, step_gap_ms: 10, action_id: 'pose' };

function close(actual, expected) { assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} differs from ${expected}`); }

test('native body10 order and browser UMD export', () => {
  assert.equal(core.BODY_CHANNELS.length, 10);
  assert.equal(core.BODY_CHANNELS[4], 'neck_yaw');
  const context = {};
  vm.runInNewContext(fs.readFileSync(require.resolve('../performance/preview_web/timeline-core.js'), 'utf8'), context);
  assert.equal(typeof context.VFTimeline.sampleBody, 'function');
  assert.equal(typeof context.VFTimeline.sampleFace, 'function');
  assert.equal(typeof context.VFTimeline.sampleMouth, 'function');
  assert.equal(typeof context.VFTimeline.formatTime, 'function');
});

test('body uses actual HAL interpolation duration then holds target', () => {
  assert.deepEqual(core.sampleBody([pose], profile, 1).positions, neutral);
  const mid = core.sampleBody([pose], profile, 2.5);
  close(mid.positions[6], 0.6);
  assert.equal(mid.phase, 'stroke');
  assert.equal(mid.activeEvent, pose);
  assert.equal(mid.fraction, 0.5);
  const withinAuthoredHold = core.sampleBody([pose], profile, 3.5);
  close(withinAuthoredHold.positions[6], 0.7);
  assert.equal(withinAuthoredHold.fraction, 1);
  assert.equal(withinAuthoredHold.activeEvent, pose);
  const after = core.sampleBody([pose], profile, 9);
  close(after.positions[6], 0.7);
  assert.equal(after.activeEvent, null);
  assert.equal(after.phase, 'hold');
});

test('duration fallback and exact starts/ends do not need a playback clock', () => {
  const simple = { t: 0.015, duration_s: 0.4, kind: 'pose', positions: target(0, 0.6) };
  close(core.sampleBody([simple], profile, 0.215).positions[0], 0.55);
  close(core.sampleBody([simple], profile, 0.415).positions[0], 0.6);
  assert.equal(core.sampleBody([simple], profile, 0.014).activeEvent, null);
  assert.equal(core.interpolationFraction(simple, 0.014), 0);
  assert.equal(core.motionDuration(simple), 0.4);
});

test('successive phases use prior target and hold through timeline gaps', () => {
  const retract = { t: 6, duration_s: 1, kind: 'pose', phase: 'retract', positions: neutral };
  close(core.sampleBody([pose, retract], profile, 5).positions[6], 0.7);
  close(core.sampleBody([pose, retract], profile, 6.5).positions[6], 0.6);
  close(core.sampleBody([pose, retract], profile, 7).positions[6], 0.5);
  assert.equal(core.sampleBody([pose, retract], profile, 6.5).phase, 'retract');
});

test('backward seeks and arbitrary visit order are deterministic without source mutation', () => {
  const events = [pose, { t: 6, duration_s: 1, kind: 'pose', positions: neutral }];
  const before = JSON.stringify({ events, profile });
  const first = core.sampleBody(events, profile, 2.5);
  core.sampleBody(events, profile, 100);
  core.sampleBody(events, profile, 0);
  assert.deepEqual(core.sampleBody(events, profile, 2.5), first);
  assert.equal(JSON.stringify({ events, profile }), before);
});

test('opaque named action never fabricates a movement and stays unknown through gaps', () => {
  const action = { t: 5, duration_s: 2, kind: 'action', action_name: 'wave', action_id: 'wave' };
  const during = core.sampleBody([pose, action], profile, 5.5);
  close(during.positions[6], 0.7);
  assert.equal(during.phase, 'action');
  assert.equal(during.unknownAction, true);
  assert.equal(during.activeEvent, action);
  const gap = core.sampleBody([pose, action], profile, 9);
  close(gap.positions[6], 0.7);
  assert.equal(gap.activeEvent, null);
  assert.equal(gap.phase, 'unknown');
  assert.equal(gap.unknownAction, true);
});

test('named action with configured final pose restores a known state only at end', () => {
  const action = { t: 1, duration_s: 2, kind: 'action', action_name: 'wave' };
  const p = { neutral, actions: { wave: { final_positions: target(2, 0.6) } } };
  assert.equal(core.sampleBody([action], p, 2.9).unknownAction, true);
  const end = core.sampleBody([action], p, 3);
  assert.equal(end.unknownAction, false);
  close(end.positions[2], 0.6);
});

test('unknown starting pose cannot be interpolated; completed target becomes known', () => {
  const action = { t: 0, duration_s: 1, kind: 'action', action_name: 'unknown' };
  const afterAction = { t: 2, duration_s: 2, kind: 'pose', positions: target(0, 0.6), smooth_step: 100, step_gap_ms: 10 };
  assert.equal(core.sampleBody([action, afterAction], profile, 2.5).unknownAction, true);
  close(core.sampleBody([action, afterAction], profile, 2.5).positions[0], 0.5);
  const known = core.sampleBody([action, afterAction], profile, 3);
  assert.equal(known.unknownAction, false);
  close(known.positions[0], 0.6);
});

test('mouth lookup is half-open on the authored interval and never invents a hold', () => {
  const events = [
    { t: 0.5, duration_s: 0.2, char: '床', final: 'uang2', open: 0.6 },
    { t: 0.7, duration_s: 0.2, char: '前', final: 'ian2', open: 0.3 },
    { t: 1.1, duration_s: 0.2, char: '明', final: 'ing2', open: 0.45 },
  ];
  assert.deepEqual(core.sampleMouth(events, 0.5), { index: 0, event: events[0] });
  assert.deepEqual(core.sampleMouth(events, 0.69), { index: 0, event: events[0] });
  assert.deepEqual(core.sampleMouth(events, 0.7), { index: 1, event: events[1] });
  // 0.9–1.1 is an authored gap: no clip is active even though index 1 is the predecessor.
  assert.deepEqual(core.sampleMouth(events, 0.9), { index: -1, event: null });
  assert.deepEqual(core.sampleMouth(events, 1.1), { index: 2, event: events[2] });
  // Exact interval end and beyond are inactive.
  assert.deepEqual(core.sampleMouth(events, 1.3), { index: -1, event: null });
  assert.deepEqual(core.sampleMouth(events, 999), { index: -1, event: null });
  assert.deepEqual(core.sampleMouth(events, 0), { index: -1, event: null });
  assert.deepEqual(core.sampleMouth([], 1), { index: -1, event: null });
});

test('mouth lookup is deterministic across seeks and refuses unordered or malformed rows', () => {
  const events = [
    { t: 0.5, duration_s: 0.2, char: '床', final: 'uang2', open: 0.6 },
    { t: 1.1, duration_s: 0.2, char: '明', final: 'ing2', open: 0.45 },
  ];
  const before = JSON.stringify(events);
  const first = core.sampleMouth(events, 0.55);
  core.sampleMouth(events, 5);
  core.sampleMouth(events, 0);
  assert.deepEqual(core.sampleMouth(events, 0.55), first);
  assert.equal(JSON.stringify(events), before);
  assert.ok(Object.isFrozen(core));
  assert.throws(() => core.sampleMouth([events[1], events[0]], 0), /ordered/);
  assert.throws(() => core.sampleMouth([{ t: 0.5 }], 0.6), /finite/);
  assert.throws(() => core.sampleMouth([{ t: 0.5, duration_s: -1 }], 0.6), /negative/);
  assert.throws(() => core.sampleMouth(null, 0.6), /array/);
  assert.throws(() => core.sampleMouth([], NaN), /finite/);
});

test('face lookup returns preceding frame across seeks and preserves exact timestamps', () => {
  const frames = [{ t: 0.1, positions: [1] }, { t: 0.133333, positions: [2] }, { t: 0.166667, positions: [3] }];
  assert.equal(core.sampleFace(frames, 0), null);
  assert.equal(core.sampleFace(frames, 0.133333), frames[1]);
  assert.equal(core.sampleFace(frames, 100), frames[2]);
  assert.equal(core.sampleFace(frames, 0.12), frames[0]);
  assert.equal(core.sampleFace([], 1), null);
});

test('lineAt uses onset boundaries and final end with no invented pause detection', () => {
  assert.deepEqual(core.lineAt([2.5, 9.76], 14, 0), { index: -1, speaking: false });
  assert.deepEqual(core.lineAt([2.5, 9.76], 14, 2.5), { index: 0, speaking: true });
  assert.deepEqual(core.lineAt([2.5, 9.76], 14, 9.76), { index: 1, speaking: true });
  assert.deepEqual(core.lineAt([2.5, 9.76], 14, 14), { index: -1, speaking: false });
  assert.deepEqual(core.lineAt([], 14, 2), { index: -1, speaking: false });
});

test('explicit per-line ends expose silent pauses while retaining active line index', () => {
  assert.deepEqual(core.lineAt([2.5, 9.76], [6, 14], 7), { index: 0, speaking: false });
  assert.deepEqual(core.lineAt([2.5, 9.76], [6, 14], 10), { index: 1, speaking: true });
  assert.deepEqual(core.lineAt([{ onset_s: 2.5, end_s: 6 }, { onset_s: 9.76, end_s: 14 }], 14, 7), { index: 0, speaking: false });
});

test('formatTime handles rounding, minutes, empty or negative input', () => {
  assert.equal(core.formatTime(61.87), '01:01.87');
  assert.equal(core.formatTime(59.999), '01:00.00');
  assert.equal(core.formatTime(0.015), '00:00.02');
  assert.equal(core.formatTime(-5), '00:00.00');
  assert.equal(core.formatTime(NaN), '00:00.00');
});

test('invalid time, 14-dimensional and malformed event intervals are rejected', () => {
  assert.throws(() => core.sampleBody([], profile, NaN), /finite/);
  assert.throws(() => core.sampleBody([{ ...pose, positions: Array(14).fill(0.5) }], profile, 2.5), /10/);
  assert.throws(() => core.sampleBody([pose, { ...pose, t: 3 }], profile, 9), /nonoverlapping/);
  assert.throws(() => core.sampleFace([], Infinity), /finite/);
});
