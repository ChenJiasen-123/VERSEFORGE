"""Same-input writer comparison followed by fresh autonomous final review."""
import json
from pathlib import Path
from dataclasses import asdict
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from classical_submission import finalize_classical
from collect_poem_reading_materials import collect
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent

def run():
    original=ROOT/'runs/fuzhou-method-evolution-03'
    recovery=ROOT/'runs/fuzhou-method-evolution-recovery-04'
    binding=json.loads((original/'binding.json').read_text(encoding='utf-8'))
    previous=json.loads((recovery/'result.json').read_text(encoding='utf-8'))
    reference=json.loads((recovery/'calls/kernel-write-initial-1.json').read_text(encoding='utf-8'))
    request=reference['request'];remaining=32-previous['cumulative_calls']
    if remaining<8:raise ValueError('insufficient original call budget for writer and one full review')
    store=RunStore(ROOT/'runs/fuzhou-writer-model-comparison-05',{
        'reference_request_sha256':reference['request_sha256'],'reference_model':request['model'],
        'comparison_model':'deepseek-v4-pro','prior_calls':previous['cumulative_calls'],
        'original_total_cap':32,'remaining_cap':remaining,'phase_seconds':400,
        'scope':'One stochastic same-input/model-setting comparison; not a controlled ranking or a new creative budget. Final review uses comparison model and fresh source material.'})
    load_env(ROOT.parent/'poetry-agent/.env')
    api=RecordedClient(DeepSeekClient(model='deepseek-v4-pro'),store,max_calls=remaining,seconds=400,generation_tokens=12000)
    response=api.call('same-input-writer',request['system'],request['user'],**request['settings'])
    poem=asdict(Poem.parse(response['content']));store.save('written.json',poem)
    materials=store.path/'reading-materials';collect(poem,materials)
    registry=json.loads((ROOT/'poetry_agent/data/reviewed-reading-cards.json').read_text(encoding='utf-8'))['cards']
    final=finalize_classical(binding['topic'],poem,binding['sources'],registry,api,store.path/'delivery',
        max_rounds=1,seconds=max(1,400-api.summary()['elapsed_seconds']),reading_material_directory=materials)
    store.save('result.json',{'poem':poem,'final':final,'budget':api.summary(),
        'cumulative_calls':previous['cumulative_calls']+api.summary()['calls'],
        'submission':final.get('poem') if final.get('status')=='ready_to_submit' else None})
    print(json.dumps({'status':final.get('status'),'cumulative_calls':previous['cumulative_calls']+api.summary()['calls'],
        'budget':api.summary()},ensure_ascii=False))

if __name__=='__main__':run()
