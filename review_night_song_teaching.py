"""Independent reviews of an explicitly assistant-recomposed teaching candidate."""
import argparse,json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.reading_packet import build_reading_packet,choose_contextual_entries
from poetry_agent.technique_review import review_technique
from poetry_agent.expression_review import review_expression
from poetry_agent.requirement_checks import safe_review
from classical_diction import SYSTEM as DICTION,validate_diction

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'research/night-song-teaching-01'
POEM={'title':'收摊后','lines':['收摊我与我周旋','市散清歌不计钱','曲到低回犹自改','还朝旧座唱从前']}
PROMPT='夜市收摊后，一位摊主独自在空街上练唱。写七绝一首，至少一处用典。立意、情绪与表达方式由你探索。'

def save(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def provider(name,response):
    clean={k:response[k] for k in ('content','usage','request_settings') if k in response}
    meta=response.get('response_metadata') or {}
    clean['provider']={k:meta.get(k) for k in ('id','model','started_utc','base_url')}
    save(name,clean)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--version',choices=['1','2','3'],default='1');args=parser.parse_args()
    if args.version=='2':
        OUT=ROOT/'research/night-song-teaching-02'
        POEM={**POEM,'lines':POEM['lines'][:-1]+['仍朝旧座唱从前']}
    if args.version=='3':
        OUT=ROOT/'research/night-song-teaching-03'
        POEM={**POEM,'lines':['灯前我与我周旋','市散清歌不计钱','曲到低回犹自改','空街唱到月西偏']}
    OUT.mkdir(parents=True,exist_ok=True);load_env(ROOT.parent/'poetry-agent/.env')
    sources=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:sources[k] for k in ('ningwo','liping')}
    save('candidate.json',{'poem':POEM,'profile':'ping_rhyme','prompt':PROMPT,'sources':sources,
        'origin':'Assistant recomposed from the API night-song study. Not an autonomous API output.',
        'status':'internal_candidate_requires_reviews_and_pronunciation'})
    packet=build_reading_packet(POEM);save('reading-packet.json',packet)
    def reading():
        value=choose_contextual_entries(packet,DeepSeekClient(),save_response=lambda r:provider('reading-provider.json',r))
        value.pop('response',None);save('reading-choices.json',value);return 'reading_proposed'
    def diction():
        passages={f'p{i}':s for i,s in enumerate(POEM['lines'],1)}
        response=DeepSeekClient().complete(DICTION,json.dumps({'title':POEM['title'],'passages':passages},ensure_ascii=False),timeout=90,max_tokens=6000,thinking='disabled')
        provider('diction-provider.json',response);value=validate_diction(json.loads(response['content']),passages)
        save('diction-review.json',value);return value['status']
    def technique():
        value=review_technique(PROMPT,POEM,sources,DeepSeekClient(),allusion_required=True,
            save_response=lambda r:provider('technique-provider.json',r))
        save('technique-review.json',value);return value['status']
    def content():
        value=safe_review(PROMPT,POEM,['七绝一首','夜市收摊后摊主独自在空街练唱','至少一处用典'],DeepSeekClient(),reference_sources=sources)
        save('content-review.json',value);return value['confirmed']
    def expression():
        value=review_expression(PROMPT,POEM,sources,DeepSeekClient(),save_response=lambda r:provider('expression-provider.json',r))
        save('expression-review.json',value);return value['status']
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending=[(name,pool.submit(fn)) for name,fn in [('reading',reading),('diction',diction),('technique',technique),('content',content),('expression',expression)]]
        for name,future in pending:
            try:print(name,future.result(),flush=True)
            except (ValueError,RuntimeError,KeyError,TypeError) as exc:
                save(name+'-failure.json',{'status':'incomplete','error_type':type(exc).__name__});print(name,'incomplete',flush=True)
