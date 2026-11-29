"""One fresh-topic, method-aware evolutionary trial; preserves all raw records."""
import json
from pathlib import Path
from classical_agent import run_raw
from classical_methods_agent import MethodsEvolution
from poetry_agent.client import DeepSeekClient,load_env

ROOT=Path(__file__).resolve().parent
PROMPT='写七绝一首：一位修船多年的老师傅，受邻家孩子托付，修一只漏水的玩具木船。探索你认为值得表达的体验，不预设感动或悲伤。至少一处用典，不限于某一典源；不能以匠心、传承等概念替代具体表达，也不要讲完典源故事。'


if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    result=run_raw(PROMPT,ROOT/'runs/methods-fresh-boat-01',DeepSeekClient(),hint='qijue',
        evolution_class=MethodsEvolution,
        config={'max_calls':75,'seconds':900,'generation_tokens':12000},
        progress=lambda phase:print(phase,flush=True))
    print(json.dumps({'status':result['status'],'budget':result['budget'],
        'scope':'fresh-topic creation trial; raw candidate status does not equal submission clearance'},ensure_ascii=False),flush=True)
