"""Experimental concept-population evolution, followed by existing whole-poem evolution.

Adapts expansion_ga's concept-first, feedback/mutation/crossover/(mu+lambda)
workflow. Reuses its shared selectors, not its poet-specific prompts or scores.
Frozen 0.9 run artifacts and default entry behavior are not rewritten.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

from classical_agent import IndividualEvolution, ROOT, run_raw
from experiments.classical_evolution.protocol import PLANNER, PLAN_FIELDS, validate_plan
from experiments.classical_evolution.store import digest
from experiments.evolution.selection import crossover_pairs, select_survivors
from experiments.reverse_prompt_engineering.metrics import prompt_similarity
from poetry_agent.client import DeepSeekClient, load_env

POLICY = 'classical-concepts-0.3'
CONFIG = {'max_calls':72, 'seconds':1200}
CONCEPT_ROUNDS = 2

CONTRACT = '''只返回合法JSON对象。从原题提取1—4个最不能被通用场景替代的人物、处境或内容关系。
只提内容事实和关系，不提体裁、字数、押韵、是否用典、不得复述故事等写作手段要求；后者由其他审查负责。
role不得预先替作者决定表达路径。题目给了经历与对象，不等于要求在正文逐项复述经历、并列大小或做明确对照。
人物关系、感知位置或情绪的细微变化都可承载处境；不能把其中一种实现方式升级为所有构思必须遵循的硬条件。
区分“题中出现了这个词”和“这个处境参与了表达”。不要额外创造必写地名、象征、剧情或主题。
replacement_applicable仅在替换人物关系、处境或地点会损失原题关键内容时为true；不是每题都要地方独占，不做百科猜城市。
quote必须是原题连续原文。返回 {"dimensions":[{"id":"d1","quote":"原文","role":"此项在表达中应起何作用而非规定表达答案","replacement_applicable":true}]}。'''
PLANS = PLANNER + '''
另有关键内容关系dimensions可供核对。先选发话位置、具身切口、尺度、关系推进和省略，再决定怎么写。
不套用某位现代诗人的神话尺度或大词，不强制转折、故事、尖锐主题、逐项点名或结尾讲道理。
只提交构思，不写诗。候选id及parents由程序确定，原题与已核资料优先。
'''
PLAN_CRITIC = '''只返回合法JSON对象。独立评阅给定构思，不写诗，不修改作者方案。不因措辞漂亮给高分。
核对original_prompt和dimensions：具体体验是否可写，关键内容是否推动关系而非背景标签。
替换检查是质疑泛化的工具，不要求地方特征全国唯一，也不因用典或有冲突自动优秀。
status: supported/partial/absent/uncertain；score为0—4整数，2是值得试写，1需重构。
返回 {"reviews":[{"id":"给定id","score":2,"checks":[{"dimension_id":"d1","status":"supported","reason":"依据方案实际内容"}],"problem":"主要缺口或无","suggestion":"下一代应质疑的路径或保留理由"}]}。
必须覆盖所有候选和所有dimension，不能补造方案中没有的关系。'''
OFFSPRING = PLANS + '''
根据operations逐项生成，返回 {"children":[{"id":"给定id","plan":{完整八字段构思}}]}。
rebuild允许放弃整个路径，不能只换词；crossover重组两条构思的关系和切口，不拼贴意象清单。
根据父代实际问题变化；保留有效内容，也允许不再使用原典。不得改变原题。
'''
FIT = '''只返回合法JSON对象。只读原题、关键内容dimensions及匿名诗正文，不看标题、作者计划、分数、谱体检查或代数。
每项判断诗中是否实际呈现关键处境，以及它如何参与全篇体验。只出现地名或相关名词不等于成立。
不要要求题目中人物身份都再明说，题目可提供身份；正文仍须有与该处境相容的实际关系。
题面已给的人物身份、既有关系和履历可直接作为正文相关人物的背景，不用正文再次证明。不要因为“未明说身份”“只是暗示多年经验”就降为partial。
这不等于用题目替正文补写新事件：正文若另写不相干事件、与题定身份矛盾或未发生题目要求呈现的关键事件，仍须指出具体缺口。切题不要求把事件开端、交接和结果全写一遍。
dimensions中的role只是待检验的解释，不能凌驾原题。若role擅自要求并列对照或指定叙事步骤，按原题核对，不因诗选择另一种相容实现而判缺失。
不要把“可否更有力”混同“未呈现题目处境”：平淡但确实切题可判supported，艺术上的平淡交给独立文学评阅。
本审查未收到典源，不负责认定有无用典；不得在problem里凭未提供的资料宣告典故不成立，更不能把此判断塞进人物内容维度。
允许留白、直抒、欢乐、移情和非线性；不要规定每句有动作、结尾总结或所有信息逐字出现。
替换检查不可用成地理唯一性比赛。若关系仍通用而关键内容缺席，判partial/absent；不可靠脑补救诗。
返回 {"reviews":[{"id":"给定id","checks":[{"dimension_id":"d1","status":"supported|partial|absent|uncertain","evidence_ids":["p1"],"reason":"实际依据及替换后损失或无"}],"experience":"实际读到的体验","problem":"主要缺口或无"}]}。
evidence_ids只能是本首正文编号；absent可以空，其余须有证据。每首、每项各一次。'''


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('missing explanatory text')
    return value


def validate_contract(value, prompt):
    rows = value.get('dimensions') if isinstance(value, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4:
        raise ValueError('expected1..4 content dimensions')
    for i, row in enumerate(rows, 1):
        if row.get('id') != f'd{i}' or text(row.get('quote')) not in prompt:
            raise ValueError('dimension must quote original prompt')
        text(row.get('role'))
        if type(row.get('replacement_applicable')) is not bool:
            raise ValueError('replacement applicability must be explicit')
    return rows


def validate_judgments(value, candidates, dimensions, *, bodies=None):
    rows = value.get('reviews') if isinstance(value, dict) else None
    expected = {c['id'] for c in candidates}; dims = {d['id'] for d in dimensions}
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('missing judgments')
    result = {}
    for row in rows:
        ident = row.get('id')
        if ident not in expected or ident in result:
            raise ValueError('duplicate or unknown candidate')
        checks = row.get('checks')
        if not isinstance(checks, list) or len(checks) != len(dims):
            raise ValueError('incomplete content checks')
        seen = set()
        for c in checks:
            did = c.get('dimension_id')
            if did not in dims or did in seen or c.get('status') not in ('supported','partial','absent','uncertain'):
                raise ValueError('invalid content check')
            seen.add(did); text(c.get('reason'))
            if bodies is not None:
                ids = c.get('evidence_ids')
                if not isinstance(ids, list) or any(k not in bodies[ident] for k in ids):
                    raise ValueError('body evidence required')
                if c['status'] != 'absent' and not ids:
                    raise ValueError('non-absent claim needs body evidence')
                c['evidence'] = [bodies[ident][k] for k in ids]
        # An explicit empty problem is a valid "none" only when every checked
        # relation is supported. Missing fields or unresolved findings still fail.
        if not (row.get('problem') == '' and all(c['status']=='supported' for c in checks)):
            text(row.get('problem'))
        if bodies is None:
            if type(row.get('score')) is not int or not 0 <= row['score'] <= 4:
                raise ValueError('invalid concept score')
            text(row.get('suggestion'))
        else:
            text(row.get('experience'))
        result[ident] = row
    return result


def concept_rank(candidate):
    r = candidate.get('review') or {}
    supported = bool(r) and all(c['status']=='supported' for c in r['checks'])
    return supported, r.get('score', -1), candidate['id']


def concept_genome(candidate):
    return json.dumps(candidate['plan'], ensure_ascii=False, sort_keys=True)


def restrict_fit(candidate, fit):
    candidate['content_fit'] = fit
    candidate['content_fit_poem_sha256'] = digest(candidate['poem'])
    if fit is None or any(c['status'] != 'supported' for c in fit['checks']):
        review = candidate.get('review')
        if review:
            review['scores']['expression'] = min(review['scores']['expression'], 1)
            review['decision'] = 'revise'
            review['problem'] = '关键处境未获正文支持：'+(fit['problem'] if fit else '内容复核未完成')+'；'+review['problem']
    return candidate


class ConceptEvolution(IndividualEvolution):
    concept_system = PLANS
    concept_offspring_system = OFFSPRING
    def _validate_concept_plan(self,value):
        return validate_plan(value,self.sources)
    def _contract(self):
        saved = self.store.load('content-contract.json')
        if saved is None:
            saved = self.client.json('concept-contract', CONTRACT, {'original_prompt':self.topic['prompt']},
                                     lambda v:validate_contract(v,self.topic['prompt']))
            self.store.save('content-contract.json', saved)
        return saved

    def _concept_read(self, action, population, dimensions):
        aliases = {p['id']:'a'+digest([action,p['id']])[:12] for p in population}
        anonymous = [{'id':aliases[p['id']],'plan':p['plan']} for p in population]
        reviews = self.client.json(action, PLAN_CRITIC,
            {'original_prompt':self.topic['prompt'],'dimensions':dimensions,'candidates':anonymous},
            lambda v:validate_judgments(v,anonymous,dimensions), max_tokens=10000)
        return [{**p,'review':reviews[aliases[p['id']]]} for p in population]

    def _plans(self):
        cached = self.store.load('concept-result.json')
        if cached:
            return cached['plans']
        dimensions = self._contract()
        payload = {'original_prompt':self.topic['prompt'],'requirements':self.topic['requirements'],
                   'sources':self.sources,'dimensions':dimensions,'allusion_required':self.topic.get('allusion_required',False)}
        def parse_initial(v):
            rows=v.get('plans')
            if not isinstance(rows,list) or len(rows)!=3:raise ValueError('three initial concepts required')
            return [self._validate_concept_plan(p) for p in rows]
        plans = self.client.json('concept-seeds', self.concept_system, payload, parse_initial)
        population = [{'id':f'cg00-i{i}','generation':0,'parents':[],'operator':'initial','plan':p} for i,p in enumerate(plans)]
        population = self._concept_read('concept-read-00',population,dimensions)
        archive = copy.deepcopy(population); history=[]
        for generation in range(1,CONCEPT_ROUNDS+1):
            ranked=sorted(population,key=concept_rank,reverse=True)
            pairs=crossover_pairs(population,count=1,rank_key=concept_rank,genome=concept_genome,similarity=prompt_similarity)
            operations=[{'id':f'cg{generation:02d}-m{i}','operator':'rebuild','parents':[p['id']]} for i,p in enumerate(ranked[:2])]
            operations += [{'id':f'cg{generation:02d}-x0','operator':'crossover','parents':[p['id'] for p in pairs[0]]}] if pairs else []
            def parse_children(v):
                rows=v.get('children'); expected={o['id'] for o in operations}
                if not isinstance(rows,list) or len(rows)!=len(expected) or {r.get('id') for r in rows}!=expected:
                    raise ValueError('offspring must match operations')
                return {r['id']:self._validate_concept_plan(r['plan']) for r in rows}
            children=self.client.json(f'concept-offspring-{generation:02d}',self.concept_offspring_system,
                {**payload,'parents':population,'operations':operations},parse_children,max_tokens=10000)
            children=[{**o,'generation':generation,'plan':children[o['id']]} for o in operations]
            children=self._concept_read(f'concept-read-{generation:02d}',children,dimensions)
            pool=population+children
            population=select_survivors(pool,size=3,rank_key=concept_rank,genome=concept_genome,
                                        similarity=prompt_similarity,max_similarity=.88)
            archive.extend(copy.deepcopy(children))
            history.append({'generation':generation,'operations':operations,'survivors':[p['id'] for p in population]})
            self.store.save('concept-state.json',{'generation':generation,'archive':archive,'population':population,'history':history})
        usable=[p for p in population if concept_rank(p)[0] and p['review']['score']>=2]
        if not usable:raise ValueError('no sufficiently supported concept to write')
        # Fewer than three usable paths means fewer paths are honestly usable;
        # do not promote rejected concepts merely to fill the writing population.
        plans=[p['plan'] for p in usable]
        self.store.save('concept-result.json',{'policy':POLICY,'plans':plans,'selected_ids':[p['id'] for p in usable],
                                               'completed_generations':CONCEPT_ROUNDS})
        return plans

    def _read(self, action, pool):
        result=super()._read(action,pool)
        dimensions=self._contract(); pending=[]
        for p in result:
            if action!='read-final-archive' and p.get('content_fit') and p.get('content_fit_poem_sha256')==digest(p['poem']):
                restrict_fit(p,p['content_fit'])
            else:pending.append(p)
        if pending:
            aliases={p['id']:'b'+digest([action,p['id']])[:12] for p in pending}
            bodies={aliases[p['id']]:{f'p{i}':line for i,line in enumerate(p['poem']['lines'],1)} for p in pending}
            candidates=[{'id':aliases[p['id']],'passages':bodies[aliases[p['id']]]} for p in pending]
            try:
                reviews=self.client.json('content-fit-'+action,FIT,
                    {'original_prompt':self.topic['prompt'],'dimensions':dimensions,'poems':candidates},
                    lambda v:validate_judgments(v,candidates,dimensions,bodies=bodies),max_tokens=14000)
            except (ValueError,KeyError,TypeError,RuntimeError):
                reviews={}
            for p in pending:restrict_fit(p,reviews.get(aliases[p['id']]))
        self.store.save('content-fit-'+action+'.json',[
            {'id':p['id'],'poem':p['poem'],'fit':p.get('content_fit'),'poem_sha256':digest(p['poem'])} for p in result])
        return result

    def _operator(self,parent,generation):
        fit=parent.get('content_fit')
        if fit is None or any(c['status']!='supported' for c in fit['checks']):
            return 'expression_rebuild'
        return super()._operator(parent,generation)

    def _write(self,ident,generation,plan,**kwargs):
        if kwargs.get('operator')=='expression_rebuild':
            kwargs['problem']='允许抛弃整个旧表达路径；重新选择体验与切口，不能只修词。'+kwargs.get('problem','')
        return super()._write(ident,generation,plan,**kwargs)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description='古诗构思两代演化＋诗稿两代打磨（实验入口）')
    p.add_argument('--prompt',required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--env-file',type=Path,default=ROOT.parent/'poetry-agent/.env')
    a=p.parse_args();load_env(a.env_file)
    r=run_raw(a.prompt,a.out,DeepSeekClient(model='deepseek-reasoner'),config=CONFIG,
              evolution_class=ConceptEvolution,progress=lambda s:print(s,flush=True))
    if r.get('poem'):print(r['poem']['title']+'\n'+'\n'.join(r['poem']['lines']))
    print('状态：'+r['status'])


if __name__=='__main__':main()
