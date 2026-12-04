"""Offline, stdlib-only pool extraction and preregistered anonymous sampling."""
import json, hashlib, random, subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SEED = 7122026
RUNS = {6:'vfse-v2-gen6-dual-expand',4:'vfse-v2-gen4-wit',5:'vfse-v2-gen5-progression-expand'}
def dump(name, value):
    (HERE/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
def load(name):
    return json.loads((HERE/name).read_text(encoding='utf-8'))
def boundary():
    status=subprocess.check_output(['git','status','--porcelain=v1','-uall'],cwd=ROOT).decode('utf-8')
    status='\n'.join(x for x in status.splitlines() if 'experiments/vfse_v2_ga/judge_lab/' not in x)
    diff=subprocess.check_output(['git','diff','--binary','HEAD','--','.',':(exclude)experiments/vfse_v2_ga/judge_lab'],cwd=ROOT)
    return {'outside_status':status,'outside_diff_sha256':hashlib.sha256(diff).hexdigest()}
def main():
    if not (HERE/'boundary_before.json').exists(): dump('boundary_before.json',boundary())
    pool=[]; inputs=[]
    path=ROOT/'experiments/vfse_v2_ga/data/corpus.jsonl'
    inputs.append(path)
    for n,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1):
        p=json.loads(line)
        pool.append(dict(poem_id=p['poem_id'],source_group='corpus_'+p['split'],topic=p.get('topic',p['title']),title=p['title'],text=p['text'],old_v6=None,source_record=p,source_path=str(path.relative_to(ROOT)),source_index=n))
    for gen,run in RUNS.items():
        path=ROOT/f'experiments/vfse_v2_ga/runs/{run}/benchmark/benchmark.json'; inputs.append(path)
        data=json.loads(path.read_text(encoding='utf-8'))
        for group,block in data['groups'].items():
            if gen!=6 and group!='C': continue
            for i,e in enumerate(block['evaluations']):
                g=e['generation']
                assert e['ok'] and g['text'].strip()
                pool.append(dict(poem_id=f'g{gen}-{group}-{i:02d}-'+e['poem_id'][:12],original_poem_id=e['poem_id'],source_group=f'gen{gen}_{group}',topic=e['topic'],title=g['title'],text=g['text'],old_v6={'rubric_version':e['rubric_version'],'score':e['components']['literary_quality_raw'],'score_100':e['components']['literary_quality_score'],'components':e['components'],'judge':e['judge']},source_path=str(path.relative_to(ROOT)),source_index=i))
    dump('pool_v1.json',pool)
    dump('source_manifest.json',[{'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in inputs])
    rng=random.Random(SEED)
    strata=[ [p for p in pool if p['source_group']=='corpus_held_out'],[p for p in pool if p['source_group']=='gen6_C'],[p for p in pool if p['source_group'] in ('gen6_A','gen6_B')],[p for p in pool if p['source_group'] in ('gen4_C','gen5_C')]]
    selected=sum((rng.sample(s,4) for s in strata),[]); rng.shuffle(selected)
    key={f'P{i:02d}':p['poem_id'] for i,p in enumerate(selected,1)}
    dump('sample_key.json',{'seed':SEED,'mapping':key,'prior_exposure_note':'Schema inspection exposed Gen6 C 空夹值班 before sampling; mark this item if selected. Titles can themselves reveal familiarity; this is source-masked, not guaranteed cognitively blind.'})
    anonymous=[dict(anonymous_id=k,title=p['title'],text=p['text']) for k,p in zip(key,selected)]
    dump('anonymous_16.json',anonymous)
    print(json.dumps(anonymous,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
