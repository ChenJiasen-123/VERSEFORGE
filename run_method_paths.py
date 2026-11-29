"""Write actual poems from the three new source/method plans; internal study."""
import concurrent.futures,json
from pathlib import Path
from dataclasses import asdict
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Poem
from poetry_agent.expression_methods import WRITER
from poetry_agent.technique_review import SYSTEM,validate_technique
from experiments.classical_evolution.engine import make_task,task_target,known_checks
from experiments.classical_evolution.store import RunStore,RecordedClient,digest

ROOT=Path(__file__).resolve().parent


def main():
    load_env(ROOT.parent/'poetry-agent/.env')
    plans=json.loads(json.loads((ROOT/'research/expression-source-paths-02.json').read_text(encoding='utf-8'))['content'])['plans']
    topic=json.loads((ROOT/'runs/expression-method-trial-01/effective-topic.json').read_text(encoding='utf-8'))
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('sijiu','juexian')};task=make_task(topic)
    def work(pair):
        i,plan=pair;store=RunStore(ROOT/f'runs/expression-paths-02/path-{i}',
            {'topic':topic,'plan':plan,'sources':sources,'source_hash':digest(Path(__file__).read_text(encoding='utf-8'))})
        api=RecordedClient(DeepSeekClient(model='deepseek-reasoner'),store,max_calls=6,seconds=240)
        poem=api.json('write',WRITER+'只返回JSON {"poem":{"title":"","lines":["逐句正文"]}}。构思可调整，不能用说明救诗；不复述典源，不复制前作成句。',
            {'original_prompt':topic['prompt'],'plan':plan,'sources':sources,'metrical_target':task_target(task)},
            lambda v:asdict(Poem.parse(json.dumps(v['poem'],ensure_ascii=False))),thinking='enabled',max_tokens=12000)
        review=api.json('method-review',SYSTEM,
            {'original_prompt':topic['prompt'],'passages':{f'p{j}':s for j,s in enumerate(poem['lines'],1)},'sources':sources,'allusion_required':True},
            lambda v:validate_technique(v,poem,sources,True),max_tokens=6000)
        store.save('result.json',{'poem':poem,'technique_review':review,'checks':known_checks(poem,task),
            'budget':api.summary(),'submission':None,'scope':'internal method comparison; no final pronunciation clearance'})
        print('path',i,'method',review['status'],flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(work,enumerate(plans)))


if __name__=='__main__':main()
