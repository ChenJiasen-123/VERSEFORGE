import json, sys
import whisper

SRC = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\ref\source16k.wav'
OUT = r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\ref\segments.json'

model = whisper.load_model('tiny', download_root=r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts\cache\whisper')
res = model.transcribe(SRC, language='zh', fp16=False, verbose=False)
segs = [{'start': round(s['start'], 2), 'end': round(s['end'], 2), 'text': s['text'].strip()}
        for s in res['segments']]
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(segs, f, ensure_ascii=False, indent=1)
print('segments', len(segs))
for s in segs[:25]:
    print(s['start'], s['end'], s['text'][:40])
