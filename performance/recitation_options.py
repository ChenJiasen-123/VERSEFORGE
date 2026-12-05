"""Public controls mirrored from the GPU recitation.py presets (2026-12-05).

Only named presets and bounded scalar overrides cross the SSH boundary.
Clients cannot submit model paths, reference paths or shell arguments.
"""
import math

PIPELINE_REVISION = 'gpu-ctc-v7-title-pause'

VOICES = {
    'xiamu': {'label': '夏木 · 柔情', 'model': 'IndexTTS-2.5 · e1 微调',
              'emotion': '温柔', 'speed': '中', 'revision': 'xiamu-e1',
              'pitch_semitones': 0.0, 'peak_target': None,
              'note': '原声 ×0.75，不变调，峰值不归一'},
    'dongqing': {'label': '董卿 · 轻快', 'model': 'IndexTTS-2.5 · 基座零样本',
                 'emotion': '轻快', 'speed': '快', 'revision': 'dongqing-lite',
                 'pitch_semitones': 2.0, 'peak_target': 0.99,
                 'note': '默认 +2 半音重采样、峰值 0.99，语速同比加快'},
}
EMOTIONS = {'力量': 'turn', '温柔': 'opening', '舒缓': 'closing',
            '明朗': 'development', '轻快': 'development', '自定': 'self'}
SPEEDS = {'快': 1.4, '中': 1.65, '慢': 1.9}
DEFAULTS = {'voice': 'xiamu', 'emotion': '温柔', 'speed': '中', 'candidate_count': 1,
            'emo_alpha': .8, 'duration_factor': None, 'gain': .75, 'segments': None,
            'title_pause_s': None}


def public_options():
    return {'voices': [{'id': key, **value} for key, value in VOICES.items()],
            'emotions': list(EMOTIONS), 'speeds': SPEEDS, 'defaults': dict(DEFAULTS),
            'limits': {'emo_alpha': [0, 1], 'duration_factor': [1.4, 1.9],
                       'gain': [0, 1], 'candidate_count': [1, 3]}}


def normalize_options(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('朗读设置包含不支持的选项。')
    result = {**DEFAULTS, **value}
    pause = result['title_pause_s']
    if pause is not None and (type(pause) not in (int, float) or not math.isfinite(pause) or not 0 <= pause <= 2):
        raise ValueError('标题后停顿须为0–2秒。')
    segments = result['segments']
    if segments is not None:
        if not isinstance(segments, list) or not 1 <= len(segments) <= 128:
            raise ValueError('朗读分段须为1–128段。')
        cleaned = []
        for row in segments:
            if (not isinstance(row, dict) or set(row) != {'text', 'gap'}
                    or not isinstance(row['text'], str) or not row['text'].strip()
                    or len(row['text']) > 180 or '\n' in row['text'] or '/' in row['text']
                    or type(row['gap']) not in (int, float) or not math.isfinite(row['gap'])
                    or not 0 <= row['gap'] <= 2):
                raise ValueError('分段文字或停顿无效；每次停顿最多2秒。')
            cleaned.append({'text': row['text'].strip(), 'gap': float(row['gap'])})
        result['segments'] = cleaned
    if any(not isinstance(result[key], str) or result[key] not in choices
           for key, choices in [('voice', VOICES), ('emotion', EMOTIONS), ('speed', SPEEDS)]):
        raise ValueError('请选择可用的朗读模型、情绪和语速。')
    if type(result['candidate_count']) is not int or not 1 <= result['candidate_count'] <= 3:
        raise ValueError('试听数量只能是 1–3 条。')
    for key, low, high in [('emo_alpha', 0, 1), ('duration_factor', 1.4, 1.9),
                           ('gain', 0, 1)]:
        val = result[key]
        if val is None and key == 'duration_factor':
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not low <= val <= high:
            raise ValueError(f'{key} 须在 {low}–{high} 之间。')
        result[key] = float(val)
    return result


def request_payload(lines, options, *, title=None):
    options = normalize_options(options)
    gap = .06 if options['emotion'] in ('轻快', '明朗') else .18
    segments = options['segments'] or [{'text': line, 'gap': gap} for line in lines]
    plain = lambda text: ''.join(c for c in text if c.isalnum())
    if plain(''.join(s['text'] for s in segments)) != plain(''.join(lines)):
        raise ValueError('朗读分段与当前朗读稿文字不一致。')
    if title is not None:
        if not isinstance(title,str) or not title.strip() or len(title)>180 or '\n' in title or not any(c.isalnum() for c in title):
            raise ValueError('朗读需要有效标题。')
        # Whole-wave pitch resampling also shortens inserted silence.
        # Explicit pauses are measured on the delivered audio clock.
        pause = options['title_pause_s']
        ratio = 2 ** (VOICES[options['voice']]['pitch_semitones'] / 12)
        segments=[{'text':title.strip(),'gap':.8 if pause is None else pause * ratio},*segments]
    return {'voice': options['voice'], 'text': '\n'.join(([title.strip()] if title is not None else [])+lines),
            'emotion': options['emotion'], 'speed': options['speed'],
            'overrides': {'emo_alpha': options['emo_alpha'],
                          'duration_factor': options['duration_factor'],
                          'gain': options['gain'],
                          'pitch_semitones': VOICES[options['voice']]['pitch_semitones'],
                          'peak_target': VOICES[options['voice']]['peak_target'] if VOICES[options['voice']]['peak_target'] is not None else 0.99,
                          'segments': segments}}
