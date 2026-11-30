"""Fresh text reviews of a saved candidate, without its plan or old scores.

This is not a submission certificate: contextual reading and meter remain required.
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from classical_diction import SYSTEM as DICTION, validate_diction
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.expression_review import review_expression
from poetry_agent.technique_review import review_technique
from poetry_agent.requirement_checks import safe_review
from experiments.classical_evolution.store import RunStore, digest


def run(directory, candidate_id, output):
    root = Path(__file__).resolve().parent
    load_env(root.parent / 'poetry-agent/.env')
    directory = Path(directory)
    binding = json.loads((directory/'binding.json').read_text(encoding='utf-8'))
    result = json.loads((directory/'result.json').read_text(encoding='utf-8'))
    candidate = next(c for c in result['archive'] if c['id'] == candidate_id)
    poem, topic, sources = candidate['poem'], binding['topic'], binding['sources']
    store = RunStore(Path(output), {'poem':poem,'topic':topic,'sources':sources,
        'origin':str(directory),'candidate_id':candidate_id,
        'review_code_sha256':digest({name:(root/name).read_text(encoding='utf-8') for name in (
            'review_study_candidate.py','poetry_agent/expression_review.py',
            'poetry_agent/technique_review.py','poetry_agent/requirement_checks.py','classical_diction.py')}),
        'scope':'Fresh text review only; no reading or meter certification'})
    def save(name, response):
        store.save(name, response)
    def diction():
        passages = {f'p{i}':line for i,line in enumerate(poem['lines'],1)}
        response = DeepSeekClient().complete(DICTION,json.dumps({'title':poem['title'],
            'passages':passages},ensure_ascii=False),timeout=90,max_tokens=6000,thinking='disabled')
        save('diction-provider.json',response)
        return validate_diction(json.loads(response['content']),passages)
    jobs = {
        'content': lambda:safe_review(topic['prompt'],poem,topic['requirements'],
            DeepSeekClient(),reference_sources=sources),
        'diction':diction,
        'expression':lambda:review_expression(topic['prompt'],poem,sources,DeepSeekClient(),
            save_response=lambda r:save('expression-provider.json',r)),
        'technique':lambda:review_technique(topic['prompt'],poem,sources,DeepSeekClient(),
            allusion_required=topic.get('allusion_required',False),
            save_response=lambda r:save('technique-provider.json',r)),
    }
    reports = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {name:pool.submit(fn) for name,fn in jobs.items()}
        for name,future in pending.items():
            try:
                reports[name] = future.result()
            except (ValueError,RuntimeError,KeyError,TypeError) as exc:
                reports[name] = {'status':'incomplete','error_type':type(exc).__name__}
            save(name+'-review.json',reports[name])
    save('result.json',{'poem':poem,'reports':reports,'delivery':'not_certified',
        'remaining':['contextual pronunciation','sourced meter','final submission review']})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory');parser.add_argument('candidate_id');parser.add_argument('output')
    args = parser.parse_args()
    run(args.directory,args.candidate_id,args.output)
