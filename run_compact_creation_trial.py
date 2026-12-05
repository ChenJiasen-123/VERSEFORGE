"""One compact-writing trial and unchanged complete submission review."""
import json
from dataclasses import asdict
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from poetry_agent.compact_creation import SYSTEM,writer_input
from experiments.classical_evolution.engine import make_task,task_target
from experiments.classical_evolution.store import RunStore,RecordedClient,digest
from classical_submission import finalize_classical
from collect_poem_reading_materials import collect

ROOT=Path(__file__).resolve().parent

def run():
    prior=ROOT/'runs/fuzhou-method-transfer-01'
    binding=json.loads((prior/'binding.json').read_text(encoding='utf-8'))
    plans=json.loads((prior/'plans.json').read_text(encoding='utf-8'))
    plan=plans[0];topic=binding['topic'];sources=binding['sources']
    payload=writer_input(topic,plan,sources,task_target(make_task(topic)))
    store=RunStore(ROOT/'runs/compact-classical-writing-01',{'topic':topic,'prewriting_sha256':digest(plan),
        'writer_system':SYSTEM,'writer_input':payload,'model':'deepseek-v4-pro','max_calls':10,'seconds':300,
        'scope':'New compact-context protocol trial; not a continuation or reset of the exhausted/terminal prior studies, not isolated causal evidence. One verse and one full review, no claim of multi-round verse refinement.'})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),store,max_calls=10,seconds=300,generation_tokens=12000)
    response=api.call('compact-writer',SYSTEM,payload,max_tokens=6000,thinking='disabled')
    poem=asdict(Poem.parse(response['content']));store.save('written.json',poem)
    materials=store.path/'reading-materials';collect(poem,materials)
    registry=json.loads((ROOT/'poetry_agent/data/reviewed-reading-cards.json').read_text(encoding='utf-8'))['cards']
    final=finalize_classical(topic,poem,sources,registry,api,store.path/'delivery',max_rounds=1,
        seconds=max(1,300-api.summary()['elapsed_seconds']),reading_material_directory=materials)
    store.save('result.json',{'final':final,'budget':api.summary(),'poem':poem,
        'submission':final.get('poem') if final.get('status')=='ready_to_submit' else None})
    print(json.dumps({'status':final['status'],'calls':api.summary()['calls']},ensure_ascii=False))

if __name__=='__main__':run()
