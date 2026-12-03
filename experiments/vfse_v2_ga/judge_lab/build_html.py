import json,base64
from build_pool import HERE,load
pairs=json.dumps(load('blind_pairs_v1.json'),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
key=base64.b64encode(json.dumps(load('blind_key_v1.json'),ensure_ascii=False,separators=(',',':')).encode('utf-8')).decode('ascii')
html=(HERE/'poetry_blind_test.template.html').read_text(encoding='utf-8').replace('__PAIRS__',pairs).replace('__KEY__',key)
(HERE/'poetry_blind_test.html').write_text(html,encoding='utf-8')
print('Built self-contained HTML',len(html),'characters')
