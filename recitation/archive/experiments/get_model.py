import os
from pathlib import Path

from modelscope.hub.api import ModelScopeConfig

ROOT = Path(r'C:\Users\Copernicus\Documents\deepseek-harness\default-workspace\tts')
cred = ROOT / 'ms' / 'cred'
cred.mkdir(parents=True, exist_ok=True)
ModelScopeConfig.path_credential = str(cred)

from modelscope import snapshot_download

p = snapshot_download('iic/CosyVoice2-0.5B', cache_dir=str(ROOT / 'models'))
print('MODEL_DIR', p)
