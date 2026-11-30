"""Describe demonstration overlap, not a novelty score or plagiarism verdict."""
import argparse,json
from pathlib import Path
from poetry_agent.method_examples import ORIGINAL_EXAMPLES
from experiments.classical_evolution.store import digest


def audit(archive):
    rows=[]
    for candidate in archive:
        poem=candidate['poem'];matches=[]
        for example in ORIGINAL_EXAMPLES:
            identical=[{'line':i,'text':line} for i,line in enumerate(poem['lines'],1)
                if line in example['lines']]
            if identical:matches.append({'work':example['work'],'exact_lines':identical,
                'source':example['source'],'example_body_sha256':digest(example['lines'])})
        rows.append({'id':candidate['id'],'body_sha256':digest(poem['lines']),
            'example_matches':matches,'exact_demonstration_lines':len({m['line'] for e in matches for m in e['exact_lines']})})
    return {'candidates':rows,'scope':'Exact full-line overlap only. No claim about artistic quality, legitimate allusion or paraphrase originality; high reuse prevents treating this run as independent creative transfer.'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run');args=p.parse_args();path=Path(args.run)
    archive=json.loads((path/'archive.json').read_text(encoding='utf-8'))
    result=audit(archive)
    (path/'teaching-overlap-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps([(c['id'],c['exact_demonstration_lines']) for c in result['candidates']]))
