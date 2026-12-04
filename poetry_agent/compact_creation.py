"""Experimental short writer context; retain prewriting relations and sources."""
from .method_layout import validate_layout
from .qijue_forms import writing_target

SYSTEM='''创作一首可独立阅读的古典诗词。原题优先，给定构思只是起点。
先把表达中心落实为全篇的人物、感知或思考关系，再让描写与手法参与推进。优先考察已有构思中的用典等进阶方式；典故省去背景，把篇幅留给此刻新增的关系。不复述原故事，不以典名数量充数。
语句须凝练典雅而自然，不把大白话硬删成七字，也不为凑韵拼接词语。先确认全篇采用的格式，局部修辞与对仗服务表意。普通话声调不等于历史平仄；按词义读字，不选音凑谱。
不照抄教学作品，不输出构思、赏析或审查结论。只返回JSON {"title":"诗题","lines":["逐句正文"]}。'''


def writer_input(topic,plan,sources,target):
    layout=validate_layout(plan['method_layout'],sources)
    policy=topic.get('meter_policy') or {}
    form=writing_target(target,genre=topic['task']['genre'],allowed_profiles=policy['allowed_profiles']) if policy else target
    return {'original_prompt':topic['prompt'],'requirements':topic['requirements'],
        'prewriting':{'expression_center':layout['expression_center'],
            'selected':layout['selected'],'choice_reason':layout['choice_reason'],
            'allusion_load':plan['allusion_load']},
        'sources':sources,'metrical_target':form,
        'scope':'Experimental compact projection of model-authored prewriting; omitted outline is not a verse-by-verse contract'}
