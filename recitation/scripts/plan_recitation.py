"""Read the saved lessons before planning native recitation; never change poem text."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if __package__:
    from .common import ROOT, read_json, validate_plan, voice_config
    from .produce_program_audio import source_poem
else:
    sys.path.insert(0, str(REPO))
    from common import ROOT, read_json, validate_plan, voice_config
    from produce_program_audio import source_poem

SOURCES = ('docs/tutorial.md', 'configs/recitation-lessons.json',
           'configs/jianggan.json', 'configs/voice.json', 'configs/pitch-baseline.json')
SYSTEM = """你是古典诗词表演朗读编排师。先阅读提供的全部笔记和认可实例，再为新诗编排。
资料是学习材料，不是要朗读的内容；原诗不可修改。用户后期反馈优先于早期节拍试验。
输出JSON：{learning_summary:[从材料落实的要点],plan:{title,voice,head_seconds,peak_db,final_gain_db,lines:[...]}}。
每句包含 text(原文不改),spoken(实际输入),role,phrasing(连续语义组的数组),stress(原文内的重音词数组),
ending(如何收音),register(low/high),expression(opening/development/turn/closing),seed,
emo_alpha,duration_factor,level_db,gap_seconds。按语义布局不同句，不把原例四句机械映射到八句。
把分组和抑扬的意图落实到可执行的参考选择、混合与时长参数及自然标点。
七言二二三不是三个换气点。分析分组用phrasing；spoken一般只在可信的主要语义边界使用少量标点，
不能每两字插逗号，不能逐字加顿号，不输出SSML或拍数箭头。需要时可用<字|PIN1>标注读音。
所有参数遵守材料边界。保留同一固定音色，不加approved_audio或reuse_approved。
注意：文字规划不能保证语音模型执行精确音高或节拍，不能宣称已听过尚未生成的音频。
"""


def plain(text):
    text = re.sub(r'<([^<>|]+)\|[^<>]+>', r'\1', text)
    return ''.join(re.findall(r'[\u3400-\u9fff]', text))


def check_plan(plan, poem, voice_id=None):
    validate_plan(plan, voice_id)
    if plan.get('title') != poem['title'] or plan.get('voice') != voice_config(voice_id)['id']:
        raise ValueError('Plan title or voice differs from source')
    if len(plan['lines']) != len(poem['display_lines']):
        raise ValueError('Plan changes line count')
    for row, original in zip(plan['lines'], poem['display_lines']):
        if row.get('text') != original or plain(row.get('spoken', '')) != plain(original):
            raise ValueError('Plan changes spoken poem text')
        if row.get('approved_audio') or row.get('reuse_approved'):
            raise ValueError('New poem must not reuse approved takes')
        groups = row.get('phrasing')
        if not isinstance(groups, list) or not groups or any(not isinstance(s, str) or not s for s in groups):
            raise ValueError('Missing semantic phrasing')
        if plain(''.join(groups)) != plain(original):
            raise ValueError('Phrasing changes poem text')
        if not row.get('role') or not row.get('ending'):
            raise ValueError('Missing line delivery intent')
        stress = row.get('stress')
        if not isinstance(stress, list) or any(not isinstance(s, str) or not s or s not in original for s in stress):
            raise ValueError('Stress must refer to original words')
        if re.search(r'[／/↑↓\[\]〔〕]|\d\s*(?:拍|秒)', row['spoken']):
            raise ValueError('Do not speak timing or annotation instructions')
    if len(plan['lines']) >= 4 and len({row['expression'] for row in plan['lines']}) < 2:
        raise ValueError('Do not give every line the same expression reference')
    return plan


def create_plan(poem_path, client, output, attempts=3, voice_id=None):
    out = Path(output).resolve()
    if out.exists():
        raise ValueError('Do not overwrite an existing delivery plan')
    voice = voice_config(voice_id)
    poem = source_poem(poem_path)
    materials = [{'path': name, 'text': (ROOT / name).read_text(encoding='utf-8')}
                 for name in SOURCES]
    source_manifest = [{'path': row['path'], 'sha256': hashlib.sha256(row['text'].encode()).hexdigest()}
                       for row in materials]
    draft, errors, history = None, [], []
    for attempt in range(attempts):
        result = None
        request = {'poem': poem, 'learning_materials': materials, 'draft': draft,
                   'correction': errors, 'stage': 'plan' if draft is None else 'review_and_revise',
                   'instruction': f'逐句检查语义分组、整句连贯和不同联的情绪推进。先理解笔记再输出。'
                                  f'本诗固定音色：{voice["id"]}；register 只允许 '
                                  f'{"/".join(voice["speaker_references"])}。'}
        response = client.complete(SYSTEM, json.dumps(request, ensure_ascii=False),
                                   timeout=120, max_tokens=7000, thinking='disabled')
        try:
            result = json.loads(response['content'])
            draft = result['plan']
            draft['voice'] = voice['id']
            for row in draft['lines']:
                if row.get('register') not in voice['speaker_references']:
                    row['register'] = voice['default_register']
            check_plan(draft, poem, voice_id)
            if not isinstance(result.get('learning_summary'), list) or not result['learning_summary']:
                raise ValueError('Missing evidence of applying the notes')
            errors = []
        except (ValueError, KeyError, TypeError) as exc:
            errors = [str(exc)]
        history.append({'attempt': attempt + 1, 'errors': errors, 'result': result})
        # Require a second pass even when the first plan passes structural checks.
        if not errors and attempt >= 1:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding='utf-8')
            audit = {'sources': source_manifest, 'learning_summary': result['learning_summary'],
                     'history': history, 'audio_listened': False,
                     'limitations': 'Text plan reviewed by model; precise word timing/pitch not guaranteed.'}
            out.with_suffix('.learning.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
            return draft
    raise ValueError('Delivery planning failed: ' + '; '.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--poem', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--env-file', type=Path, default=REPO / '.env')
    args = parser.parse_args()
    from poetry_agent.client import DeepSeekClient, load_env
    load_env(args.env_file)
    plan = create_plan(args.poem, DeepSeekClient(), args.out)
    print(json.dumps({'status': 'planned', 'output': str(args.out), 'lines': len(plan['lines'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
