"""Concept evolution with an independent expressive-method selection gate."""
from classical_concept_agent import ConceptEvolution, PLANS, OFFSPRING
from classical_agent import IndividualEvolution
from experiments.classical_evolution.store import digest
from experiments.classical_evolution.engine import gates
from poetry_agent.technique_review import SYSTEM,validate_technique,source_passages
from poetry_agent.concept_methods import SYSTEM as CONCEPT_METHODS, validate_method_plans
from poetry_agent.classical_creation import poem_system
from poetry_agent.expressive_routes import ROUTES
from experiments.classical_evolution.protocol import validate_plan
from poetry_agent.method_layout import GUIDE as LAYOUT_GUIDE,validate_layout
from poetry_agent.expression_methods import CLASSICAL_WRITER as PLANNING_POETICS
import json

METHOD_PLAN_SHAPE=json.dumps({
    'method_layout':{'expression_center':'全篇体验','opportunities':[{'method':'考虑的手法','fit':'适用关系','gain':'表达收益'}],
        'selected':[{'method':'选中方式','role':'承载什么','organization':'怎样组织全篇','source_ids':[]}],
        'choice_reason':'取舍依据'},
    'experience':'具体体验','movement':'关系推进','perspective':'感知位置','source_id':None,'source_ids':[],
    'allusion_load':'实际典源关系和本诗新增，或不用的理由','omit':'省去什么','present_detail':'当前处境的切口','risk':'主要风险'},ensure_ascii=False)
METHOD_PLANNING=PLANNING_POETICS+'''\n只作写前构思，不写诗句。先比较可用表达路径，优先考察贴合的进阶手法，选定后组织关系。
三个方向须在体验或关系上有区别；不同机位、典名不自动算不同路径。dimensions是原题关系的核对辅助，不额外规定答案。
每条先填method_layout，再填其余字段，简短即可；不要另写一大段八字段说明后漏掉写前手法取舍。source_id只能选给定id或null。
'''


class MethodsEvolution(ConceptEvolution):
    covered_regular_forms=True
    multiple_source_planning = '\n一首可以并用多个典故；比较各典如何分担处境、关系与表达推进，以省去平直交代。可让多个典相映或相接，不预设一首一典，也不规定每首固定数量。方案另填source_ids数组列所选全部典源，source_id保留主典且居首；allusion_load逐一说明作用及它们的联系。未用典时数组为空。'
    concept_system = METHOD_PLANNING + ROUTES + multiple_source_planning + LAYOUT_GUIDE + '\n唯一输出协议：返回JSON {"plans":['+METHOD_PLAN_SHAPE+']}。plans实际须有恰好三条不同构思，示例只展示一条的字段。每字段一短句，整体精简；selected可以为空，但须说明取舍。'
    concept_offspring_system = METHOD_PLANNING + ROUTES + multiple_source_planning + LAYOUT_GUIDE + '\n根据operations逐项rebuild或crossover，保留有效关系并处理实际问题，不改题。唯一输出协议：JSON {"children":[{"id":"给定操作id","plan":'+METHOD_PLAN_SHAPE+'}]}。每个操作恰好一条，plan字段完整；selected可以为空但须说明。'
    writer_system = poem_system()
    # The bounded production writer must return a full poem inside its cap.
    # Enabled/low exhausted 6000 tokens on the first new-topic trial.
    writer_call_settings = {'thinking':'disabled'}
    dedicated_creation_prompt = True

    def _writer_prompt(self):
        return poem_system(genre=self.task.genre)

    def _parse_written_response(self,value,plan):
        import copy,json
        from dataclasses import asdict
        from poetry_agent.core import Poem
        # The plan remains the separately recorded hypothesis. Do not fabricate
        # a postwriting intention or mutation rationale from an absent report.
        poem=asdict(Poem.parse(json.dumps(value.get('poem',value),ensure_ascii=False)))
        return {'poem':poem,'plan':copy.deepcopy(plan),'writer_plan_reported':False,
            'plan_origin':'inherited prewriting proposal, not final author explanation',
            'change':{'status':'not_requested','scope':'Actual changes determined by body comparison; meaning judged by blind readers'}}
    def _validate_concept_plan(self,value):
        plan=super()._validate_concept_plan(value)
        plan['method_layout']=validate_layout(plan.get('method_layout'),self.sources)
        return plan

    def _validate_written_plan(self,value):
        # The prewriting layout is mandatory before the call. A writer's
        # retrospective report must not become an invented submission hurdle.
        if not isinstance(value,dict):raise ValueError('written plan must be an object')
        raw=value.get('method_layout')
        plan=super()._validate_written_plan({k:v for k,v in value.items() if k!='method_layout'})
        if raw is not None:
            try:plan['method_layout']=validate_layout(raw,self.sources)
            except (ValueError,KeyError,TypeError):
                plan['layout_adjustment_report']={'status':'unstructured','raw':raw,
                    'scope':'Author report only; not evidence of actual technique success'}
        return plan

    def _write_with_layout(self,ident,generation,plan,**kwargs):
        import copy
        layout=validate_layout(plan.get('method_layout'),self.sources)
        plan={**plan,'method_layout':layout}
        self.store.save('prewriting-'+ident+'.json',{'stage':'before_verse_call',
            'original_prompt':self.topic['prompt'],'plan':plan,'layout_sha256':digest(layout),
            'policy':'Expression first; later method changes allowed; blind body review sees no layout'})
        child=super()._write(ident,generation,plan,**kwargs)
        child['prewriting_layout_sha256']=digest(layout)
        returned=(child.get('plan') or {}).get('method_layout')
        reported=child.get('writer_plan_reported',True)
        child['layout_adjustment_reported']=None if returned is None or not reported else digest(returned)!=digest(layout)
        if (returned is None or not reported) and 'plan' in child:
            child['plan']['method_layout']=layout
            child['layout_inheritance']='Prior prewriting layout retained as next-draft starting point; no claim the finished poem kept its methods unchanged'
        child['body_changed_from_parents']={p['id']:p['poem']['lines']!=child['poem']['lines'] for p in kwargs.get('parents',())}
        equal=next((p for p in kwargs.get('parents',()) if p['poem']==child['poem']),None)
        attempts=self.store.load('variation-attempts.json') or []
        attempts.append({'child_id':ident,'parent_ids':[p['id'] for p in kwargs.get('parents',())],
            'operator':kwargs.get('operator','initial'),'exact_parent_duplicate':equal['id'] if equal else None})
        self.store.save('variation-attempts.json',attempts)
        if equal is not None:
            child['variation_status']='unchanged_full_poem'
            child['unchanged_parent_id']=equal['id']
            for key in ('review','review_body_sha256','review_context_sha256','technique_review','technique_context_sha256'):
                if key in equal:child[key]=copy.deepcopy(equal[key])
            if child.get('review'):child['review']['id']=ident
        return child
    def _rank_key(self,candidate):
        base=super()._rank_key(candidate)
        g=gates(candidate,self.topic)
        report=candidate.get('technique_review') or {}
        relation=(candidate.get('review') or {}).get('central_relation') or {}
        expressive_parent=(report.get('status')=='pass' and relation.get('status')=='clear'
            and all(g[k] for k in ('requirements_confirmed','allusion_goal_met',
                                  'readability_floor_met','reader_complete','parallelism_confirmed')))
        # Qualification remains first. Among unfinished drafts, give an intact
        # expressive relation a repair opportunity before a formally tidy draft
        # whose expression/allusion failed. Final eligibility is unchanged.
        return (base[0],expressive_parent,*base[1:])
    def _concept_read(self, action, population, dimensions):
        population = super()._concept_read(action, population, dimensions)
        aliases = {p['id']: 'm'+digest([action,p['id']])[:12] for p in population}
        candidates = [{'id': aliases[p['id']], 'plan': p['plan']} for p in population]
        required = self.topic.get('allusion_required', False)
        try:
            reports = self.client.json('methods-'+action, CONCEPT_METHODS,
                {'original_prompt':self.topic['prompt'], 'sources':self.sources,
                 'source_passages':source_passages(self.sources),
                 'allusion_required':required, 'candidates':candidates},
                lambda v:validate_method_plans(v,candidates,self.sources,required),max_tokens=10000)
        except (ValueError,KeyError,TypeError,RuntimeError):
            reports = {}
        for candidate in population:
            report = reports.get(aliases[candidate['id']])
            candidate['method_plan_review'] = report
            supported = report is not None and report['status'] == 'supported'
            # Shared selection already rejects a concept with unsupported checks.
            # Keep the original content judgments; add this independent axis.
            review = candidate['review']
            review['checks'].append({'dimension_id':'expressive_method',
                'status':'supported' if supported else 'uncertain' if report is None else 'partial',
                'reason':report['mechanism'] if report else '表现方式审查未完成'})
            if not supported:
                review['score'] = min(review['score'],1)
                review['problem'] += '；表现方式：'+(report['problem'] if report else '未完成')
                review['suggestion'] += '；'+(report['next_move'] if report else '重新核对表达机制')
        self.store.save('method-plans-'+action+'.json',population)
        return population

    def _write(self,ident,generation,plan,**kwargs):
        parents=kwargs.get('parents',())
        if parents and kwargs.get('operator')=='conservative_revision':
            kwargs={**kwargs,'problem':'独立整诗与手法审读均认为当前表达成立。保留愿望、体验、典源关系及有效句子，'
                '只处理确有依据的局部问题；无实际收益可以保持原文。平静、熟悉意象或未得最高分不是整篇重建理由。'
                '任何改动仍须重新审查，未知读音不按错字替换。'+kwargs.get('problem','')}
        if parents and kwargs.get('operator')=='prosodic_recompose':
            parent=parents[0];review=parent.get('review') or {}
            review_questions=kwargs.get('problem','')
            for old_line in parent['poem']['lines']:
                if old_line.strip():review_questions=review_questions.replace(old_line,'[原句不带入，处理所述关系问题]')
            allusion=review.get('allusion') or {}
            uses=(parent.get('technique_review') or {}).get('allusion_uses') or []
            source_ids=[u['source_id'] for u in uses if u.get('source_id') in self.sources]
            if not source_ids and allusion.get('source_id') in self.sources:
                source_ids=[allusion['source_id']]
            brief={'experience':review.get('experience'),
                'relation':(review.get('central_relation') or {}).get('reading'),
                'source_id':allusion.get('source_id'),'source_relation':allusion.get('relation'),
                'compression':allusion.get('compression'),'source_relations':uses,
                'source_ids':source_ids}
            def validate_replan(value):
                updated=self._validate_concept_plan(value['plan'])
                updated_ids=updated.get('source_ids',([updated['source_id']] if updated['source_id'] else []))
                if not set(source_ids).issubset(updated_ids):
                    raise ValueError('recomposition must retain all supported source relations')
                return updated
            plan=self.client.json('recompose-plan-'+ident,
                LAYOUT_GUIDE+'把已成立的表达关系重构为可重新写作的构思。保留原题与典源关系，'
                '放开旧稿的句序、场景细节与韵脚，重新比较表达路径。'
                'experience说明体验；movement说明关系如何展开，不规定第几句；'
                'perspective说明感知位置；present_detail提出可替换的当下切口，不把它当题定事实；'
                'allusion_load说明原典承载什么、本诗续写什么；omit说明省去什么；risk说明风险。'
                '不写诗句，不按旧稿的镜头顺序复述。唯一输出JSON {"plan":'+METHOD_PLAN_SHAPE+'}。'
                '先填method_layout。保留已有依据的典源关系，可重组分工并增加库内其他典或手法；原稿未用典时可以继续不用或新采用。',
                {'original_prompt':self.topic['prompt'],'supported_relation':brief,
                 'sources':self.sources,'review_questions':review_questions},
                validate_replan,max_tokens=4000)
            forwarded={**kwargs,'parents':(),
                'problem':'旧稿多句声律结构与给定基本谱冲突。保留下面已经读到的体验和典源关系，重新组织整首。'
                '不继承旧句顺序、韵脚、典语的位置或现成句法。'
                +('原题未限起式时，可择已覆盖的允许常规格式之一；' if self.topic.get('meter_policy') else '按给定各句P/Z重新选择自然的表达；')+
                '典故可改用另一种锚点，但须保住它承担的关系。不要为修谱删去表达或改成景物清单。'
                '未知读音仍须后续核实，不选音凑谱。以重新探索的构思为起点，不照搬旧读解的景物。'
                '另处理这些文学复核问题：'+review_questions}
            child=self._write_with_layout(ident,generation,plan,**forwarded)
            child['parent_ids']=[p['id'] for p in parents]
            child['rebuild_policy']='preserve_experience_and_source_relation_recompose_without_parent_verse'
            return child
        if parents and kwargs.get('operator') in ('allusion_rebuild','expression_rebuild'):
            # Keep provenance, but remove the full old verse from the generation
            # request so a requested rebuild does not fossilize into synonym edits.
            forwarded={**kwargs,'parents':(),
                'problem':'这是整篇重建，不继承旧稿句序、景物清单或典语位置。保留原题，重新确定发话位置、典故承担的背景和当下新增关系。'+kwargs.get('problem','')}
            child=self._write_with_layout(ident,generation,plan,**forwarded)
            child['parent_ids']=[p['id'] for p in parents]
            child['rebuild_policy']='concept_and_feedback_only_no_parent_verse'
            return child
        return self._write_with_layout(ident,generation,plan,**kwargs)

    def _read(self,action,pool):
        import copy
        # A generated concept contract is a planning aid, not a second version
        # of the user's requirements. The source-aware whole-poem reader already
        # checks the actual prompt, central relation and allusion. Do not run the
        # source-free FIT reader, whose invented contrasts can force literalism.
        unique={}
        for candidate in pool:
            key=digest(candidate['poem'])
            unique.setdefault(key,candidate)
        result=IndividualEvolution._read(self,action,list(unique.values()))
        for poem in result:
            key=digest({'poem':poem['poem'],'prompt':self.topic['prompt'],'sources':self.sources,'system':SYSTEM,
                        'allusion_required':self.topic.get('allusion_required',False)})
            report=poem.get('technique_review')
            if poem.get('technique_context_sha256')!=key or action=='read-final-archive':
                payload={'original_prompt':self.topic['prompt'],
                    'passages':{f'p{i}':line for i,line in enumerate(poem['poem']['lines'],1)},
                    'sources':self.sources,'source_passages':source_passages(self.sources),
                    'allusion_required':self.topic.get('allusion_required',False)}
                try:
                    report=self.client.json('technique-'+action+'-'+poem['id'],SYSTEM,payload,
                        lambda v:validate_technique(v,poem['poem'],self.sources,payload['allusion_required']),max_tokens=6000)
                except (ValueError,KeyError,TypeError,RuntimeError):report=None
            poem['technique_review']=report;poem['technique_context_sha256']=key
            # A separate eligibility gate records this verdict. Do not rewrite
            # the whole-poem reader's artistic scores for a failed API schema
            # or a disagreement from another reader.
        evaluated={digest(p['poem']):p for p in result};expanded=[]
        for original in pool:
            reviewed=evaluated[digest(original['poem'])]
            item=copy.deepcopy(original)
            for key in ('review','review_body_sha256','review_context_sha256','technique_review','technique_context_sha256'):
                if key in reviewed:item[key]=copy.deepcopy(reviewed[key])
            if item.get('review'):item['review']['id']=item['id']
            if reviewed['id']!=item['id']:item['exact_text_review_shared_from']=reviewed['id']
            expanded.append(item)
        result=expanded
        self.store.save('technique-selection-'+action+'.json',[
            {'id':p['id'],'poem':p['poem'],'review':p.get('technique_review')} for p in result])
        return result

    def _select(self,pool):
        unique={}
        for candidate in pool:unique.setdefault(digest(candidate['poem']),candidate)
        return super()._select(list(unique.values()))

    def _operator(self,parent,generation):
        operator=self._proposed_operator(parent,generation)
        attempts=self.store.load('variation-attempts.json') or []
        if operator=='meter_repair' and any(a.get('operator')=='meter_repair' and
                a.get('exact_parent_duplicate')==parent['id'] for a in attempts):
            return 'prosodic_recompose'
        return operator

    def _proposed_operator(self,parent,generation):
        report=parent.get('technique_review')
        if report is None or report['status']!='pass':
            if report and report.get('revision_target')=='syntax':
                return 'diction_revision'
            if report and report.get('revision_target')=='allusion':
                return 'allusion_rebuild'
            return 'allusion_rebuild' if self.topic.get('allusion_required') else 'expression_rebuild'
        review=parent.get('review') or {}
        scores=review.get('scores') or {}
        checked=gates(parent,self.topic)
        failed=[f for f in (parent.get('checks',{}).get('meter') or {}).get('findings',[])
                if f.get('kind')=='tone' and f.get('status')=='failed']
        if (not checked['known_hard_clear'] and len(failed)>=4 and
                len({f.get('line') for f in failed})>=2 and scores.get('diction',0)>=2 and
                (review.get('central_relation') or {}).get('status')=='clear' and
                checked['requirements_confirmed'] and checked['allusion_goal_met']):
            return 'prosodic_recompose'
        constraints_clear=all(checked[k] for k in ('known_hard_clear','requirements_confirmed',
            'allusion_goal_met','parallelism_confirmed'))
        # A reader's positive verdict is meaningful even below its maximum score.
        # Do not erase a coherent poem to chase novelty or a perfect score.
        if (constraints_clear and all(scores.get(k,0)>=2 for k in ('expression','progression','diction')) and
                (review.get('central_relation') or {}).get('status')=='clear' and
                review.get('decision')=='keep'):
            return 'conservative_revision'
        # Match the review path above: no absent advisory content_fit should
        # force every otherwise valid parent into a whole-expression rebuild.
        return IndividualEvolution._operator(self,parent,generation)
