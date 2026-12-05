"""下载中文 wav2vec2 CTC 模型（用于字符级强制对齐），走 hf-mirror。"""
import os
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HOME", "/home/cwadmin/verseforge-gpu/recitation/work/hf_cache")

from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

MODEL = "jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn"
OUT = "/home/cwadmin/verseforge-gpu/recitation/work/asr_models/wav2vec2-zh-cn"

proc = Wav2Vec2Processor.from_pretrained(MODEL)
model = Wav2Vec2ForCTC.from_pretrained(MODEL)
proc.save_pretrained(OUT)
model.save_pretrained(OUT)
print("saved to", OUT)
print("vocab size:", model.config.vocab_size)
print("sample tokens:", proc.tokenizer.convert_ids_to_tokens([0, 1, 2, 3, 4, 5, 100, 200, 300, 400, 500]))
