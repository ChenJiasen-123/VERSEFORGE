"""Frozen before scoring. Severity reflects editorial fatal flaws, not authorship."""
import math
WEIGHTS = dict(metaphor_precision_wonder=.25,dual_tension_progression=.22,sensory_visceral_space=.18,human_stake_vitality=.15,cadence_diction=.12,anti_template_originality=.08)
DESCRIPTIONS = {
 'metaphor_precision_wonder':'隐喻远取近合，物理或情感关系不可替代；诗性惊奇不等于职场段子或广告抖机灵。',
 'dual_tension_progression':'抽象命题落地微物，或以微物撬动大命题；后句让前句不可逆变化，不能仅扩大形容词。',
 'sensory_visceral_space':'视觉、触觉、痛觉、通感可被身体经验检验；末尾留出克制余震，不能解释替代感受。',
 'human_stake_vitality':'真人主体的损益、关系、生命重量可以间接在场；不要求第一人称，但不以可爱拟人充当处境。',
 'cadence_diction':'无韵汉语气口、断行、逗号呼吸有必要性；清澈口语不是平庸顺口，警惕预制文艺腔。',
 'anti_template_originality':'构思与措辞有辨识度，反转非套用公式；不因生僻词或随机跨域自动加分。',
}
ANCHORS = {0:'完全缺席或破坏诗作',1:'只有姿态，缺乏可指认支点',2:'局部成立，主要依赖套路',3:'扎实成立，仍有明显可替代部分',4:'高度精准，少量阻力或冗余',5:'罕见且不可替代，重读仍有新压力'}
# Quarter points interpolate adjacent anchors, not measurement precision claims.
VETO = {'gag_or_copywriting_tone':(.78,69),'arbitrary_metaphor':(.88,74),'over_explained_ending':(.84,72),'zero_human_stake':(.85,72),'ai_literary_cliche':(.78,69),'static_description':(.90,74)}
def score_v7_from_dimensions(dimensions, taste_veto_flags=()):
    if set(dimensions)!=set(WEIGHTS): raise ValueError('Exactly six dimensions required')
    for v in dimensions.values():
        if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or not 0<=v<=5 or v*4!=round(v*4): raise ValueError('Expected 0..5 at quarter steps')
    if len(set(taste_veto_flags))!=len(taste_veto_flags) or any(f not in VETO for f in taste_veto_flags): raise ValueError('Unknown or duplicate flag')
    raw=20*sum(dimensions[k]*w for k,w in WEIGHTS.items()); factor=1.; cap=100
    for flag in taste_veto_flags:
        f,c=VETO[flag]; factor*=f; cap=min(cap,c)
    return {'raw_100':round(raw,4),'multiplier':round(factor,6),'cap':cap,'score_100':round(min(raw*factor,cap),2)}
