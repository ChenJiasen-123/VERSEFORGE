"""Two independent poems for direct comparison; no peer review or revision."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import urllib.request
import urllib.error
from .studio import run_studio

ROOT = Path(__file__).resolve().parents[1]
STYLE = '''目标诗风：现代、浪漫、自由、凝练、温暖、真实、新颖、深刻、生活化，各有侧重。
从题目中找到值得表达的关系，具体场景应承载感受。允许幻想、通感、坦率点明、口语和传统意象。
人称、像字、重复、标点均按实际作用选择，不设禁令。不以抒情总结代替发现。
古典手法自然服务表达，允许恰当用典、化用，不照抄或拼接原作。标题认真推敲。'''
GENRES = {'auto': '按原题选择', 'modern': '现代诗', 'wujue': '五言绝句',
    'qijue': '七言绝句', 'wulv': '五言律诗', 'qilv': '七言律诗', 'ci': '词'}


class QwenClient:
    def __init__(self):
        self.config = json.loads((ROOT / 'var/duel-connection.json').read_text(encoding='utf-8'))

    def request(self, path, data=None, timeout=600):
        req = urllib.request.Request('http://127.0.0.1:8791' + path,
            data=json.dumps(data, ensure_ascii=False).encode() if data is not None else None,
            headers={'Authorization': 'Bearer ' + self.config['token'], 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            try:
                message = json.load(exc).get('error', 'Qwen服务未完成请求')
            except Exception:
                message = 'Qwen服务未完成请求'
            raise RuntimeError(message) from None
        except (urllib.error.URLError, TimeoutError):
            raise RuntimeError('Qwen连接中断，请检查服务器隧道或稍后重试。') from None

    def generate(self, prompt, seed=42):
        return self.request('/generate', {'prompt': prompt, 'seed': seed, 'max_new_tokens': 1024})


class QwenAgentClient:
    """Use only the pinned Qwen model for every Agent call; never API fallback."""
    mock = False
    model = 'Verseforge-Poet · L3-SFT'

    def __init__(self, transport):
        self.transport = transport
        self.calls = []

    def complete(self, system, user, timeout=90, max_tokens=4096, **kwargs):
        instruction = ('你正在执行诗歌Agent的一个步骤。请遵守本步骤的JSON输出协议，'
                       '返回一个完整JSON对象，不要用诗歌代替审题或核对结果，不输出Markdown围栏。\n')
        prompt = instruction + system + '\n\n输入数据：\n' + user
        response = self.transport.request('/generate', {'prompt': prompt,
            'max_new_tokens': min(1536, max(256, max_tokens)), 'seed': 100 + len(self.calls)},
            timeout=max(600, timeout))
        self.calls.append({'request_system': system, 'request_user': user, 'response': response})
        if response.get('finish_reason') == 'length':
            raise RuntimeError('Qwen Agent步骤输出达到上限，未将截断结果当成完整JSON。')
        text = response['text'].strip()
        if text.startswith('```'):
            text = '\n'.join(text.splitlines()[1:]).strip()
            if text.endswith('```'):
                text = text[:-3].strip()
        try:
            obj = json.loads(text)
            if not isinstance(obj, dict):
                raise ValueError()
        except (ValueError, TypeError):
            raise RuntimeError('Qwen未按本步骤返回JSON，原始输出已保存；没有改用原模型代答。') from None
        # Transport-only normalization: preserve words, split embedded verse breaks.
        if isinstance(obj.get('title'), str) and isinstance(obj.get('lines'), list) and all(isinstance(x, str) for x in obj['lines']):
            normalized = []
            for line in obj['lines']:
                normalized.extend(line.replace('\\n', '\n').replace('\r\n', '\n').split('\n'))
            if normalized != obj['lines']:
                self.calls[-1]['format_normalization'] = 'split_embedded_line_breaks'
                obj['lines'] = normalized
        return {'content': json.dumps(obj, ensure_ascii=False), 'usage': {},
            'response_metadata': {'model': self.model, 'adapter_sha256': response.get('adapter_sha256'),
                                  'seed': response.get('seed')}}



def parse_poem(raw):
    """Preserve text; JSON structure only if model actually returned it."""
    text = raw.strip()
    if text.startswith('```'):
        text = '\n'.join(text.splitlines()[1:])
        if text.rstrip().endswith('```'):
            text = text.rstrip()[:-3].rstrip()
    try:
        value = json.loads(text)
        if isinstance(value, dict) and isinstance(value.get('title'), str) and isinstance(value.get('lines'), list) and value['lines'] and all(isinstance(x, str) for x in value['lines']):
            return {'title': value['title'], 'lines': value['lines']}
    except (ValueError, TypeError):
        pass
    lines = text.splitlines()
    if not lines:
        raise ValueError('模型返回空作品')
    # Blank separation is evidence of a title; never silently discard a first verse.
    if len(lines) >= 3 and not lines[1].strip():
        return {'title': lines[0].strip('*# '), 'lines': lines[2:]}
    return {'title': '未明确拟题', 'lines': lines}


def poem_text(poem):
    return poem['title'] + '\n\n' + '\n'.join(poem['lines'])


def run_duel(prompt, genre, preference, previous=None, progress=lambda _: None,
             original_runner=run_studio, qwen=None, api_client=None, style_mode='rpe_v6', qwen_mode='agent'):
    qwen = qwen or QwenClient()
    # Fail before paid API work if the GPU service cannot be reached.
    health = qwen.request('/health')
    if qwen_mode not in ('agent', 'direct'):
        raise ValueError('Qwen创作方式无效')
    qwen_agent = QwenAgentClient(qwen)
    brief = prompt + '\n体裁：' + GENRES[genre] + '\n用户偏好：' + preference
    if previous:
        brief += '\n本次是在以下已选作品基础上继续尝试：\n' + poem_text(previous)
    progress('dual_writing')
    sides = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = {
            'original': pool.submit(original_runner, brief, genre, preference,
                progress=lambda _: None, independent_editor=False, candidate_count=1, style_mode=style_mode, allow_revision=False),
            'qwen': (pool.submit(original_runner, brief, genre, preference, progress=lambda _: None,
                independent_editor=False, candidate_count=1, style_mode=style_mode,
                allow_revision=False, client=qwen_agent) if qwen_mode == 'agent' else
                pool.submit(qwen.generate, STYLE + '\n\n' + brief + '\n第一行独立写标题，空一行后写正文。只输出作品。'))}
        for side, future in tasks.items():
            try:
                value = future.result()
                if side == 'original' or qwen_mode == 'agent':
                    if not value.get('poem'):
                        raise RuntimeError(value.get('message', 'Agent未返回作品'))
                    sides[side] = {'label': '仓库Agent · 原模型' if side == 'original' else '仓库Agent · Qwen', 'model': value.get('model'),
                        'draft': value['poem'], 'final': value['poem'], 'agent_record': value, 'style_mode': style_mode}
                    if side == 'qwen':
                        sides[side]['agent_calls'] = qwen_agent.calls
                        sides[side]['qwen_mode'] = 'agent'
                else:
                    poem = parse_poem(value['text'])
                    sides[side] = {'label': health['model'], 'model': health['model'],
                        'draft': poem, 'final': poem, 'draft_record': value, 'qwen_mode': 'direct'}
            except Exception as exc:
                errors[side] = str(exc)[:300]
    if not sides:
        raise RuntimeError('双方生成失败：' + '; '.join(errors.values()))
    result = {'status': 'completed', 'mode': 'duel', 'model': 'dual',
        'sides': sides, 'errors': errors, 'qwen_version': health,
        'qwen_mode': qwen_mode, 'qwen_agent_calls': qwen_agent.calls,
        'selected': None, 'poem': next(iter(sides.values()))['final'],
        'notice': '双方独立生成，未进行互审或修订；尚未经用户审定。'}
    # Direct comparison is the default product flow. Keep existing historical
    # draft/final records readable, but do not issue review or revision calls.
    return result
