"""Assistant-authored teaching candidate; independent API reviews, not API verse."""
import hashlib,json,shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.context_review import body_hash
from poetry_agent.expression_review import review_expression
from poetry_agent.technique_review import review_technique
from poetry_agent.parallelism_review import review_parallelism
from poetry_agent.historical_sources import fetch_historical_entries
from poetry_agent.reading_packet import build_reading_packet
from classical_diction import SYSTEM,validate_diction
from experiments.classical_evolution.store import RunStore,RecordedClient

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'research/fuzhou-qilv-teaching-01'
PROMPT='七律：福州送友人远赴台湾留学。正文不得出现福州、台湾两个词语。'
POEM={'title':'榕城送友之鲲岛','lines':[
 '榕阴送客海云平','负笈东溟趁晓晴','鲲岛青灯参旧说','闽江短烛候新声',
 '嘤鸣不必同栖树','丽泽何曾限一城','异日归来休笑我','重开旧卷待君评']}


def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('famu','lize')}
    store=RunStore(OUT,{'prompt':PROMPT,'poem':POEM,'sources':sources,
      'origin':'Assistant original verse, not API-written, not user-approved, not automatically added as positive teaching',
      'scope':'One clearly attributed teaching candidate; no autonomous stability claim'})
    store.save('poem.json',POEM)
    store.save('reading-packet.json',build_reading_packet(POEM))
    api=RecordedClient(DeepSeekClient(),RunStore(OUT/'api',{'parent':store.binding_hash}),max_calls=6,seconds=180)
    class Adapter:
        counter=0
        def complete(self,system,user,**kw):
            self.counter+=1;print('review-'+str(self.counter),flush=True)
            return api.call(f'review-{self.counter}',system,json.loads(user),thinking='disabled',max_tokens=kw.get('max_tokens',6000))
    adapter=Adapter();reports={}
    jobs={'expression':lambda:review_expression(PROMPT,POEM,sources,adapter),
          'technique':lambda:review_technique(PROMPT,POEM,sources,adapter),
          'parallelism':lambda:review_parallelism(POEM,adapter)}
    for name,fn in jobs.items():
        try:reports[name]=fn()
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:reports[name]={'status':'incomplete','error':type(exc).__name__}
        store.save('text-reviews.json',reports)
    passages={f'p{i}':s for i,s in enumerate(POEM['lines'],1)}
    raw=adapter.complete(SYSTEM,json.dumps({'title':POEM['title'],'passages':passages},ensure_ascii=False),max_tokens=6000)
    try:reports['diction']=validate_diction(json.loads(raw['content']),passages)
    except (ValueError,KeyError,TypeError) as exc:reports['diction']={'status':'incomplete','error':type(exc).__name__}
    store.save('text-reviews.json',reports)
    store.save('review-budget.json',api.summary())
    # Raw sources may be reused only with their exact archived-byte hash.
    cached={}
    for folder in (ROOT/'research',ROOT/'runs'):
        for p in folder.glob('**/sources/U*.json'):
            try:
                obj=json.loads(p.read_text(encoding='utf-8'));raw=p.with_suffix('.html')
                if raw.exists() and hashlib.sha256(raw.read_bytes()).hexdigest()==obj['sha256']:
                    cached.setdefault(obj['character'],(p,raw))
            except (ValueError,KeyError,TypeError):continue
    directory=OUT/'sources';directory.mkdir(exist_ok=True)
    def fetch(char):
        if char in cached:
            src,html=cached[char]
            if src.resolve()!=(directory/src.name).resolve():
                shutil.copy2(src,directory/src.name);shutil.copy2(html,directory/html.name)
            return {'character':char,'status':'cached_hash_verified'}
        try:
            value=fetch_historical_entries(char,directory)
            return {'character':char,'status':value['status']}
        except Exception as exc:return {'character':char,'status':'fetch_failed','error':type(exc).__name__}
    with ThreadPoolExecutor(max_workers=4) as pool:
        material=list(pool.map(fetch,sorted(set(''.join(POEM['lines'])))))
    store.save('source-materials.json',{'body_sha256':body_hash(POEM['lines']),'materials':material,'reading_verified':False})
    print(json.dumps({'text_statuses':{k:v['status'] for k,v in reports.items()},'source_materials':len(material),
       'failed_sources':[m for m in material if m['status'] in ('fetch_failed','unusable_source')]},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
