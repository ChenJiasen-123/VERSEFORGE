"""Archive per-character source material, never mark a reading verified.

Missing registered senses require actual dictionary retrieval; a fixed small
registry must not become a vocabulary restriction on new poems.
"""
import argparse,hashlib,json,re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from poetry_agent.historical_sources import fetch_historical_entries
from poetry_agent.context_review import body_hash

ROOT=Path(__file__).resolve().parent

def collect(poem,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    chars=sorted(set(''.join(re.findall(r'[\u4e00-\u9fff]',''.join(poem['lines'])))))
    # Reuse only hash-verified publisher snapshots with their original raw HTML.
    cached={}
    for directory in (ROOT/'research',ROOT/'runs'):
        for path in directory.rglob('U*.json'):
            if not re.fullmatch(r'U[0-9A-F]{4}',path.stem):continue
            try:
                row=json.loads(path.read_text(encoding='utf-8'));char=row.get('character')
                html=path.with_suffix('.html')
                if (char in chars and row.get('sections') and html.exists() and
                    hashlib.sha256(html.read_bytes()).hexdigest()==row.get('sha256')):
                    cached.setdefault(char,(path,html,row))
            except (OSError,ValueError,TypeError):continue
    def obtain(char):
        if char in cached:
            path,html,row=cached[char]
            stem=f'U{ord(char):04X}'
            (output/(stem+'.html')).write_bytes(html.read_bytes())
            (output/(stem+'.json')).write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding='utf-8')
            return char,{'status':'material_available','origin':str(path.relative_to(ROOT)),
                'material':row,'reading_verified':False}
        try:return char,{'status':'fetched','material':fetch_historical_entries(char,output),'reading_verified':False}
        except (OSError,ValueError,TimeoutError):return char,{'status':'retrieval_failed','reading_verified':False}
    with ThreadPoolExecutor(max_workers=4) as pool:materials=dict(pool.map(obtain,chars))
    positions=[]
    for i,line in enumerate(poem['lines'],1):
        for j,char in enumerate(re.findall(r'[\u4e00-\u9fff]',line),1):
            positions.append({'id':f'{i}-{j}','line':line,'position':j,'character':char,
                'material_status':materials[char]['status'],'reading_verified':False})
    result={'poem':poem,'body_sha256':body_hash(poem['lines']),'materials':materials,'positions':positions,
        'scope':'Source collection only; no contextual sense, modern reading, historical tone or rhyme selected',
        'ready_for_submission':False}
    (output/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--output',required=True);args=p.parse_args()
    value=json.loads(Path(args.input).read_text(encoding='utf-8'))
    poem=value.get('candidate',value).get('poem',value)
    result=collect(poem,ROOT/args.output)
    print(json.dumps({'unique_characters':len(result['materials']),'positions':len(result['positions']),
        'unavailable':[c for c,m in result['materials'].items() if not m.get('material',{}).get('sections')],
        'ready_for_submission':False},ensure_ascii=False))
