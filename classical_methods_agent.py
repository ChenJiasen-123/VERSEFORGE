"""Concept evolution with an independent expressive-method selection gate."""
from classical_concept_agent import ConceptEvolution, PLANS, OFFSPRING
from classical_agent import IndividualEvolution
from experiments.classical_evolution.store import digest
from experiments.classical_evolution.engine import gates
from poetry_agent.technique_review import SYSTEM,validate_technique
from poetry_agent.concept_methods import SYSTEM as CONCEPT_METHODS, validate_method_plans
from poetry_agent.classical_creation import SYSTEM as CREATION_SYSTEM
from poetry_agent.expressive_routes import ROUTES
from experiments.classical_evolution.protocol import validate_plan


class MethodsEvolution(ConceptEvolution):
    concept_system = PLANS + ROUTES
    concept_offspring_system = OFFSPRING + ROUTES
    writer_system = CREATION_SYSTEM
    dedicated_creation_prompt = True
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
            allusion=review.get('allusion') or {}
            brief={'experience':review.get('experience'),
                'relation':(review.get('central_relation') or {}).get('reading'),
                'source_id':allusion.get('source_id'),'source_relation':allusion.get('relation'),
                'compression':allusion.get('compression')}
            def validate_replan(value):
                updated=validate_plan(value['plan'],self.sources)
                if updated['source_id']!=allusion.get('source_id'):
                    raise ValueError('recomposition must retain the supported source relation')
                return updated
            plan=self.client.json('recompose-plan-'+ident,
                '把已成立的表达关系重构为可重新写作的构思。保留原题与典源关系，'
                '放开旧稿的句序、场景细节与韵脚，重新比较表达路径。'
                'experience说明体验；movement说明关系如何展开，不规定第几句；'
                'perspective说明感知位置；present_detail提出可替换的当下切口，不把它当题定事实；'
                'allusion_load说明原典承载什么、本诗续写什么；omit说明省去什么；risk说明风险。'
                '不写诗句，不按旧稿的镜头顺序复述。只返回JSON {"plan":{"experience":"",'
                '"movement":"","perspective":"","source_id":null,"allusion_load":"",'
                '"omit":"","present_detail":"","risk":""}}。source_id须保持给定已成立典源。',
                {'original_prompt':self.topic['prompt'],'supported_relation':brief,
                 'sources':{allusion['source_id']:self.sources[allusion['source_id']]}},
                validate_replan,max_tokens=4000)
            forwarded={**kwargs,'parents':(),
                'problem':'旧稿多句声律结构与给定基本谱冲突。保留下面已经读到的体验和典源关系，重新组织整首。'
                '不继承旧句顺序、韵脚、典语的位置或现成句法。按给定各句P/Z重新选择自然的表达；'
                '典故可改用另一种锚点，但须保住它承担的关系。不要为修谱删去表达或改成景物清单。'
                '未知读音仍须后续核实，不选音凑谱。以重新探索的构思为起点，不照搬旧读解的景物。'}
            child=super()._write(ident,generation,plan,**forwarded)
            child['parent_ids']=[p['id'] for p in parents]
            child['rebuild_policy']='preserve_experience_and_source_relation_recompose_without_parent_verse'
            return child
        if parents and kwargs.get('operator') in ('allusion_rebuild','expression_rebuild'):
            # Keep provenance, but remove the full old verse from the generation
            # request so a requested rebuild does not fossilize into synonym edits.
            forwarded={**kwargs,'parents':(),
                'problem':'这是整篇重建，不继承旧稿句序、景物清单或典语位置。保留原题，重新确定发话位置、典故承担的背景和当下新增关系。'+kwargs.get('problem','')}
            child=super()._write(ident,generation,plan,**forwarded)
            child['parent_ids']=[p['id'] for p in parents]
            child['rebuild_policy']='concept_and_feedback_only_no_parent_verse'
            return child
        return super()._write(ident,generation,plan,**kwargs)

    def _read(self,action,pool):
        # A generated concept contract is a planning aid, not a second version
        # of the user's requirements. The source-aware whole-poem reader already
        # checks the actual prompt, central relation and allusion. Do not run the
        # source-free FIT reader, whose invented contrasts can force literalism.
        result=IndividualEvolution._read(self,action,pool)
        for poem in result:
            key=digest({'poem':poem['poem'],'prompt':self.topic['prompt'],'sources':self.sources,'system':SYSTEM,
                        'allusion_required':self.topic.get('allusion_required',False)})
            report=poem.get('technique_review')
            if poem.get('technique_context_sha256')!=key or action=='read-final-archive':
                payload={'original_prompt':self.topic['prompt'],
                    'passages':{f'p{i}':line for i,line in enumerate(poem['poem']['lines'],1)},
                    'sources':self.sources,'allusion_required':self.topic.get('allusion_required',False)}
                try:
                    report=self.client.json('technique-'+action+'-'+poem['id'],SYSTEM,payload,
                        lambda v:validate_technique(v,poem['poem'],self.sources,payload['allusion_required']),max_tokens=6000)
                except (ValueError,KeyError,TypeError,RuntimeError):report=None
            poem['technique_review']=report;poem['technique_context_sha256']=key
            if report is None or report['status']!='pass':
                review=poem.get('review')
                if review:
                    review['scores']['expression']=min(review['scores']['expression'],1)
                    review['scores']['diction']=min(review['scores']['diction'],1)
                    review['decision']='revise'
                    review['problem']='表现方式复核未通过：'+(report['problem'] if report else '审读未完成')+'；'+review['problem']
        self.store.save('technique-selection-'+action+'.json',[
            {'id':p['id'],'poem':p['poem'],'review':p.get('technique_review')} for p in result])
        return result

    def _operator(self,parent,generation):
        report=parent.get('technique_review')
        if report is None or report['status']!='pass':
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
