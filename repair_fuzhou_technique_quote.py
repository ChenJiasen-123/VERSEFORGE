"""One source-quotation format repair on the unchanged assistant teaching poem."""
import json
from review_fuzhou_teaching import ROOT,OUT,POEM,PROMPT
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.technique_review import SYSTEM,validate_technique,source_passages
from experiments.classical_evolution.store import RunStore,RecordedClient

if __name__=='__main__':
    load_env(ROOT.parent/'poetry-agent/.env')
    binding=json.loads((OUT/'binding.json').read_text(encoding='utf-8'))
    original=json.loads((OUT/'api/calls/review-2.json').read_text(encoding='utf-8'))['response']['content']
    store=RunStore(OUT/'source-quote-repair',{'poem':POEM,'sources':binding['sources'],
        'invalid_report':original,'reason':'Noncontiguous ellipsis quote rejected; one format repair, not positive-verdict fishing'})
    api=RecordedClient(DeepSeekClient(),store,max_calls=1,seconds=90)
    raw=api.call('quote-format',SYSTEM+'\n上次报告引文带省略号，不能作为连续原文。只修复引证格式，使用给定source_evidence_id取回原文；不改诗，不为通过校验改判pass。实际未成立的手法应如实撤掉。只返回一个完整JSON对象。',
       {'original_prompt':PROMPT,'passages':{f'p{i}':s for i,s in enumerate(POEM['lines'],1)},
        'sources':binding['sources'],'source_passages':source_passages(binding['sources']),
        'allusion_required':False,'invalid_report':original},max_tokens=6000)
    result=validate_technique(json.loads(raw['content']),POEM,binding['sources'])
    store.save('result.json',result)
    print(json.dumps({'status':result['status'],'methods':result['methods'],'uses':len(result.get('allusion_uses',[]))},ensure_ascii=False),flush=True)
