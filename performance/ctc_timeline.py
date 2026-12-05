"""Adapt the server v3 onset timeline without redistributing word durations."""
import math
from .recitation_options import PIPELINE_REVISION


def adapt_ctc(raw, lines, duration, source_sha, audio_sha):
    check = raw.get('check', {})
    if (check.get('audio_sha256') != source_sha or check.get('out_of_bounds_ok') is not True
            or abs(check.get('audio_duration_s', -1)-duration) > .002):
        raise ValueError('CTC 时间轴不属于当前音频或越界检查未通过。')
    expected = [(i, j, c) for i, line in enumerate(lines)
                for j, c in enumerate(c for c in line if c.isalnum())]
    raw_rows = raw.get('chars')
    # The server keeps a few punctuation rows (for example the middle dot in
    # "浣溪沙·过客") because its punctuation list is not exhaustive. The client
    # only counts alphanumeric characters, so drop those rows before comparing.
    rows = ([row for row in raw_rows
             if isinstance(row, dict) and isinstance(row.get('char'), str) and row['char'].isalnum()]
            if isinstance(raw_rows, list) else None)
    if not isinstance(rows, list) or len(rows) != len(expected) or not expected:
        raise ValueError('CTC 字数与所选诗稿不符。')
    mapped = []
    previous = 0.0
    for row, (line_index, char_index, char) in zip(rows, expected):
        a, b = row.get('start_s'), row.get('end_s')
        if (row.get('char') != char or any(type(x) not in (int, float) or not math.isfinite(x) for x in (a, b))
                or not previous <= a < b <= duration+.001 or type(row.get('estimated')) is not bool):
            raise ValueError('CTC 字符或时间边界无效；没有回退到均分时间轴。')
        mapped.append({**row, 'line_index': line_index, 'char_index': char_index,
                       'end_s': min(b, duration)})
        previous = b
    windows = []
    for i, line in enumerate(lines):
        chars = [c for c in mapped if c['line_index'] == i]
        if not chars:
            raise ValueError('CTC 无法为纯标点诗行建立时间锚点。')
        windows.append({'line': line, 'start_s': chars[0]['start_s'], 'end_s': chars[-1]['end_s']})
    text = {'audio_sha256': audio_sha, 'source_audio_sha256': source_sha,
            'duration': duration, 'confidence': 'ctc_onset', 'pipeline_revision': PIPELINE_REVISION,
            'estimated_chars': sum(c['estimated'] for c in mapped), 'chars': mapped,
            'pauses': raw.get('pauses', []), 'human_verified': False}
    face = {'audio': 'robot_16k.wav', 'duration': duration, 'lines': lines,
            'onsets': [w['start_s'] for w in windows], 'ends': [w['end_s'] for w in windows],
            'line_end': windows[-1]['end_s'], 'cues': [],
            'measurement': {'method': 'CTC v3 onset boundaries', 'lines': windows}}
    return text, face
