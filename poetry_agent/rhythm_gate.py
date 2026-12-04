"""Mandatory, body-bound rhythm reports. Missing rules never count as pass."""
import re
from .context_review import body_hash

def audit(poem,task_data=None,request='',*,search_sources=False):
    data=task_data or {};genre=data.get('genre');title=poem.get('title','');query=request+' '+title
    raw=poem.get('lines',[]);lines=[''.join(re.findall(r'[\u4e00-\u9fff]',x)) for x in raw if x.strip()]
    report={'body_sha256':body_hash(raw),'genre':genre,'status':'pending','complete':False,
        'checked':['正文绑定','分行与字数统计'],'line_lengths':[len(x) for x in lines],
        'not_checked':[],'findings':[],'overall_meter_certified':False}
    if '天净沙' in query:
        report['genre']='qu';expected=[6,6,6,4,6]
        punctuated=[x for x in re.split(r'[，。！？；,;!?]', ''.join(raw)) if x.strip()]
        if len(punctuated)==5:
            counted=[''.join(re.findall(r'[\u4e00-\u9fff]',x)) for x in punctuated]
            report['line_lengths']=[len(x) for x in counted]
            report['checked'].append('按原文标点识别五个分句；未改动原文')

        report['checked'].append('天净沙常见五句形式，仅作结构识别')
        if report['line_lengths']!=expected:report['findings'].append('句数或字数与常见五句形式不同，须核对谱体及衬字。')
        report['not_checked']=['曲谱具体版本与变格','逐字曲韵平仄','中原音韵韵部与读音','衬字与韵位规则']
    elif genre=='modern' or ('现代诗' in query and not genre):
        report['genre']='modern'
        if any(x in re.sub(r'不(?:必|需|要求)?押韵|无需押韵','',query) for x in ['押韵','同韵','韵脚']):
            report['not_checked']=['现代诗指定押韵要求及读音，尚无对应自动核验器']
        else:
            report.update(status='not_applicable',complete=True)
            report['checked'].append('现代自由诗不套用古典平仄谱；仅完成分行统计')
            report['scope']='无固定格律要求；文学节奏不由程序认证'
    elif genre in ('wujue','qijue','wulv','qilv','ci'):
        try:
            from .core import Task
            from .studio import final_meter
            task=Task(**data);meter=final_meter(poem,task)
            if meter:
                report['meter']=meter;report['checked'].append('所选基本谱与现有韵表逐项程序检查')
                findings=meter['report'].get('findings',[])
                report['findings']=[x for x in findings if x.get('status') in ('unknown','failed')]
                if meter['report'].get('status')=='failed':report['status']='failed'
                if any(x.get('status')=='unknown' for x in findings):report['not_checked'].append('存在待定读音、字形或韵部')
                report['not_checked'].append('完整语境核音及基本谱以外的变格、拗救')
                if genre in ('wulv','qilv'):report['not_checked'].append('律诗中二联逐项对仗复核')
            else:report['not_checked'].append('该词牌对应的可靠具体谱体')
        except (ValueError,TypeError,KeyError) as exc:
            report['not_checked'].append('体裁或基本谱资料缺失：'+str(exc))
    else:
        report['not_checked']=['尚未确定可执行的体裁、谱体和韵书规则，不能凭字数猜定合律']
    if search_sources and not report['complete'] and (report.get('genre') in ('ci','qu') or not report.get('meter')):
        from .meter_sources import discover
        report['source_search']=discover(poem,task_data,request)
        if report['source_search'].get('sources'):
            report['checked'].append('已主动查找并保存实际谱源原文；找到资料不等于核验通过')
        elif report['source_search'].get('status')=='lookup_failed':
            report['checked'].append('已尝试联网查谱，但资料站访问未成功，保留错误记录')
    from .rhyme_teaching import pointer
    report['teaching_reference']=pointer()
    report['summary']=('现代自由诗无固定格律要求，分行统计已完成。' if report['complete'] else
        '韵律核验发现冲突，保留待修改稿。' if report['status']=='failed' else '韵律核验未完成，保留待核稿，不作为已合律成稿。')
    return report
