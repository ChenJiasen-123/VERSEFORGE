"""Teacher feedback and original revision; no training is started here."""
import json
from .client import DeepSeekClient
from .core import Poem

SYSTEM = """你是诗歌教师。根据原题、教师独立作品和学生原稿，给学生具体反馈，并重新改定学生作品。
审美：现代、浪漫、自由、凝练、温暖、真实、新颖、深刻、生活化；古典温暖轻盈浪漫，也容纳深度张力，手法服务表达。
不机械禁止人称、像、直接表达或传统意象。不把拔高、堆叠比喻当作深刻。不得照抄名篇。
反馈引用学生具体字句，说明经验支撑、关系推进、语言及题目要求，不编造问题。不要求改写与教师独立作品相似。
返回JSON：{"strengths":["具体优点"],"issues":["具体问题及依据"],"revision_notes":["实际修改及目的"],"revised":{"title":"标题","lines":["一行正文"]}}。
只输出JSON；改定作品每个元素一行，空行用空字符串。"""

def teach(prompt, result, client=None):
    sides=result.get('sides', {})
    if not all(k in sides for k in ('original','qwen')):
        raise ValueError('需要教师与Qwen两首作品都生成成功后再指导。')
    client=client or DeepSeekClient()
    response=client.complete(SYSTEM,json.dumps({'prompt':prompt,'teacher':sides['original']['draft'],'student':sides['qwen']['draft']},ensure_ascii=False),max_tokens=5000,timeout=180)
    text=response['content'].strip()
    if text.startswith('```'):
        text='\n'.join(text.splitlines()[1:]).removesuffix('```').strip()
    obj=json.loads(text)
    for key in ('strengths','issues','revision_notes'):
        if not isinstance(obj.get(key),list) or not all(isinstance(x,str) for x in obj[key]):
            raise ValueError('教师反馈格式不完整，未作为训练候选。')
    poem=Poem.parse(json.dumps(obj['revised'],ensure_ascii=False),allow_stanza_breaks=True)
    obj['revised']={'title':poem.title,'lines':poem.lines}
    return {'status':'pending','feedback':obj,'model':client.model,'raw_response':response,'review_note':''}

def samples(prompt,result):
    t=result.get('teaching',{})
    if t.get('status')!='approved': return []
    p=t['feedback']['revised'];output=p['title']+'\n\n'+'\n'.join(p['lines'])
    original=result['sides']['qwen']['draft']
    return [{'instruction':prompt,'output':output,'meta':{'type':'creation','teacher_model':t['model'],'human_review':True}},
     {'instruction':prompt+'\n\n请按以下修改要求改定初稿：\n'+'\n'.join(t['feedback']['revision_notes'])+'\n\n初稿：\n'+original['title']+'\n'+'\n'.join(original['lines']),'output':output,'meta':{'type':'revision','teacher_model':t['model'],'human_review':True}}]
