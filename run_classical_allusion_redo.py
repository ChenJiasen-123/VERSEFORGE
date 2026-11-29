"""Bounded allusion-focused classical experiment using existing candidate evolution."""
import concurrent.futures,json,sys,time
from dataclasses import replace
from pathlib import Path
from datetime import datetime
from poetry_agent.client import DeepSeekClient,load_env
from poetry_agent.core import Task,Poem,check,_metrical_target_and_report
from poetry_agent.candidates import compose_candidates
from poetry_agent.recording_client import RecordingClient
from poetry_agent.runtime_budget import BudgetedClient
from poetry_agent.allusion_policy import WRITER,READER
from poetry_agent.requirement_checks import safe_review

class ClassicalClient(DeepSeekClient):
 def complete(self,system,user,**kwargs):
  kwargs['max_tokens']=min(kwargs.get('max_tokens',8192),8192) if kwargs.get('thinking')!='enabled' else 8192
  kwargs['timeout']=min(kwargs.get('timeout',75),90)
  return super().complete(system,user,**kwargs)

ROOT=Path(__file__).resolve().parent
SOURCES={
 'zhaohun':{'title':'《楚辞·招魂》','url':'https://zh.wikisource.org/wiki/楚辭/招䰟','text':'魂兮归来，反故居些！','scope':'召魂归故居的呼唤；不把原作解释为某位战死丈夫的史实。'},
 'longxi':{'title':'陈陶《陇西行》','url':'https://zh.wikisource.org/wiki/隴西行_(陳陶)','text':'可怜无定河边骨，犹是深闺梦里人。','scope':'沙场死亡与闺中梦见生者并置；不得改几个字套用原作。'},
 'stone':{'title':'王建《望夫石》','url':'https://zh.wikisource.org/wiki/望夫石_(王建)','text':'望夫处，江悠悠。化为石，不回头。山头日日风复雨，行人归来石应语。','scope':'等待凝固为石与有朝一日重新开口的关系；原作没有明示丈夫战死，不能冒充典源已交代死亡。'},
 'chibi':{'title':'杜牧《赤壁》','url':'https://zh.wikisource.org/zh-hant/赤壁','text':'折戟沉沙铁未销，自将磨洗认前朝。','scope':'残存金属与磨洗辨认承载逝去时代；不可把钥匙写成戟，也不可仅有铁锈便声称用典。'},
 'lanke':{'title':'刘禹锡《酬乐天扬州初逢席上见赠》','url':'https://zh.wikisource.org/zh-hant/酬樂天揚州初逢席上見贈','text':'怀旧空吟闻笛赋，到乡翻似烂柯人。','scope':'归乡时的物是人非；只借诗中明确关系，不自行编造故事，不把钥匙当作斧柄。'},
}

def ask(client,system,payload):
 return json.loads(client.complete(system,json.dumps(payload,ensure_ascii=False),timeout=75,max_tokens=8192,thinking='disabled')['content'])

def run_one(kind,folder):
 out=folder/kind;out.mkdir(parents=True)
 client=BudgetedClient(RecordingClient(ClassicalClient(model='deepseek-reasoner'),out/'responses.json'),600,45)
 if kind=='key':
  prompt='为一把已经打不开旧居的旧钥匙题七绝一首。诗题须标注钥匙；正文不得出现该器物的名称，只能写其形、声、用、痕。'
  task=Task(prompt,'qijue',4,[],['钥','匙'],qijue_pattern='ping_no_rhyme')
  sources={k:SOURCES[k] for k in ('chibi','lanke')}
  extra='三方向均尝试借典压缩背景。题目限制优先，不写人物身世、不转写另一个器物。若典故确实与限制不相容，说明不用的原因，不能贴典；不要把磨洗、风雨等普通字眼冒充确证。'
 else:
  prompt='写七绝一首：远在战场之外的妻子，思念已经战死沙场的丈夫。'
  task=Task(prompt,'qijue',4,qijue_pattern='ze_no_rhyme')
  sources={k:SOURCES[k] for k in ('zhaohun','longxi','stone')}
  extra='三个方向分别探索招魂的呼唤、梦与战地的反照、等待凝为石的关系。是否知死自行选择但自洽；不要都写缝衣落泪。至少有可辨的典源联系，不能仅写梦就说用了陈陶；不抄原诗结尾。'
 def save(name,data):(out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 print(kind,'planning',flush=True)
 plans=ask(client,WRITER+'''先做三个不同的古诗表达构思，不写诗。每个找到具体体验再择典。只返回JSON：{"plans":[{"experience":"具体体验，不用主题标签充数","movement":"全篇推进","source_id":"给定材料id或none","allusion_load":"典故承担的背景与人物关系","omit":"因此省掉的冗余说明","present_detail":"典故不能代替的眼前内容","risk":"生硬或复述典源的风险"}]}。''',{'prompt':prompt,'sources':sources,'practice':extra})
 if not isinstance(plans.get('plans'),list) or len(plans['plans'])!=3:raise ValueError('three plans required')
 save('initial-plans.json',plans)
 print(kind,'reviewing-expression-plans',flush=True)
 plans=ask(client,WRITER+READER+'''审查并重构这三个构思，只返回修订后的同结构plans数组，恰好三个。重点排除：movement逐句复述原典；先用典又重新铺陈同一背景；典源未交代丈夫战死而构思假称已交代；只有更换物象没有不同体验。保留成立方向，重构不成立者。体验可以温柔、矛盾、愤怒或迟疑，不强制反转和尖锐。题画器物只写形声用痕，不能另加人物故事或景物来偷换限制。不要为用典编造出处。''',{'prompt':prompt,'sources':sources,'plans':plans['plans']})
 if not isinstance(plans.get('plans'),list) or len(plans['plans'])!=3:raise ValueError('three reviewed plans required')
 save('plans.json',plans)
 tasks=[]
 for plan in plans['plans']:
  if plan.get('source_id') not in {*sources,'none'}:raise ValueError('unknown allusion source')
  instructions=WRITER+'\n'+extra+'\n用典可以言典或事典，须有实际语意联系。少用抽象的空形、残关等拼合词；不强制金句、反转、冷峻。\n仄起不等于押仄韵；本次所选基本谱押平声韵，韵脚不要用寄、泪、寐等仄声字。\n以下构思不是新增题目硬要求：'+json.dumps(plan,ensure_ascii=False)+'\n可核对的典源材料：'+json.dumps(sources,ensure_ascii=False)
  tasks.append(replace(task,extra_requirements=instructions))
 def evaluate(poem):return safe_review(prompt,poem,(['四句，每句七字','诗题须标注钥匙','正文不得出现器物名称','正文只能写该器物自身的形、声、用、痕'] if kind=='key' else ['七绝一首','人物为远在战场之外的妻子','丈夫已经战死，正文的死别关系须成立']),client)
 print(kind,'evolving-3-directions',flush=True)
 result=compose_candidates(tasks[0],client,count=3,candidate_tasks=tasks,max_revisions=2,budget=480,aesthetic=True,revision_scope='rewrite',generation_thinking='enabled',comparison_task={'topic':prompt,'genre':'qijue'},candidate_evaluator=evaluate)
 save('evolution.json',result)
 candidates=[]
 # Audit every selected branch against source text, without showing author intentions.
 runs=result.get('candidate_runs') or [result]
 for i,r in enumerate(runs):
  if r.get('poem'):candidates.append({'index':i,'poem':r['poem'],'hard_issues':check(Poem(**r['poem']),task)})
 print(kind,'independent-allusion-audit',flush=True)
 audit=ask(client,READER+'''独立读诗，不替作者补充背景。核对用典与表达，并选优。只返回JSON：{"selected_index":0,"reviews":[{"index":0,"source_id":"给定id或none","anchor":"正文中连续的原文引文，没有则空","allusion_supported":true,"compression":"该引文实际省掉了什么背景，是否重复讲解","expression":"从正文能感到的体验","problem":"最关键问题或无","decision":"keep或revise"}],"reason":"选择理由"}。必须逐首审读，不能选择有明确硬错误的候选为合格稿；全部不合格时仍可选最值得继续改的一首，但说明未完成。主题类似不等于用典成立。''',{'prompt':prompt,'sources':sources,'candidates':candidates})
 save('allusion-audit.json',audit)
 eligible=[c for c in candidates if not c['hard_issues']]
 proposed=next((c for c in candidates if c['index']==audit.get('selected_index')),None)
 chosen=proposed if proposed in eligible else next((c for c in eligible if c['poem']==result['poem']),None) or (eligible[0] if eligible else None)
 if chosen is None:
  final={'status':'failed_constraints','poem':None,'audit':audit,'budget':client.summary()}
 else:
  poem=chosen['poem'];meter=_metrical_target_and_report(poem,task)[1]
  note=next((r for r in audit.get('reviews',[]) if r.get('index')==chosen['index']),{})
  anchor=note.get('anchor','');supported=note.get('allusion_supported') is True and note.get('source_id') in sources and bool(anchor) and any(anchor in line for line in poem['lines'])
  final={'status':'candidate_with_unresolved_readings' if meter['status']=='unknown' else 'candidate_passed_basic_checks','poem':poem,'selected_branch':chosen['index'],'meter':meter,'allusion':note,'allusion_anchor_validated':supported,'allusion_source':sources.get(note.get('source_id')),'literary_quality_verified':False,'budget':client.summary()}
 save('final.json',final);print(kind,'FINISHED',json.dumps({k:v for k,v in final.items() if k not in ('meter','audit')},ensure_ascii=False),flush=True)
 return final

def main():
 sys.stdout.reconfigure(encoding='utf-8');load_env(ROOT.parent/'poetry-agent'/'.env')
 folder=ROOT/'runs'/('classical-allusion-redo-'+datetime.now().strftime('%Y%m%d-%H%M%S'));folder.mkdir(parents=True)
 print('OUTPUT',folder,flush=True)
 def safe(kind):
  try:return run_one(kind,folder)
  except Exception as e:
   (folder/(kind+'-failure.json')).write_text(json.dumps({'error_type':type(e).__name__,'message':str(e) if isinstance(e,(ValueError,RuntimeError)) else 'run failed'},ensure_ascii=False),encoding='utf-8');print(kind,'FAILED',type(e).__name__,flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(safe,['key','widow']))
if __name__=='__main__':main()
