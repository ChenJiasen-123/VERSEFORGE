"""Public controls mirrored from the GPU recitation.py presets (2026-12-05).

Only named presets and bounded scalar overrides cross the SSH boundary.
Clients cannot submit model paths, reference paths or shell arguments.
"""
import math

VOICES = {
    'xiamu': {'label': '夏木 · 柔情', 'model': 'IndexTTS-2.5 · e1 微调',
              'emotion': '温柔', 'speed': '中', 'revision': 'xiamu-e1'},
    'dongqing': {'label': '董卿 · 大气', 'model': 'IndexTTS-2.5 · 基座零样本',
                'emotion': '力量', 'speed': '快', 'revision': 'dongqing-base'},
}
EMOTIONS = {'力量': 'turn', '温柔': 'opening', '舒缓': 'closing',
            '明朗': 'development', '轻快': 'development', '自定': 'self'}
SPEEDS = {'快': 1.4, '中': 1.65, '慢': 1.9}
DEFAULTS = {'voice': 'xiamu', 'emotion': '温柔', 'speed': '中', 'candidate_count': 1,
            'emo_alpha': .8, 'duration_factor': None, 'loudness_lufs': -23.0}


def public_options():
    return {'voices': [{'id': key, **value} for key, value in VOICES.items()],
            'emotions': list(EMOTIONS), 'speeds': SPEEDS, 'defaults': dict(DEFAULTS),
            'limits': {'emo_alpha': [0, 1], 'duration_factor': [1.4, 1.9],
                       'loudness_lufs': [-30, -16], 'candidate_count': [1, 3]}}


def normalize_options(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('朗读设置包含不支持的选项。')
    result = {**DEFAULTS, **value}
    if any(not isinstance(result[key], str) or result[key] not in choices
           for key, choices in [('voice', VOICES), ('emotion', EMOTIONS), ('speed', SPEEDS)]):
        raise ValueError('请选择可用的朗读模型、情绪和语速。')
    if type(result['candidate_count']) is not int or not 1 <= result['candidate_count'] <= 3:
        raise ValueError('试听数量只能是 1–3 条。')
    for key, low, high in [('emo_alpha', 0, 1), ('duration_factor', 1.4, 1.9),
                           ('loudness_lufs', -30, -16)]:
        val = result[key]
        if val is None and key == 'duration_factor':
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not low <= val <= high:
            raise ValueError(f'{key} 须在 {low}–{high} 之间。')
        result[key] = float(val)
    return result


def request_payload(lines, options):
    options = normalize_options(options)
    gap = .06 if options['emotion'] in ('轻快', '明朗') else .18
    return {'voice': options['voice'], 'text': '\n'.join(lines),
            'emotion': options['emotion'], 'speed': options['speed'],
            'overrides': {'emo_alpha': options['emo_alpha'],
                          'duration_factor': options['duration_factor'],
                          'loudness_lufs': options['loudness_lufs'],
                          'segments': [{'text': line, 'gap': gap} for line in lines]}}
