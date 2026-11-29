"""Ending-only editorial exercise after explicit user feedback, not autonomous writing."""
import json,re
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task
from poetry_agent.technique_review import SYSTEM as TECHNIQUE,validate_technique
from classical_diction import SYSTEM as DICTION,validate_diction
from experiments.classical_evolution.store import RunStore,RecordedClient
from experiments.classical_evolution.engine import known_checks

ROOT=Path(__file__).resolve().parent
FIRST=['收摊我与我周旋','市散清歌不计钱','曲到低回犹自改']
PROMPT='夜市收摊后，一位摊主独自在空街上练唱。写七绝一首，至少一处用典。立意、情绪与表达方式由你探索。'

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    source=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))['ningwo']
    sources={'ningwo':source};task=Task(PROMPT,genre='qijue',qijue_pattern='ping_rhyme')
    system=('为已成形的前三句写三种不同末句。保持前三句原文，末句承接不计钱却仍认真打磨歌声的体验。'
        '不另添未经铺垫的旧人、旧事或怀念；不补一段故事来解释旧座。'
        '以自然可感的语言深化当前关系，不改成道德口号。'
        '每种末句七字，基本谱平平仄仄仄平平，与旋、钱押平水下平一先。按句义辨音，勿选音凑谱。'
        '用典已由前三句承担，不必末句再添典或重复解释。只返回JSON {"endings":[{"id":"a","line":"七字末句","effect":"所要推进的体验"}]}，id依次a,b,c，恰好三种。不写赏析补叙。')
    store=RunStore(ROOT/'runs/night-song-endings-03',{'original_prompt':PROMPT,'fixed_first_three':FIRST,
        'sources':sources,'system':system,
        'origin':'Assistant fixed three already coauthored lines and supplied the user feedback; API proposes endings. Not an autonomous contest run.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=10,seconds=240,generation_tokens=6000)
    def validate(value):
        rows=value['endings']
        if len(rows)!=3 or [v['id'] for v in rows]!=['a','b','c']:raise ValueError('three ending ids required')
        for v in rows:
            if not re.fullmatch(r'[\u4e00-\u9fff]{7}',v['line']) or not v.get('effect'):raise ValueError('complete seven-character endings required')
        return rows
    endings=api.json('endings',system,{'original_prompt':PROMPT,'first_three':FIRST,'sources':sources},
        validate,thinking='enabled',reasoning_effort='low',max_tokens=6000)
    store.save('endings.json',endings);archive=[]
    for v in endings:
        poem={'title':'收摊后','lines':FIRST+[v['line']]};passages={f'p{i}':s for i,s in enumerate(poem['lines'],1)}
        report=api.json('technique-'+v['id'],TECHNIQUE,
            {'original_prompt':PROMPT,'passages':passages,'sources':sources,'allusion_required':True},
            lambda r:validate_technique(r,poem,sources,True),max_tokens=6000)
        diction=api.json('diction-'+v['id'],DICTION,{'title':poem['title'],'passages':passages},
            lambda r:validate_diction(r,passages),max_tokens=6000)
        archive.append({'id':v['id'],'poem':poem,'author_effect':v['effect'],'technique':report,
            'diction':diction,'checks':known_checks(poem,task)})
        store.save('archive.json',archive)
    store.save('result.json',{'archive':archive,'budget':api.summary(),'submission':None,
        'scope':'Independent readers receive full poem, original topic and sources, never the author effect or user verdict. Final contextual pronunciation still required.'})
    print('ending_study_complete',flush=True)
