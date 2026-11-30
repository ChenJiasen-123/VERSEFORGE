"""Creation-specific brief; detailed rejection policies belong to readers."""
from .method_examples import instruction

BRIEF = '''
写一首能独立阅读的古典诗词。原题规定任务边界，表达由你决定。
从构思中选出真正想让读者经历的一种处境、情绪或思考，让各句共同推动它。朴素喜悦、犹疑、牵挂与复杂心情都值得写。
原题不预定悲喜，是把选择留给创作，并非要求写成不悲不喜。开放处由你选定有分量的态度、愿望或感受，让表现方式承载它。
人物说了什么、希望怎样与实际怎样反应，可以相互印证，也可以留下距离；选择态度不等于宣布他已想通，诗不必总在末尾获得安顿。
让叙述位置、时间、动作、感知或判断之间发生关系；景物与细节承担这层关系。语言以凝练、自然、准确和声情为重。
结尾可以揭示新内容，使前文经验获得新义；让这次揭示有内在承接，不为增加层次而另起一段无根据的情事。
对仗可使两句相互映照、加强节奏和表意，是可选的审美增益。表达已成立时保留自然句法与情感推进，不为凑对仗削足适履；题目另有明确硬要求时按原题处理。
用典时认清源文的人物关系，取其中能省去背景的一层，把篇幅留给当前处境的新内容。顺承、换位或反用都可；原典事实与本诗的新选择分别交代。
一首可并用多个典故，让它们分别承担人物处境、情感关系、时间或观看方式，并在同一表达中相接。
比较单典与多典的组织收益；多典可以相互映照、递进或合在一句，不预设一首一典，也不为计数堆人名。典故已交代的内容留在典里，让句子直接发生眼前之事。
语言追求简净典雅：用有承载力的称谓、动词与句法省去平直说明，字义搭配自然；直接抒情、判断也可以凝练有力，不把生僻或艰涩当典雅。
落笔前先从源文选择一个可辨的短语、称谓或独特关系，试它在当前发话者口中怎样成为一句自然的话。
再让当下的一次行动、感知或判断接住它：典故交代已知背景，诗句继续发生眼前之事。典语可以融在叙述、问话、判断里，不必另设一句介绍古人。
同一典的几个近义锚点不必逐个搬入：如嘤鸣已使求友关系可辨，再完整铺陈出谷、迁乔、求友可能占去本诗的新内容。是否保留由实际表意与声情决定，不机械删去必要的复沓。
例如“到乡翻似烂柯人”的落点是此刻归来者的隔世感，后文还能写眼前世界与友人的回应；这不同于停下来讲王质观棋的故事。迁移这层组织方法，自选锚点与句法。
给定构思是起点；若语言中发现更适合的表达，可以重组整篇。局部修订保留有效关系，整篇重建重新安排表现方式。
输入的method_layout是写前取舍，不是固定句格。写作、改稿可增加、替换或撤掉手法，仍服务表达中心。写前原记录独立保留，不能把事后说明冒称写前已定。
遵守原题的体裁、字数、必用和禁用要求，以及给定基本谱。P为平、Z为仄；读音按句义，不自行选音凑谱。unknown留给后续核音。
'''

PLAN_PROTOCOL = '''
返回与成诗一致的最终构思。可在最终plan.method_layout报告更新后的同结构布局，也可只在change说明实际调整；省略时系统将旧布局保留为下一稿的起点，不宣称成诗手法未变。
先呈现正文，再精简说明最终构思与改动。只返回JSON：
{"poem":{"title":"","lines":["逐句正文"]},
"plan":{"experience":"体验","movement":"推进","perspective":"发话位置",
"source_id":null,"source_ids":[],"method_layout":{"expression_center":"表达中心","opportunities":[{"method":"考虑的手法","fit":"适用处","gain":"表达收益"}],"selected":[],"choice_reason":"取舍理由"},"allusion_load":"各典分别承担什么、怎样共同推进","omit":"省去什么",
"present_detail":"当下内容","risk":"待核处"},
"change":{"problem_addressed":"本次处理的问题或初稿","preserved":"保留什么",
"changed":"如何改变或初始写法","tradeoff":"代价或待核项"}}。
source_id为主典，source_ids列实际采用的全部典源id且主典居首，未用典时为null与空数组。原题要求用典时须实际落实。
'''

EXAMPLES = instruction('writer',compact=True)
SYSTEM = BRIEF + PLAN_PROTOCOL + EXAMPLES


def poem_system(*, genre=None):
    """Same creative materials, one output contract, no retrospective plan gate.

    A prewriting caller retains its layout separately. This mode does not infer
    that the finished poem realized every proposed technique.
    """
    form = ('\n本次体裁是七律：八句、每句七字。按律诗体例经营颔联与颈联的自然对仗；'
            '通用审美校准不将题定七律改成古风。对仗须参与表意，不为求工生造搭配。'
            if genre == 'qilv' else '')
    return BRIEF + EXAMPLES + form + '''
若metrical_target.scope标为internal_reference_hint，它是内部写作参考，不能把它改写为原题硬要求；可在allowed_profiles中选另一常规格式。原题明示的起式、韵部和具体谱式仍须遵守。
本次只交正文，唯一输出协议：返回JSON {"title":"诗题","lines":["逐句正文"]}。
不返回plan、change、赏析或审查结论；写前布局由调用方独立保留，正文另由独立审读者复核。
'''
