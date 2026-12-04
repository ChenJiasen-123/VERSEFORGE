"""Frozen trained generations: seven prompts, three independent poems each; no evolution."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4

from experiments.vfse_v2_ga.generator import GENERATOR_SYSTEM, generation_payload
from experiments.vfse_v2_ga.validation import validate_poem
from .classical_workshop import Calls
from .client import DeepSeekClient
from .core import Poem, check, load_g08_style_prompt
from .g08_expansion import expand_scene
from .studio import interpret_modular

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = Path(__file__).parent / 'data/generation-prompts'


def trained_prompts():
    manifest = json.loads((PROMPTS / 'manifest.json').read_text(encoding='utf-8'))
    rows = []
    for row in manifest['prompts']:
        text = (PROMPTS / row['file']).read_text(encoding='utf-8').strip()
        if hashlib.sha256(text.encode()).hexdigest() != row['sha256']:
            raise ValueError('已归档提示词校验失败：' + row['id'])
        if row['generation'] == 8 and text != load_g08_style_prompt():
            raise ValueError('Gen08 与本地复验原版不一致')
        rows.append({**row, 'text': text})
    if [row['generation'] for row in rows] != [1, 2, 4, 5, 6, 7, 8]:
        raise ValueError('固定候选须为 Gen01、Gen02、Gen04–Gen08；Gen03 跳过')
    return rows


def run_generation_showcase(prompt, preference='', *, client=None, expansion_enabled=True,
                            polish=False, directory=None, progress=lambda *args: None):
    rows = trained_prompts()
    directory = Path(directory or ROOT / 'var/generation-showcase' / uuid4().hex)
    directory.mkdir(parents=True, exist_ok=True)
    client = client or DeepSeekClient()
    transport = Calls(client, directory, max_calls=100, seconds=1200)
    record = {'mode': 'generation_showcase', 'style_engine': {'mode': 'g08_original'},
              'status': 'running', 'prompt': prompt, 'model': client.model, 'candidates': [],
              'expected_candidates': 21, 'missing_generations': [3], 'polish': polish,
              'expansion_enabled': expansion_enabled, 'audit_directory': str(directory)}

    def checkpoint(phase):
        (directory / 'record.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        progress(phase, record)

    checkpoint('planning')
    class Parser:
        model=client.model
        def complete(self, system, user, **kwargs):
            value,_=transport.call_json(purpose='constraint_parse',system=system,user=user,
                                       validator=lambda value: [] if isinstance(value,dict) else ['审题须为对象'],**kwargs)
            return {'content':json.dumps(value,ensure_ascii=False)}
    brief, task = interpret_modular(prompt, 'modern', preference, None, Parser(),
                                   expansion_mode='none', style_mode='g08_original')
    if task is None or task.genre != 'modern':
        raise ValueError('现代诗引擎只写现代诗；古典诗词请切换到 Gen08 古代诗歌。')
    record.update(brief=brief, task=asdict(task))
    if expansion_enabled:
        checkpoint('expanding')
    expansion = expand_scene(transport, prompt, preference, expansion_enabled)
    record['expansion'] = expansion
    config = {'generation': {'default_genre': 'modern', 'default_max_lines': task.max_lines,
                            'min_lines': 2, 'allow_stanza_breaks': True}}
    topic = {'topic': prompt, 'genre': 'modern', 'max_lines': task.max_lines,
             'requirements': '\n'.join(brief['requirements']) + '\n' + preference}

    def write(row, variant):
        identity = row['id'] + '-' + str(variant)
        result = {'id': identity, 'generation': row['generation'], 'variant': variant,
                  'prompt_sha256': row['sha256'], 'prompt_source': row['source']}
        try:
            payload = generation_payload(row['text'], topic, config, expansion_anchor=expansion)
            value, meta = transport.call_json(purpose='rpe_generate_poem', system=GENERATOR_SYSTEM,
                user=json.dumps(payload, ensure_ascii=False), max_tokens=8192,
                temperature=1., thinking='enabled', validator=validate_poem)
            original = {'title': value['title'].strip(), 'lines': [s.strip() for s in value['lines']]}
            poem = original
            if polish:
                poem, _ = transport.call_json(purpose='modern_polish', system=GENERATOR_SYSTEM,
                    user=json.dumps({**payload, 'draft': original,
                        'instruction': '保留本稿诗核和声口，只做一轮必要的语言打磨；不改变风格提示词。不作遗传迭代。只返回title和lines。'}, ensure_ascii=False),
                    max_tokens=8192, temperature=.5, thinking='enabled', validator=validate_poem)
            issues = check(Poem(poem['title'], [s for s in poem['lines'] if s]), task)
            result.update(status='completed', poem=poem, original=original, checks={'issues': issues}, meta=meta)
        except Exception as error:
            result.update(status='failed', error=str(error)[:350])
        return result

    checkpoint('writing')
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(write, row, variant) for row in rows for variant in (1, 2, 3)]
        for future in as_completed(futures):
            record['candidates'].append(future.result())
            record['candidates'].sort(key=lambda row: (row['generation'], row['variant']))
            checkpoint('writing')
    available = [row for row in record['candidates'] if row.get('poem')]
    selected = next((row for row in available if row['id'] == 'Gen08-1'), available[0] if available else None)
    if selected:
        record.update(poem=selected['poem'], selected_candidate_id=selected['id'])
    record.update(status='completed' if len(available) == 21 else 'partial',
                  elapsed_seconds=round(time.monotonic() - transport.started, 2), calls=transport.count)
    checkpoint('completed')
    return record
