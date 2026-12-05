#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
for attempt in $(seq 1 240); do
 if [ -f poetry_model/work/download-verified.json ] && poetry_model/.venv/bin/python -c 'import torch, transformers, accelerate, bitsandbytes' >/dev/null 2>&1; then break; fi
 sleep 5
done
poetry_model/.venv/bin/python -c 'import torch,transformers,bitsandbytes; print(torch.__version__,transformers.__version__,bitsandbytes.__version__,torch.cuda.is_available(),flush=True)'
./poetry_model/run.sh --prompt-file poetry_model/work/smoke-prompt.txt --max-new-tokens 64 --output poetry_model/work/smoke.json
./poetry_model/run.sh --prompt-file poetry_model/work/poem-prompt.txt --max-new-tokens 384 --output poetry_model/work/poem-smoke.json
bootstrap/bin/uv pip freeze --python poetry_model/.venv/bin/python > poetry_model/requirements.lock.txt
poetry_model/.venv/bin/python - <<'PY'
from pathlib import Path
import json,datetime
p=Path('poetry_model/work/deployment.json');d=json.loads(p.read_text());smoke=json.loads(Path('poetry_model/work/smoke.json').read_text());poem=json.loads(Path('poetry_model/work/poem-smoke.json').read_text());assert smoke['response'].strip() and poem['response'].strip()
d.update({'status':'verified','verified_inference':True,'verified_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'smoke_result':'work/smoke.json','poem_result':'work/poem-smoke.json','peak_allocated_gib':max(smoke['peak_allocated_gib'],poem['peak_allocated_gib'])});p.write_text(json.dumps(d,ensure_ascii=False,indent=2));print('DEPLOYMENT_VERIFIED',flush=True)
PY
