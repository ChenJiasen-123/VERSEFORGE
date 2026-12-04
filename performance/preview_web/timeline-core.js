/* Pure sampling on the audio element's currentTime. No timers or choreography. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.VFTimeline = factory();
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const BODY_CHANNELS = Object.freeze([
    'left_1', 'left_2', 'left_3', 'left_4', 'neck_yaw', 'waist',
    'right_1', 'right_2', 'right_3', 'right_4',
  ]);

  function finite(value, label) {
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      throw new TypeError(label + ' must be a finite number');
    }
    return value;
  }

  function vector(values, label) {
    if (!Array.isArray(values) || values.length !== 10 ||
        values.some(v => typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > 1)) {
      throw new TypeError(label + ' must contain 10 finite normalized HAL channels');
    }
    return values.slice();
  }

  function motionDuration(event) {
    if (Number.isInteger(event.smooth_step) && event.smooth_step > 0 &&
        Number.isInteger(event.step_gap_ms) && event.step_gap_ms > 0) {
      return event.smooth_step * event.step_gap_ms / 1000;
    }
    return Math.max(0, finite(event.duration_s, 'event duration'));
  }

  function interpolationFraction(event, t) {
    const elapsed = finite(t, 'time') - finite(event.t, 'event time');
    const duration = motionDuration(event);
    if (elapsed < 0) return 0;
    return duration > 0 ? Math.max(0, Math.min(1, elapsed / duration)) : 1;
  }

  function sampleBody(events, profile, t) {
    finite(t, 'time');
    if (!Array.isArray(events)) throw new TypeError('body events must be an array');
    const neutral = vector(profile && profile.neutral ? profile.neutral : Array(10).fill(0.5), 'neutral');
    let positions = neutral;
    let unknown = false;
    let haveEvent = false;
    let lastFraction = 0;
    let previousEnd = -Infinity;
    for (const event of events) {
      const start = finite(event.t, 'event time');
      const duration = finite(event.duration_s, 'event duration');
      if (duration <= 0 || start < previousEnd - 1e-8) throw new TypeError('body events must have ordered nonoverlapping intervals');
      previousEnd = start + duration;
      if (t < start) break;
      haveEvent = true;
      const active = t < start + duration;
      if (event.kind === 'action') {
        const action = profile && profile.actions && profile.actions[event.action_name];
        if (active) {
          return { positions: positions.slice(), activeEvent: event, phase: 'action',
            unknownAction: true, fraction: Math.max(0, Math.min(1, (t - start) / duration)) };
        }
        if (action && action.final_positions) {
          positions = vector(action.final_positions, 'named-action final pose');
          unknown = false;
        } else unknown = true;
        lastFraction = 1;
      } else if (event.kind === 'pose') {
        const target = vector(event.positions, 'pose positions');
        const fraction = interpolationFraction(event, t);
        if (!unknown) positions = positions.map((value, i) => value + (target[i] - value) * fraction);
        else if (fraction >= 1) {
          positions = target;
          unknown = false;
        }
        if (active) {
          return { positions: positions.slice(), activeEvent: event, phase: event.phase || 'pose',
            unknownAction: unknown, fraction: fraction };
        }
        // Completed target is known even when an earlier native script was opaque.
        positions = target;
        unknown = false;
        lastFraction = 1;
      } else throw new TypeError('unknown body event kind');
    }
    return { positions: positions.slice(), activeEvent: null,
      phase: unknown ? 'unknown' : haveEvent ? 'hold' : 'neutral',
      unknownAction: unknown, fraction: lastFraction };
  }

  function precedingIndex(rows, t, getTime) {
    let lo = 0, hi = rows.length - 1, found = -1;
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (getTime(rows[mid]) <= t) { found = mid; lo = mid + 1; }
      else hi = mid - 1;
    }
    return found;
  }

  function sampleFace(frames, t) {
    finite(t, 'time');
    if (!Array.isArray(frames)) throw new TypeError('face frames must be an array');
    const index = precedingIndex(frames, t, frame => frame.t);
    return index < 0 ? null : frames[index];
  }

  // Mouth events are authored per character and must be strictly time ordered.
  // Only an interval [t, t + duration_s) is active; gaps and the exact end are
  // reported as inactive so the caller clears its highlight instead of guessing.
  function sampleMouth(events, t) {
    finite(t, 'time');
    if (!Array.isArray(events)) throw new TypeError('mouth events must be an array');
    let previousStart = -Infinity;
    for (const event of events) {
      const start = finite(event.t, 'event time');
      const duration = finite(event.duration_s, 'event duration');
      if (duration < 0) throw new TypeError('mouth event duration must not be negative');
      if (start < previousStart) throw new TypeError('mouth events must be ordered by start time');
      previousStart = start;
    }
    const index = precedingIndex(events, t, event => event.t);
    if (index < 0) return { index: -1, event: null };
    const event = events[index];
    return t < event.t + event.duration_s ? { index: index, event: event } : { index: -1, event: null };
  }

  function lineAt(onsets, lineEnd, t) {
    finite(t, 'time');
    if (!Array.isArray(onsets) || !onsets.length) return { index: -1, speaking: false };
    const index = precedingIndex(onsets, t, onset => typeof onset === 'number' ? onset : onset.onset_s);
    if (index < 0) return { index: -1, speaking: false };
    const finalEnd = Array.isArray(lineEnd) ? lineEnd[lineEnd.length - 1] : lineEnd;
    if (typeof finalEnd === 'number' && t >= finalEnd) return { index: -1, speaking: false };
    const explicitEnd = Array.isArray(lineEnd) ? lineEnd[index] :
      typeof onsets[index] === 'object' ? onsets[index].end_s : index === onsets.length - 1 ? lineEnd : null;
    // A scalar final line_end gives no evidence of intermediate silence. In that
    // form speaking means active line segment, not measured voice activity.
    return { index: index, speaking: typeof explicitEnd === 'number' ? t < explicitEnd : true };
  }

  function formatTime(t) {
    t = typeof t === 'number' && Number.isFinite(t) ? Math.max(0, t) : 0;
    const hundredths = Math.round(t * 100);
    const minutes = Math.floor(hundredths / 6000);
    const seconds = Math.floor(hundredths / 100) % 60;
    return String(minutes).padStart(2, '0') + ':' + String(seconds).padStart(2, '0') + '.' +
      String(hundredths % 100).padStart(2, '0');
  }

  return Object.freeze({ BODY_CHANNELS, sampleBody, sampleFace, sampleMouth, lineAt, formatTime,
    interpolationFraction, motionDuration });
}));
