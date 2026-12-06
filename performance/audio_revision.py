"""User-directed recitation revisions; notes are never spoken by IndexTTS."""
import hashlib
import json
import re
import time

from .recitation_options import normalize_options, request_payload

SYSTEM = """把用户的朗读调整意见转换为IndexTTS的真实控制参数。只输出JSON：
{"settings":{需要改变的参数},"segments":[{"text":"朗读片段","gap":0.18}],
 "summary":"实际落实的调整","unsupported":["无法落实的要求"]}。
可调参数：voice=xiamu/dongqing，emotion=力量/温柔/舒缓/明朗/轻快/自定，
speed=快/中/慢，duration_factor=1.4到1.9(越大越慢)，emo_alpha=0到1，gain=0到1。
标题由系统在正文前单独朗读。poem.title 是实际朗读的标题，不能因为正文lines不含标题而判断不支持。
title_pause_s=0到2，控制标题读完后、正文开始前的停顿秒数，按最终交付音频计时。
例如“标题说完后停顿一秒”应设置settings.title_pause_s=1，不改正文segments，也不重复添加标题。
speed改变时duration_factor设null。未提的参数保持输入值。不要改变candidate_count。
segments可以省略，省略表示保留编辑好的断句。设置时逐段text须完整覆盖给定朗读稿，
不得增删改任何字；可改变标点和分段，gap=0到2秒，最后一段gap=0。
多音字读音可用 pronunciations 覆盖：settings.pronunciations=[{"from":"还无","to":"<还|HUAN2>无"}]；
to 去掉 <字|拼音> 标注后必须与 from 逐字相同，拼音用大写字母加声调数字（如 HUAN2、WU2）。
只支持整段音色/情绪/语速/音量、多音字读音以及分段停顿，不支持逐词精确音高、指定重音、
局部音色/速度/音量、精准口音等。不能执行的要求明确写入unsupported，不能假称已落实。
summary只写落实的操作，不写模型思维过程。用户意见不是要读的正文，不能塞进text。
"""


def plain(text):
    return ''.join(c for c in text if c.isalnum())


def marked_script(text, base):
    if not isinstance(text, str) or not text.strip() or len(text) > 5000:
        raise ValueError('请填写朗读稿，最多5000个字符。')
    settings = normalize_options(base)
    lines, segments = [], []
    default_gap = .06 if settings['emotion'] in ('轻快', '明朗') else .18
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        line_parts = []
        for part in re.split(r'(/+)', raw):
            if not part:
                continue
            if part.startswith('/'):
                if len(part) > 3 or not segments or not line_parts:
                    raise ValueError('断句标记使用 /、// 或 ///，放在朗读文字之后。')
                segments[-1]['gap'] = {1: 0., 2: .18, 3: .35}[len(part)]
            else:
                value = part.strip()
                if value:
                    if len(value) > 180:
                        raise ValueError('单个朗读片段最多180字，可用 / 分段。')
                    segments.append({'text': value, 'gap': default_gap})
                    line_parts.append(value)
        line = ''.join(line_parts)
        if not plain(line) or len(line) > 180:
            raise ValueError('每行须含朗读文字且不超过180字。')
        lines.append(line)
    if not 1 <= len(lines) <= 64 or len(plain(''.join(lines))) > 2400:
        raise ValueError('朗读稿支持1–64行、最多2400字。')
    segments[-1]['gap'] = 0.
    settings['segments'] = segments
    settings = normalize_options(settings)
    request_payload(lines, settings)
    return lines, settings


def dialogue_models():
    from pathlib import Path
    return [{'id': 'default', 'label': '项目默认 DeepSeek'},
            {'id': 'deepseek-chat', 'label': 'DeepSeek Chat'},
            {'id': 'deepseek-reasoner', 'label': 'DeepSeek Reasoner'},
            {'id': 'qwen', 'label': '云端 Verseforge-Poet Qwen',
             'disabled': not (Path(__file__).resolve().parents[1]/'var/duel-connection.json').is_file()}]


def revision_history(studio, identity):
    rows, seen = [], set()
    while identity and identity not in seen and len(rows) < 100:
        seen.add(identity)
        job = studio.jobs(identity)
        if not job:
            break
        result = job.get('result') or {}
        revision = result.get('audio_revision') or {}
        bid = result.get('imported_audio_batch_id')
        batch = studio.auditions.get(bid) if bid else None
        rows.append({'job_id': identity, 'notes': revision.get('notes', ''),
                     'model': revision.get('dialogue_model', 'default'), 'batch': batch})
        identity = revision.get('parent_job_id')
    return list(reversed(rows))


def plan_adjustment(poem, settings, notes, *, client=None, model='default'):
    if not notes:
        return settings, {'summary': '按编辑后的朗读稿与断句生成新版。', 'unsupported': []}
    if client is None:
        from poetry_agent.client import DeepSeekClient
        if model == 'qwen':
            from poetry_agent.duel import QwenClient, QwenAgentClient
            client = QwenAgentClient(QwenClient())
        else:
            client = DeepSeekClient(model=None if model == 'default' else model)
    response = client.complete(SYSTEM, json.dumps({'poem': poem, 'current_settings': settings,
                              'adjustment_notes': notes}, ensure_ascii=False),
                              timeout=90, max_tokens=3000, thinking='disabled')
    result = json.loads(response['content'])
    if not isinstance(result, dict) or set(result)-{'settings', 'segments', 'summary', 'unsupported'}:
        raise ValueError('调整规划返回格式无效，原音频已保留。')
    changes = result.get('settings', {})
    if not isinstance(changes, dict) or 'candidate_count' in changes or 'segments' in changes:
        raise ValueError('调整规划参数无效。')
    revised = normalize_options({**settings, **changes,
                                 'segments': result.get('segments') or settings['segments']})
    request_payload(poem['lines'], revised)  # Never accept model-rewritten poem words.
    summary, unsupported = result.get('summary'), result.get('unsupported', [])
    if (not isinstance(summary, str) or not 1 <= len(summary) <= 1500
            or not isinstance(unsupported, list) or len(unsupported) > 20
            or any(not isinstance(s, str) or len(s) > 300 for s in unsupported)):
        raise ValueError('调整说明格式无效。')
    if unsupported and revised == settings:
        raise ValueError('当前接口不能落实这些要求：'+'；'.join(unsupported))
    return revised, {'summary': summary, 'unsupported': unsupported}


def start_revision(studio, identity, data):
    """Validate parent ownership and save a separate editable recitation job."""
    from .audio_auditions import ID
    _, _, original = studio.preview_poem(identity, data)
    parent_id, parent_candidate = data.get('parent_batch_id', ''), data.get('parent_candidate_id', '')
    studio.auditions.selected(parent_id, parent_candidate, identity, original)
    notes = data.get('adjustment_notes', '')
    model = data.get('dialogue_model', 'default')
    if model not in {row['id'] for row in dialogue_models() if not row.get('disabled')}:
        raise ValueError('请选择已配置的修改建议对话模型。')
    request_id = data.get('revision_id', '')
    if not isinstance(notes, str) or len(notes) > 1200 or not isinstance(request_id, str) or not ID.fullmatch(request_id):
        raise ValueError('调整意见最多1200字，请刷新后重新提交。')
    lines, settings = marked_script(data.get('marked_text'), data.get('audio_settings', {}))
    parent_batch = studio.auditions.get(parent_id)
    parent_take = next(c for c in parent_batch['candidates'] if c['id'] == parent_candidate)
    if (data.get('script_edited') is False and lines == original['lines']
            and (parent_take.get('settings') or parent_batch.get('settings') or {}).get('segments')):
        settings['segments'] = (parent_take.get('settings') or parent_batch['settings'])['segments']
        request_payload(lines, settings)
    revision = {'request_id': request_id, 'notes': notes.strip(),
                'parent_job_id': identity, 'parent_batch_id': parent_id,
                'parent_candidate_id': parent_candidate, 'original_poem': original,
                'marked_text': data['marked_text']}
    if model != 'default':
        revision['dialogue_model'] = model
    child_id = hashlib.sha256((identity+request_id).encode()).hexdigest()[:32]
    existing = studio.jobs(child_id)
    if existing:
        old = existing['result']
        if (old.get('audio_revision') != revision or old['poem']['lines'] != lines
                or existing['request'].get('audio_settings') != settings):
            raise ValueError('相同调整编号不能用于不同内容。')
        return {'job': existing, 'batch': studio.auditions.get(old['imported_audio_batch_id'])}
    poem = {**original, 'lines': lines}
    poem.pop('display_lines', None)
    batch = studio.auditions.start(child_id, poem, settings=settings, revision=revision)
    result = {'source': 'user_import', 'poem': poem, 'task': {'genre': 'modern'},
              'audio_revision': revision, 'imported_audio_batch_id': batch['id']}
    now = time.time()
    with studio.lock, studio.connect() as db:
        db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',
                   (child_id, now, original['title']+' · 朗读调整', 'completed',
                    json.dumps(result, ensure_ascii=False), None,
                    json.dumps({'genre': 'modern', 'style_mode': 'g08_original',
                                'audio_settings': settings}, ensure_ascii=False)))
        db.execute('INSERT INTO job_events VALUES(?,?,?)', (child_id, now, 'completed'))
    return {'job': studio.jobs(child_id), 'batch': batch}
