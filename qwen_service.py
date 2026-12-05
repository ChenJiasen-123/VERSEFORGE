"""Deploy on GPU host. Loopback-only, serialized, lazy L3 inference."""
import gc
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
ROOT = Path(__file__).resolve().parent
ADAPTER = ROOT / 'work/train/l3-sft/adapter'
TOKEN = (ROOT / 'configs/duel-service.token').read_text().strip()
LOCK = threading.Lock()
model = tokenizer = None
last_used = 0
status = 'idle'
revision = hashlib.sha256((ADAPTER / 'adapter_model.safetensors').read_bytes()).hexdigest()


def release():
    global model, tokenizer, status
    model = tokenizer = None
    gc.collect()
    import torch
    torch.cuda.empty_cache()
    status = 'idle'


def generate(data):
    global model, tokenizer, last_used, status
    import torch
    from transformers import AutoTokenizer, AutoModelForImageTextToText, BitsAndBytesConfig, set_seed
    if model is None:
        status = 'waiting_gpu'
        deadline = time.monotonic() + 180
        while torch.cuda.mem_get_info()[0] < 14 * 1024**3:
            if time.monotonic() >= deadline:
                raise RuntimeError('GPU忙，尚无足够显存；请稍后重试。')
            time.sleep(2)
        status = 'loading'
        path = ROOT / 'models/Qwen3.5-9B'
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token_id = tokenizer.eos_token_id
        base = AutoModelForImageTextToText.from_pretrained(
            path, device_map={'': 'cuda:0'}, dtype=torch.bfloat16,
            local_files_only=True, attn_implementation='sdpa', use_kernels=False,
            quantization_config=BitsAndBytesConfig(load_in_4bit=True,
                bnb_4bit_quant_type='nf4', bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16))
        from peft import PeftModel
        model = PeftModel.from_pretrained(base, ADAPTER).eval()
    status = 'generating'
    set_seed(data.get('seed', 42))
    # L3 was trained with user/assistant chat; preserve its inference template.
    inputs = tokenizer.apply_chat_template([{'role': 'user', 'content': data['prompt']}],
        tokenize=True, add_generation_prompt=True, enable_thinking=False,
        return_tensors='pt', return_dict=True).to('cuda:0')
    if inputs['input_ids'].shape[-1] > 4096:
        raise ValueError('输入过长，请缩短题目或评语。')
    limit = data.get('max_new_tokens', 768)
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=limit, do_sample=True,
            temperature=.7, top_p=.8, top_k=20,
            pad_token_id=tokenizer.pad_token_id)
    generated = output[0, inputs['input_ids'].shape[-1]:]
    result = {'text': tokenizer.decode(generated, skip_special_tokens=True),
        'model': 'Verseforge-Poet · L3-SFT', 'adapter': str(ADAPTER),
        'adapter_sha256': revision, 'tokens': len(generated),
        'finish_reason': 'length' if len(generated) >= limit else 'stop',
        'seed': data.get('seed', 42)}
    last_used = time.monotonic()
    status = 'ready'
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        return secrets.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + TOKEN)

    def do_GET(self):
        if not self.authorized():
            return self.send(401, {'error': 'Unauthorized'})
        if self.path != '/health':
            return self.send(404, {'error': 'Not found'})
        self.send(200, {'application': 'Verseforge-Qwen', 'status': status,
            'model': 'Verseforge-Poet · L3-SFT', 'adapter_sha256': revision,
            'adapter': str(ADAPTER), 'idle_release_seconds': 300})

    def do_POST(self):
        global status, last_used
        if not self.authorized():
            return self.send(401, {'error': 'Unauthorized'})
        if self.path not in ('/generate', '/release'):
            return self.send(404, {'error': 'Not found'})
        try:
            n = int(self.headers.get('Content-Length', '0'))
            if not 0 < n <= 60000:
                raise ValueError('输入长度无效')
            data = json.loads(self.rfile.read(n))
            if self.path == '/generate':
                if not isinstance(data.get('prompt'), str) or not 1 <= len(data['prompt']) <= 18000:
                    raise ValueError('题目长度无效')
                if type(data.get('max_new_tokens', 768)) is not int or not 16 <= data.get('max_new_tokens', 768) <= 1536:
                    raise ValueError('输出上限无效')
                if type(data.get('seed', 42)) is not int:
                    raise ValueError('种子无效')
        except (ValueError, TypeError, AttributeError):
            return self.send(400, {'error': '请求格式或长度无效'})
        if not LOCK.acquire(blocking=False):
            return self.send(429, {'error': '模型正在处理另一个请求，请稍后重试。'})
        try:
            if self.path == '/release':
                release()
                result = {'released': True}
            else:
                result = generate(data)
            self.send(200, result)
        except Exception as exc:
            last_used = time.monotonic()
            status = 'error'
            self.send(503, {'error': str(exc)[:300]})
        finally:
            LOCK.release()


def idle_cleanup():
    while True:
        time.sleep(15)
        if model is not None and time.monotonic() - last_used > 300 and LOCK.acquire(False):
            try:
                if model is not None and time.monotonic() - last_used > 300:
                    release()
            finally:
                LOCK.release()


if __name__ == '__main__':
    threading.Thread(target=idle_cleanup, daemon=True).start()
    print('Verseforge-Qwen on 127.0.0.1:8790', flush=True)
    ThreadingHTTPServer(('127.0.0.1', 8790), Handler).serve_forever()
