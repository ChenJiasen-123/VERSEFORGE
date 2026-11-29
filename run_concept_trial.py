import concurrent.futures,json,pathlib
from classical_concept_agent import ConceptEvolution,CONFIG
from classical_agent import run_raw
from poetry_agent.client import DeepSeekClient,load_env
root=pathlib.Path(__file__).resolve().parent
load_env(root.parent/'poetry-agent/.env')
topics=json.loads((root/'research/classical-concept-new-topics-01.json').read_text(encoding='utf-8'))['topics']
def work(t):
 r=run_raw(t['prompt'],root/'runs/classical-concept-new-02'/t['id'],DeepSeekClient(model='deepseek-reasoner'),config=CONFIG,evolution_class=ConceptEvolution,progress=lambda s:print(t['id'],s,flush=True))
 print(t['id'],r['status'],flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(work,topics))
