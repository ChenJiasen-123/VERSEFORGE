"""Two independent context checks against archived publisher entry sections."""
import json


def choose_section(line,position,material,client,*,save_response=lambda _:None,repair_attempts=1,previous_rejection=None):
    if not 1<=position<=len(line) or line[position-1]!=material['character']:
        raise ValueError('source character and context disagree')
    sections=material.get('sections',[])
    payload={'line':line,'character':material['character'],'position':position,
             'entries':[{'index':i,**s} for i,s in enumerate(sections)]}
    if previous_rejection:payload['previous_rejection_for_reconsideration']=previous_rejection
    raw=client.complete('按当前词组、句义选择字书音义区段，不推测格律。返回JSON {"entry_index":0,"sense_quote":"所选区段内连续释义原文","basis":"本句含指定字的连续短语","reason":"语境依据"}。没有可靠义项则entry_index为null，解释原因。不得把同字存在某读音当成该句应取该读音。',json.dumps(payload,ensure_ascii=False),timeout=60,max_tokens=4096,thinking='disabled')
    save_response(raw);choice=json.loads(raw['content']);index=choice.get('entry_index')
    if index is None:return {'status':'unknown','choice':choice,'material_url':material['url']}
    if type(index) is not int or not 0<=index<len(sections):raise ValueError('unknown source section')
    section=sections[index];quote=choice.get('sense_quote');basis=choice.get('basis')
    if not isinstance(quote,str) or not quote or quote not in section['source_quote']:
        raise ValueError('sense quote absent from actual entry')
    if not isinstance(basis,str) or not basis or not any(line[s:s+len(basis)]==basis and s<=position-1<s+len(basis) for s in range(len(line))):
        raise ValueError('context quote does not cover character')
    verification=client.complete('独立检查给出的音义选择是否由本句与字书区段支持。不要默认前一个模型正确，不看格律。只返回JSON {"verdict":"supported|contradicted|uncertain","reason":"具体依据"}。区分词组、专名与一般义项；材料不够时弃权。',json.dumps({**payload,'proposed':choice},ensure_ascii=False),timeout=60,max_tokens=4096,thinking='disabled')
    save_response(verification);v=json.loads(verification['content'])
    if v.get('verdict') not in ('supported','contradicted','uncertain') or not v.get('reason'):
        raise ValueError('incomplete independent context check')
    if v['verdict']!='supported' and repair_attempts>0:
        repaired=choose_section(line,position,material,client,save_response=save_response,
            repair_attempts=repair_attempts-1,previous_rejection={'choice':choice,'review':v})
        repaired['previous_attempts']=[{'choice':choice,'verification':v}]+repaired.get('previous_attempts',[])
        return repaired
    return {'status':'context_supported' if v['verdict']=='supported' else 'unknown',
            'choice':choice,'verification':v,'section':section,'material_url':material['url'],
            'source_sha256':material['sha256'],'scope':'two model readings of actual source text; not final meter or literary approval'}
