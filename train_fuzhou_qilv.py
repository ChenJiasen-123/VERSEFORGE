"""Bounded seven-character regulated-verse study; not a submission certificate."""
import json
from pathlib import Path
from poetry_agent.client import DeepSeekClient, load_env
from poetry_agent.classical_creation import SYSTEM
from poetry_agent.method_layout import GUIDE
from poetry_agent.lushi import specification, evidence
from experiments.classical_evolution.store import RunStore, RecordedClient

ROOT=Path(__file__).resolve().parent
PROMPT='七律训练：福州送友人远赴台湾留学。正文不得出现福州、台湾两个词语。'
FACTS=[
 {'fact':'福州简称榕，闽江穿城；可用榕、闽江等形成出发地联系。', 'source':'https://www.fuzhou.gov.cn/zwgk/gzdt/rcyw/202610/t20261005_5378380.htm'},
 {'fact':'鲲岛是台湾文学别称，可考虑采用；并非指定必须用的词。', 'source':'https://m.thepaper.cn/newsDetail_forward_27589029'},
 {'fact':'未指定目的学校、城市、季节、乘船或乘机；不得把虚构学校、季节或交通当成题目事实。创作可以选择虚构情境，但不改变人物任务。', 'source':'original_prompt'},
]
REVIEW='''你是独立古诗审读者。只据原题、正文和给定源文，不看写前计划。明确读出全篇要表达的体验及其推进，检查出发地、目的地、求学、送友关系是否落在正文；别称是地理指称，不自动等于用典。逐联检查词义句法、典故原关系与实际增量、颔颈联对仗。不要用作者说明替晦涩语句补故事，也不要因为日常、喜悦或直抒就扣分。指出必须处理与可选提升，提供准确引句。声律仅列疑点，不凭普通话声调认证。只返回JSON：{"experience":"","task_alignment":[],"couplets":[],"allusions":[],"diction_issues":[],"must_fix":[],"optional":[],"preferred_id":"候选比较时填id，单首时null","reason":""}。'''

def run():
    load_env(ROOT.parent/'poetry-agent/.env')
    library=json.loads((ROOT/'experiments/classical_evolution/sources.json').read_text(encoding='utf-8'))
    sources={k:library[k] for k in ('taoli','fengyu','zhouji','fangdai','lanke')}
    store=RunStore(ROOT/'runs/fuzhou-taiwan-qilv-01',{'prompt':PROMPT,'facts':FACTS,'sources':sources,
        'scope':'Three prewriting paths; two verse candidates; two revisions of selected parent. Not a full GA. Final pronunciation/source audit separate.'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=9,seconds=330,generation_tokens=6500,
                       progress=lambda a:print(a,flush=True))
    def ask(action,system,payload,cap=6500):
        response=api.call(action,system,payload,thinking='disabled',max_tokens=cap)
        value=json.loads(response['content']);store.save(action+'-parsed.json',value);return value
    plans=ask('prewriting',GUIDE+'\n只返回JSON，含plans数组，恰三条不同表达路径，每条含id、method_layout、source_ids、risk。只规划，不写诗句。',
        {'original_prompt':PROMPT,'facts':FACTS,'sources':sources,
         'priority':'表达中心第一；优先布局进阶手法，特别考虑典故压缩。多典可用，但不要为计数堆砌。别预设必须哀伤。'})['plans']
    from poetry_agent.method_layout import validate_layout
    for p in plans:validate_layout(p['method_layout'],sources)
    store.save('prewriting-fixed-before-verse.json',plans)
    # Preserve independent candidate paths, not blind mutations of one poem.
    poems=[]
    for p in plans[:2]:
        v=ask('draft-'+p['id'],SYSTEM+'\n本次只返回JSON {"title":"","lines":[八句正文]}，不返回plan/change。七律中两联安排自然对仗。',
          {'original_prompt':PROMPT,'facts':FACTS,'reference_sources':sources,'prewriting_plan':p,
           'metrical_reference':specification('qilv','ping_rhyme'),
           'note':'基本谱是训练参考，原题未固定起式。不得为凑谱选错读音。诗以典雅凝练为取向，不改写名篇整联。'})
        poems.append({'id':p['id'],'poem':v})
    report=ask('blind-comparison',REVIEW,{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'candidates':poems})
    parent=next((p for p in poems if p['id']==report.get('preferred_id')),poems[0])
    history=[]
    for n in range(1,3):
        poem=ask(f'revision-{n}',SYSTEM+'\n只返回JSON {"title":"","lines":[八句正文]}，不要解释。',
          {'original_prompt':PROMPT,'facts':FACTS,'reference_sources':sources,'parent':parent['poem'],
           'review':report,'direction':'保留表达推动力，修正真实问题；可增加、撤换手法。不以堆典、艰涩、说教换取典雅。中两联自然对仗。'})
        poem=poem.get('poem',poem)
        parent={'id':f'revision-{n}','poem':poem}
        report=ask(f'blind-review-{n}',REVIEW,{'original_prompt':PROMPT,'facts':FACTS,'sources':sources,'poem':poem})
        history.append({'candidate':parent,'review':report})
        store.save('history.json',history)
    poem=parent['poem'];body=''.join(poem['lines'])
    checks={'eight_lines':len(poem['lines'])==8,'seven_characters_each':all(len(x)==7 for x in poem['lines']),
            'forbidden_absent':not any(x in body for x in ('福州','台湾','臺灣')),
            'meter_diagnostics':{p:evidence(poem['lines'],'qilv',p) for p in ('ping_rhyme','ping_no_rhyme','ze_rhyme','ze_no_rhyme')}}
    store.save('result.json',{'candidate':parent,'review':report,'checks':checks,'budget':api.summary(),
                            'delivery':'training_candidate_not_source_audited'})
    print(json.dumps({'poem':poem,'checks':{k:v for k,v in checks.items() if k!='meter_diagnostics'},'budget':api.summary()},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
