"""Known-body automatic finalizer validation, not new creative generalization."""
import argparse,json
import hashlib
from dataclasses import asdict
from pathlib import Path
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task
from poetry_agent.qijue_policy import unrestricted_regular_policy
from classical_submission import finalize_classical

ROOT=Path(__file__).resolve().parent

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='runs/fuzhou-known-body-automatic-finalizer-01')
    parser.add_argument('--reuse-text-reviews-from');args=parser.parse_args()
    load_env(ROOT.parent/'poetry-agent/.env')
    teaching=json.loads((ROOT/'research/fuzhou-qilv-teaching-01/binding.json').read_text(encoding='utf-8'))
    task=Task(teaching['prompt'],genre='qilv',lushi_pattern='ping_rhyme',forbidden_words=['福州','台湾'])
    topic={'prompt':teaching['prompt'],'task':asdict(task),'requirements':[
        '七律一首，八句，每句七字','福州送友人远赴台湾留学','正文不得出现福州、台湾两个词语'],
        'allusion_required':False,'meter_policy':unrestricted_regular_policy(teaching['prompt'],'qilv')}
    cards=json.loads((ROOT/'poetry_agent/data/reviewed-reading-cards.json').read_text(encoding='utf-8'))['cards']
    if args.reuse_text_reviews_from:
        from poetry_agent.reading_sources import select_registered_readings
        from poetry_agent.qijue_forms import review_forms
        from poetry_agent.context_review import body_hash
        from poetry_agent.classical_delivery import submission_gate
        from poetry_agent.parallelism_review import validate_parallelism
        from experiments.classical_evolution.store import RunStore,RecordedClient
        previous_path=ROOT/args.reuse_text_reviews_from/'result.json'
        previous_raw=previous_path.read_bytes();previous=json.loads(previous_raw)
        old=previous['history'][-1]['gate']['review_feedback'];poem=teaching['poem'];sha=body_hash(poem['lines'])
        assert previous['history'][-1]['poem']==poem
        for name in ('content_review','technique_review'):
            assert old[name]['body_sha256']==sha and old[name]['status']=='pass'
        store=RunStore(ROOT/args.output,{'mode':'known-body reading protocol validation with unchanged text',
            'poem':poem,'topic':topic,'previous_result_sha256':hashlib.sha256(previous_raw).hexdigest(),
            'registry_sha256':hashlib.sha256((ROOT/'poetry_agent/data/reviewed-reading-cards.json').read_bytes()).hexdigest(),
            'reading_code_sha256':hashlib.sha256((ROOT/'poetry_agent/reading_sources.py').read_bytes()).hexdigest(),
            'scope':'Fresh linguistic choices after review-scope and evidence fixes; reuse valid same-body text reports, not a new creative success'})
        api=RecordedClient(DeepSeekClient(),store,max_calls=3,seconds=120)
        class Adapter:
            counter=0
            def complete(self,system,user,**kw):
                self.counter+=1
                return api.call(f'reading-{self.counter}',system,json.loads(user),thinking='disabled',max_tokens=8192)
        reading=select_registered_readings(poem,cards,Adapter(),verify_context=True)
        reading.update(genre='qilv',reviewer_kind='assistant',review_origin='Automatic API source choice and independent context check, no assistant re-selection')
        meter=review_forms(poem,reading,genre='qilv',allowed_profiles=topic['meter_policy']['allowed_profiles'])
        parallelism=validate_parallelism(old['meter_review']['parallelism_review'],poem)
        meter.update(parallelism_review=parallelism,parallelism_status=parallelism['status'])
        if parallelism['status']!='pass':meter['status']='failed'
        gate=submission_gate(poem,content_review=old['content_review'],technique_review=old['technique_review'],reading_review=reading,meter_review=meter)
        result={'status':gate['status'],'poem':gate['poem'],'reading_review':reading,'meter_review':meter,
                'reused_text_reviews':{'source':args.reuse_text_reviews_from,'body_sha256':sha},
                'gate':gate,'budget':api.summary(),'history':[],'scope':'Known assistant-authored body only; no new creative generalization claim'}
        store.save('result.json',result)
        print(json.dumps({'status':gate['status'],'positions':len(reading['decisions']),'issues':gate['issues'],'budget':result['budget']},ensure_ascii=False),flush=True)
        raise SystemExit(0)
    result=finalize_classical(topic,teaching['poem'],teaching['sources'],cards,DeepSeekClient(),ROOT/args.output,max_rounds=1,seconds=180)
    print(json.dumps({'status':result['status'],'rounds':len(result['history']),'budget':result['budget'],
        'issues':[r['gate']['issues'] for r in result['history']]},ensure_ascii=False),flush=True)
