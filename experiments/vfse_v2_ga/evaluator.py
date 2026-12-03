"""Phase 3: deterministic metrics + anonymous LLM-judge evaluation for VFSE-V2."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import statistics

from experiments.reverse_prompt_engineering.llm import (
    BudgetExhausted, LLMOutputError, is_output_truncation_error,
)
from . import metrics
from .corpus import anonymous_references
from .generator import generate_poem
from .validation import (
    JUDGE_DIMENSIONS,
    PANEL_V2_CRAFT_DIMS,
    PANEL_V2_JUDGE_DIMENSIONS,
    PANEL_V2_STYLE_DIMENSIONS,
    PANEL_V2_SUBSTANCE_DIMS,
    STYLE_DIMENSIONS,
    style_dimensions_for_config,
    validate_judge,
    validate_pairwise_judge,
    validate_panel_v2_craft,
    validate_panel_v2_substance,
)


UNCERTAINTY_WEIGHT_FACTORS = {
    "low": 1.00,
    "medium": 0.95,
    "high": 0.80,
}

JUDGE_SYSTEM = """你是匿名现代诗比较诗学评审。你会看到：
1. 一组匿名参考诗（来自同一诗人语料）；
2. 一首在全新题目下独立生成的匿名诗；
3. 生成这首诗的题目、体裁与格式要求。

你不知道、也不应猜测生成提示词、候选编号、实验分组、作者身份或生成策略；不要评论这些内容。
你的任务是严格评估“生成诗在趣味奇想、极简警句诗核、大胆日常变形、清澈口语与呼吸断行上与参考诗的接近程度”，同时识破机械按规则拼装、温吞文艺腔抒情小作文、散文切分、凑尾韵打油诗或鸡汤套路。

评分维度（每项 0—5 分，支持 0.25 细粒度分档，如 2.5、2.75、3.0、3.25、3.5、3.75、4.0、4.25、4.5）：
- whimsical_twist：趣味奇想、轻灵寓言与会心一击的灵气（核心维度）。既包含大胆荒诞的反常识脑洞，也包含温柔明朗的微寓言巧思，读完让人嘴角上扬或眼前一亮。如果全诗只是安全、工整、温吞的“文艺青年日常抒情描写”（如堆砌余温/练习平衡/未说完的话等平庸意象），或仅用“像……”做常规明喻，一律不超过 2.50！
- epigrammatic_core：极简警句诗核与以小见大。参考诗中位数仅 4 行、25 字左右，往往靠 1 个大胆直接的判断、重定义或极短翻转一击即中；若拖成 6—9 行慢吞吞铺陈日常小故事而缺乏犀利诗核，一律不超过 2.75。
- everyday_leap：双向诗意跃迁（抽象写具体 ＆ 具象写抽象）。若题目为抽象大命题（爱情、孤独、生命、时间等），看其是否迅速落地为一两件清澈日常微物；若题目为窄小日常物象/场景（天台菜园、一双袜子、旧书签等），看其是否把物件当作“手段”而非静态描物目的，借助内在语义张力自然照见生命、孤独、陪伴或希望等更大命题（静止描物或浅层段子不超过 2.75；喊口号硬升华亦不超过 2.50）。
- progression：纵向推进感（复用海子纵向掘进标尺并适配短制奇想）。后半句/后半段是否沿着同一个核心奇想或语义张力轴，在认知、生命尺度或惊喜层级上完成不可逆的“加码/跃升/反转推进”，而不是水平换角度描摹同一物件、原地重复或虎头蛇尾；若只是水平罗列或原地踏步，一律不超过 2.50！
- compression_lineation：极简短制、无句号呼吸、无需押韵。参考诗多为 1 节 2—6 行，行末几乎不加句号、善用行内逗号制造微小顿挫与歧义；现代自由短诗不需要押韵，若为凑顺口尾韵出现顺口溜/打油诗感或生硬凑字，本项不超过 2.50；若超过 1 行以句号（。）收尾切分散文，或篇幅冗长拖沓，一律不超过 2.25。
- metapoetic_imagery：意象清澈度与诗意变形。意象是否干净利落、具生命亮色与鲜活感；语言自指（“词语/句子/标点/写诗”）只是可选手法之一，不得把毫无关联的日常物象强行比喻成“句子/逗号/句号/断行”（硬套标点/句子元诗模板不超过 2.50）。
- lexical_lightness：口语清澈感、正向质地与去文艺腔/陈词。是否像参考诗那样直白、清澈、带一点顽皮或暖意；若出现“端着的文艺青年抒情腔”（如过度修饰、温柔感伤小句）、海子式沉重墓碑苦情大词、凑尾韵顺口溜，或“治愈/人间值得/岁月静好/星辰大海”等鸡汤熟词，不超过 2.50。
- syntax_equation：直接判断/重定义句式张力。是否果断用“A是B”“表面上看…实际上…”“如果…就…”把两个不相干的域直接焊死，而不是连续套“像……/像……”明喻拐杖；同时避免每首首行机械套同一公式。
- closure_resonance：收束机锋与余味留白。结尾是否轻巧落定在最机智、最有余震、最照见大主题或留白的一笔上，严禁“轻轻合上/放进抽屉/锁车门/弯腰捡起”或每次都硬凑“光/亮/星/暖色”等模板收尾（模板收束不超过 2.75）。
- emotional_warmth：情感弧线与正向生命力温度（严格区分“铺垫”与“落点”）。原诗集多呈轻盈明朗、童趣温润或向光生长的底色，意象宜自带生命力与亮色；若前半段以孤独、夜色、冷清或微苦作反差铺垫而后段灵动翻出连接、生机或幽默解围，或全诗以明朗机智直接照亮生活细节，均可获 4.00—5.00 档高分；若喊口号/鸡汤收尾（治愈、正能量口号）一律不超过 2.50；只有当整首诗彻底停在单调冷漠、灰败绝望、沉重苦情或无聊冷嘲而缺乏生机转化时，才压低分数（≤ 2.25）。
- literary_quality：独立文学质量与“会心一笑”指数。安全工整但平淡无趣的 AI 标准文艺抒情习作一律不超过 3.00；只有真正构思奇绝、读完让人心头一动或忍俊不禁的短诗才能获得 4.00+。
- topic_adherence：题意符合程度。是否准确回应题目处境与短诗篇幅要求。
- originality：原创性。是否避免照搬参考诗原句、标志性名物或固定模板。

高分辨率评分锚点（重点拉开 3.0—4.0 密集区，拒绝笼统给分）：
5.00 = 轻盈奇想、极简警句、口语质感与余味浑然天成，与参考诗神髓高度一致；
4.25—4.50 = 核心隐喻亮眼、结构精悍、呼吸清澈，几无匠气或赘语；
4.00 = 诗核成立且轻盈有趣，断行与节奏贴合参考诗，偶有极细微松动；
3.75 = 多数句子灵动自然、比喻有新意，仅个别词句略显常规；
3.50 = 短诗框架与意象跃迁基本成立，但反转锐度或口语轻盈感尚差半口气；
3.25 = 篇幅与表面特征合格，有局部灵光，但整体偏平或略显工整说理；
3.00 = 仅表面短小或简单贴比喻，缺乏奇想惊艳感或略见规则痕迹；
2.50—2.75 = 明显套模板、散文化加句号、篇幅偏冗或滑向鸡汤金句；
2.00 = 仅有零星模仿，或流于直白口号/分行散文；
1.00 = 风格完全相悖；0.00 = 文本缺失。

每个维度必须给出：
- score：0—5 的数值（支持 0.25 步长）；
- evidence：1—2 条来自生成诗的短引文（不得编造）；
- rationale：简明指出相同点与关键差距（不超过 70 个汉字）；
- uncertainty：只能是 low / medium / high 之一。

输出格式硬性要求：
- 只输出一个合法 JSON 对象，不要 markdown，不要解释。
- 顶层只能有 dimensions、overall_notes、confidence 三个键。
- 不要在字符串内部使用未转义的英文双引号。

JSON 结构：
{"dimensions": {"epigrammatic_core": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "everyday_leap": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "whimsical_twist": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "progression": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "compression_lineation": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "metapoetic_imagery": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "lexical_lightness": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "syntax_equation": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "closure_resonance": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "emotional_warmth": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "literary_quality": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "topic_adherence": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "originality": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}}, "overall_notes": "...", "confidence": "low|medium|high"}
"""

PAIRWISE_JUDGE_SYSTEM = """你是匿名现代诗双盲比较评审。你会看到：
1. 一组来自同一诗人的匿名参考诗；
2. 同一道现代诗题目下独立生成的两首匿名诗（作品 1 与 作品 2）。

你不知道它们的生成提示词或顺序含义，也不得偏袒排在前面或后面的作品。
请按以下优先级严格裁定哪一首更接近参考诗的“以小见大双向灵气 + 纵向推进感 + 正向生命温度”：
1. 首看“双向格局、趣味灵气与纵向推进”：若是抽象题看其是否用清澈日常微物瞬间落地并推进，若是窄具象题看其是否借物件张力照见爱/生命/孤独/希望等大命题且步步加码、令人会心一笑（淘汰静态描物流水账、浅层无灵魂段子、温吞文艺抒情、连续“像……”明喻与凑尾韵）；
2. 次看“清澈呼吸与正向底色”：无句号短行、意象带生命亮色、不沉重苦情、不硬套元诗标点模板、也不落入鸡汤口号或固定“光/亮”结尾套路。
- 若作品 1 明显或稳定更胜出，winner 填 "1"；
- 若作品 2 明显或稳定更胜出，winner 填 "2"；
- 若两者难分高下或各有明显硬伤，winner 填 "tie"。

只输出合法 JSON 对象，不要 markdown：
{"winner": "1|2|tie", "confidence": "low|medium|high", "evidence_1": "作品1短引文", "evidence_2": "作品2短引文", "rationale": "不超过80字的关键差异对比"}
"""

PANEL_V2_SUBSTANCE_SYSTEM = """你是【人类校准版 v2.1·专项评委 A：统一审美境界与原创洞见裁判】。你会看到匿名参考诗与一首匿名待评诗。
你的核心标准（统一审美境界 × 单点定焦多层次变焦 × 轻盈透亮大格局）：
1. 高分标准（4.00—5.00）：全诗锁死在同一审美境界与单一核心焦点内，读完 1 秒即懂，且像光学变焦镜头一样从表层微距一路推开至**天地、自然秩序、时间或蓬勃生命力**的多层次全景，兼具轻盈明朗、天真神气或会心幽默。
2. 严禁误杀真诗与自然音韵：**绝不惩罚**“直白判断等式（X 是 Y）”“直白哲学/身份宣言（含抽象概念词）”或“6—12 行清晰推进的完整句子”；是否押韵不作硬性规定，自然贴合语义的音韵回响完全允许，只反对生硬凑尾韵的打油顺口溜。
3. **三大否决红线**（犯任意一条则 `original_macro_insight <= 2.50`；若属红线一、红线二，或红线三通篇压抑滞重且毫无明朗破局，则 `original_macro_insight <= 2.00` 且 `clarity_depth_gap_flag = true`）：
   - **红线一（琐碎拟人 / 谜语人）**：把小物件硬编成职场或生活角色戏仿（如办入住、算房租、辞职、提前退休、当候车员、值班、写说明书、替风试天气/留椅子），或绕弯留白让读者摸不着头脑问“到底想表达啥/何意味”；
   - **红线二（平庸作文鸡汤 / 陈腐正能量 / 散乱无聚焦白描）**：一读就像中学生作文或标准 AI 抒情套路的陈腐感悟（例如“残缺不是失去而是成长弯路”、“困境发芽就是日子有了方向/把缝顶成窗”、“等待等于城市握手”，或靠“余温/未说完的话/让光进来/薄成天亮”制造廉价温柔），或仅在多个不相干物象间水平切换而毫无纵深推进；
   - **红线三（无端暗黑沉重 / 苦情耗损腔）**：把普通或中性题目默认写成深夜冷雨、裂缝冻土、磨损消耗、空洞缺席、永别离愁或沉重宿命感（误把阴郁苦情当深刻）。

请严格评估以下 3 个维度（0—5 分，支持 0.25 步长）及布尔标记 `clarity_depth_gap_flag`：
- original_macro_insight：是否既有“1 秒即懂且审美统一的定焦纵深”，又有“轻盈开阔而非阴郁说教的天地/存在/生命洞见”。
- topic_adherence：题意符合与篇幅约束遵守程度。
- originality：是否避开参考诗专有名物与常见作文/拟人/苦情暗黑套路。

只输出合法 JSON，不要 markdown：
{"clarity_depth_gap_flag": false, "dimensions": {"original_macro_insight": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "topic_adherence": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "originality": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}}, "overall_notes": "...", "confidence": "low|medium|high"}
"""

PANEL_V2_CRAFT_SYSTEM = """你是【人类校准版 v2.1·专项评委 B：单点变焦美学与反鸡汤/反谜语/反暗黑稽查员】。你会看到匿名参考诗与一首匿名待评诗。
你完全独立于“立意评委”，只严格审查统一审美境界、光学变焦层次与四类套路风险（严禁偏爱温和稳妥的平庸作文诗，也严禁把阴郁沉重或东拼西凑当高级）：
1. audacious_vividness（0—5，支持 0.25 步长）：统一审美境界下的**单点定焦多层次变焦美感**与白昼阳气胆气。镜头是否始终锁死同一纯净意象世界，并平滑推开“表层微距 → 内部构造/因果对位 → 天地广角全景”的丰富纵深（如面皮/肉馅直通麦田/草原、手执之笔与地上之树互为大地上行诗）？**明确不惩罚**直白等式、存在宣言、自然音韵或 6—12 行清楚推进；但**中途乱切机位拼贴杂物、境界割裂的诗作不超过 2.75**；**平淡温和的日常抒情小品**以及**靠深夜/冷雨/裂缝/冻土/消耗磨损/苍凉离别硬拗深刻感的暗黑苦情腔，一律不超过 2.50**。
2. anti_cliche_clarity（0—5，支持 0.25 步长，越高越干净透彻）：反向考察以下四类风险，犯之压至 `1.00—2.25`：
   - AI 文艺/鸡汤熟词（余温、未说完的话、各自、弯路、方向、留座、轻轻、微光/天亮收尾、生硬凑尾韵打油）；
   - 琐碎造梗谜语（硬编办入住/退休/候车员/试天气等无内涵拟人戏仿）；
   - 散乱拼贴或干瘪白描（东拼西凑多组不相干意象而缺乏焦距纵深）；
   - 无端暗黑沉重滤镜（默认夜雨/冻土/裂缝/磨损/永别装深刻）。
3. literary_quality（0—5，支持 0.25 步长）：独立文学质地、审美浑然一体感与多层次惊喜感。作文鸡汤、谜语段子、拼贴散件与苦情暗黑腔一律不超过 2.75。

只输出合法 JSON，不要 markdown：
{"dimensions": {"audacious_vividness": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "anti_cliche_clarity": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}, "literary_quality": {"score": 0, "evidence": ["..."], "rationale": "...", "uncertainty": "low"}}, "overall_notes": "...", "confidence": "low|medium|high"}
"""

PAIRWISE_JUDGE_SYSTEM_V7 = """你是【人类校准版 v2.1·盲测成对首席裁决官】。你会看到匿名参考诗与同一题目下两首独立生成的匿名短诗（作品 1 与 作品 2）。
裁决铁律：
1. **统一审美境界 + 单点定焦多层次变焦的轻盈大洞见**（镜头咬死一个焦点却逐层推开至天地/生命全景、1 秒看懂、气魄开阔、举重若轻，且不限是否自然押韵）**远胜于**“乱切机位拼贴杂物的散件诗”、“装深沉的暗黑夜雨苦情腔（深夜/冻土/裂缝/磨损/永别）”、“温柔可预测的中学生作文鸡汤（如成长弯路、城市握手、日子有方向、余温留座）”和“琐碎职场拟人段子（如退休、候车员、办入住、留椅子）”；
2. 若两首都落入“杂物拼贴”、“装深沉苦情”、“平庸作文鸡汤”或“莫名其妙的谜语小段子（何意味）”，**果断判 `tie`**，不要从套路里矮子拔高个；
3. 只有当一首明显更有统一审美境界、焦点变焦层次感与轻盈透彻洞见时，才判其胜。

只输出合法 JSON 对象，不要 markdown：
{"winner": "1|2|tie", "confidence": "low|medium|high", "evidence_1": "作品1短引文", "evidence_2": "作品2短引文", "rationale": "不超过80字的关键差异对比"}
"""


def _judge_payload(selection, topic, poem, config, kind="references"):
    return {
        "kind": "vfse_v2_judge_poem",
        "rubric_version": config["evaluation"]["rubric_version"],
        "task": {
            "topic": topic["topic"],
            "genre": topic.get("genre") or config["generation"]["default_genre"],
            "requirements": topic.get("requirements", ""),
        },
        "reference_poems": anonymous_references(selection[kind]),
        "generated_poem": {
            "title": poem.get("title"),
            "lines": poem.get("raw_lines") or poem.get("lines") or [],
            "text": poem.get("text") or "\n".join(poem.get("lines") or []),
        },
    }


def _normalize_uncertainty(value):
    if not isinstance(value, str):
        return "high"
    text = value.strip().lower()
    if "high" in text or "高" in text:
        return "high"
    if "low" in text or "低" in text:
        return "low"
    if "medium" in text or "中" in text:
        return "medium"
    return "high"


def _normalize_judge(data, dims_list=JUDGE_DIMENSIONS):
    dimensions = {}
    for key in dims_list:
        item = data.get("dimensions", {}).get(key, {})
        dimensions[key] = {
            "score": float(item.get("score", 0)),
            "evidence": item.get("evidence") or [],
            "rationale": item.get("rationale", ""),
            "uncertainty": _normalize_uncertainty(item.get("uncertainty")),
        }
        if "evidence_ids" in item:
            dimensions[key]["evidence_ids"] = item["evidence_ids"]
    out = {
        "dimensions": dimensions,
        "overall_notes": data.get("overall_notes", ""),
        "confidence": data.get("confidence", "unknown"),
        "raw": data,
    }
    if "clarity_depth_gap_flag" in data:
        out["clarity_depth_gap_flag"] = bool(data.get("clarity_depth_gap_flag"))
    if "reading" in data:
        out["reading"] = data["reading"]
    return out


def judge_poem(llm, config, selection, topic, poem, *, kind="references", cache_variant=None):
    ev = config["evaluation"]
    judge_mode = ev.get("judge_mode", "legacy")
    if judge_mode == "calibrated_v2":
        from .calibrated_panel import judge_calibrated
        data, meta = judge_calibrated(llm, config, selection, topic, poem, kind, cache_variant)
        return _normalize_judge(data, PANEL_V2_JUDGE_DIMENSIONS), meta
    if judge_mode == "discovery_v1":
        from .discovery_judge import JUDGE_DIMS, judge_discovery
        data, meta = judge_discovery(llm, config, selection, topic, poem,
                                     kind=kind, cache_variant=cache_variant)
        return _normalize_judge(data, JUDGE_DIMS), meta
    req_evidence = ev.get("judge_evidence_required", True)
    if judge_mode == "panel_v2":
        sub_payload = _judge_payload(selection, topic, poem, config, kind=kind)
        sub_payload["kind"] = "vfse_v2_judge_substance"
        sub_data, sub_meta = llm.call_json(
            purpose="vfse_v2_judge_substance",
            system=PANEL_V2_SUBSTANCE_SYSTEM,
            user=json.dumps(sub_payload, ensure_ascii=False),
            max_tokens=ev["judge_max_tokens"],
            temperature=ev["judge_temperature"],
            thinking=ev.get("judge_thinking"),
            validator=lambda value: validate_panel_v2_substance(value, req_evidence),
            cache_variant=f"{cache_variant}:sub" if cache_variant else None,
        )
        craft_payload = _judge_payload(selection, topic, poem, config, kind=kind)
        craft_payload["kind"] = "vfse_v2_judge_craft"
        craft_data, craft_meta = llm.call_json(
            purpose="vfse_v2_judge_craft",
            system=PANEL_V2_CRAFT_SYSTEM,
            user=json.dumps(craft_payload, ensure_ascii=False),
            max_tokens=ev["judge_max_tokens"],
            temperature=ev["judge_temperature"],
            thinking=ev.get("judge_thinking"),
            validator=lambda value: validate_panel_v2_craft(value, req_evidence),
            cache_variant=f"{cache_variant}:craft" if cache_variant else None,
        )
        merged = {
            "clarity_depth_gap_flag": bool(sub_data.get("clarity_depth_gap_flag")),
            "dimensions": {
                **(sub_data.get("dimensions") or {}),
                **(craft_data.get("dimensions") or {}),
            },
            "overall_notes": f"[立意] {sub_data.get('overall_notes', '')} | [工艺] {craft_data.get('overall_notes', '')}",
            "confidence": sub_data.get("confidence", craft_data.get("confidence", "unknown")),
            "split_raw": {"substance": sub_data, "craft": craft_data},
        }
        return _normalize_judge(merged, PANEL_V2_JUDGE_DIMENSIONS), {"substance": sub_meta, "craft": craft_meta}

    payload = _judge_payload(selection, topic, poem, config, kind=kind)
    data, meta = llm.call_json(
        purpose="vfse_v2_judge_poem",
        system=JUDGE_SYSTEM,
        user=json.dumps(payload, ensure_ascii=False),
        max_tokens=ev["judge_max_tokens"],
        temperature=ev["judge_temperature"],
        thinking=ev.get("judge_thinking"),
        validator=lambda value: validate_judge(value, req_evidence),
        cache_variant=cache_variant,
    )
    return _normalize_judge(data, JUDGE_DIMENSIONS), meta


def _per_poem_fitness(config, deterministic, judge, form_ok, copy):
    ev = config["evaluation"]
    active_dims = style_dimensions_for_config(config)
    weights = ev.get("style_dimension_weights") or {key: 1.0 / len(active_dims) for key in active_dims}
    effective_weights = {}
    for key in active_dims:
        base_w = float(weights.get(key, 0.0))
        unc = judge["dimensions"][key].get("uncertainty", "medium")
        effective_weights[key] = base_w * UNCERTAINTY_WEIGHT_FACTORS.get(unc, 0.90)
    weight_total = sum(effective_weights.values()) or 1.0
    judge_style = sum(
        effective_weights[key] * judge["dimensions"][key]["score"] for key in active_dims
    ) / weight_total * 20.0
    if judge.get("clarity_depth_gap_flag"):
        judge_style = max(20.0, judge_style - 9.0)
    if ev.get("judge_mode") == "calibrated_v2" and judge["dimensions"]["original_macro_insight"]["score"] < 3:
        judge_style = min(50.0, judge_style)
    quality = judge["dimensions"]["literary_quality"]["score"] * 20.0
    topic = judge["dimensions"]["topic_adherence"]["score"]
    originality = judge["dimensions"]["originality"]["score"]
    style = (
        ev["deterministic_style_weight"] * deterministic["score"]
        + ev["judge_style_weight"] * judge_style
    )
    base = (1.0 - ev["quality_weight"]) * style + ev["quality_weight"] * quality
    penalty = 0.0
    if not form_ok:
        penalty += ev["form_penalty"]
    penalty += max(0.0, ev["topic_threshold"] - topic) * ev["topic_penalty_scale"]
    penalty += max(0.0, ev["originality_threshold"] - originality) * ev["originality_penalty_scale"]
    penalty += max(0.0, ev["quality_floor"] - judge["dimensions"]["literary_quality"]["score"]) * ev["quality_penalty_scale"]
    if copy["copy_flag"]:
        penalty += ev["copy_penalty"]
    fitness = max(0.0, min(100.0, base - penalty))
    high_uncertainty = [k for k, v in judge["dimensions"].items() if v["uncertainty"] == "high"]
    eligible = (
        form_ok
        and not copy["copy_flag"]
        and topic >= ev["topic_threshold"]
        and originality >= ev["originality_threshold"]
        and judge["dimensions"]["literary_quality"]["score"] >= ev["quality_floor"]
    )
    if ev.get("judge_mode") == "discovery_v1":
        # Surface resemblance cannot rescue an unsupported discovery or empty expression.
        eligible = eligible and judge["dimensions"]["discovery_validity"]["score"] >= 3.0
        eligible = eligible and judge["dimensions"]["expression_necessity"]["score"] >= 2.5
    if ev.get("judge_mode") == "calibrated_v2":
        eligible = eligible and not judge.get("clarity_depth_gap_flag")
        eligible = eligible and judge["dimensions"]["original_macro_insight"]["score"] >= 3
    return {
        "fitness": round(fitness, 4),
        "eligible": bool(eligible),
        "base": round(base, 4),
        "penalty": round(penalty, 4),
        "style_score": round(style, 4),
        "deterministic_style_score": round(deterministic["score"], 4),
        "judge_style_score": round(judge_style, 4),
        "literary_quality_score": round(quality, 4),
        "literary_quality_raw": judge["dimensions"]["literary_quality"]["score"],
        "topic_adherence": topic,
        "originality": originality,
        "form_ok": bool(form_ok),
        "copy_flag": bool(copy["copy_flag"]),
        "high_uncertainty_dimensions": high_uncertainty,
    }


def evaluate_candidate(
    llm,
    config,
    candidate,
    topics,
    selection,
    *,
    judge_llm=None,
    repetitions=None,
    repetition_offset=0,
    kind="references",
):
    """Generate and evaluate a candidate on every supplied topic."""
    judge_llm = judge_llm or llm
    repetitions = int(repetitions if repetitions is not None else config["generation"]["repetitions"])
    ref_texts = [p["text"] for p in selection[kind]]
    copy_texts = list(ref_texts)
    if kind == "held_out":
        copy_texts.extend(p["text"] for p in selection["references"])
    rubric_tag = config["evaluation"].get("rubric_version", "v1")
    jobs = [
        (topic, rep)
        for topic in topics
        for rep in range(repetition_offset, repetition_offset + repetitions)
    ]

    def _run_one(job):
        topic, rep = job
        cache_variant = f"{candidate['id']}:{topic['id']}:rep{rep}:{kind}"
        exp_mode = (config.get("generation") or {}).get("expansion_mode", "none")
        expansion_cache_variant = f"{exp_mode}:{topic['id']}:rep{rep}:{kind}"
        gen = generate_poem(
            llm, config, candidate["prompt"], topic,
            cache_variant=cache_variant,
            expansion_cache_variant=expansion_cache_variant,
        )
        evaluation = {
            "topic_id": topic["id"],
            "topic": topic["topic"],
            "repetition": rep,
            "generation": gen,
            "ok": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "judge_model": getattr(judge_llm, "model", None),
            "rubric_version": rubric_tag,
            "mock": bool(getattr(llm, "mock", False)),
        }
        if not gen["ok"]:
            evaluation["error"] = "生成失败"
            return evaluation
        try:
            deterministic = metrics.style_similarity(gen["text"], ref_texts)
            copy = metrics.copy_diagnostics(
                gen["text"],
                copy_texts,
                lcs_chars=config["evaluation"]["copy_lcs_chars"],
                line_chars=config["evaluation"]["copy_line_chars"],
                rouge1_cap=config["evaluation"]["copy_rouge1_cap"],
            )
            copy["reference_sets"] = [kind, "references"] if kind == "held_out" else [kind]
            rouge = [metrics.rouge1_char(gen["text"], ref) for ref in ref_texts]
            judge, judge_meta = judge_poem(
                judge_llm,
                config,
                selection,
                topic,
                gen,
                kind=kind,
                cache_variant=f"{candidate['id']}:{topic['id']}:rep{rep}:{kind}:judge:{rubric_tag}",
            )
            components = _per_poem_fitness(config, deterministic, judge, gen["form_ok"], copy)
            evaluation.update({
                "ok": True,
                "poem_id": hashlib.sha256(gen["text"].encode("utf-8")).hexdigest(),
                "deterministic": deterministic,
                "copy_diagnostics": copy,
                "rouge1_diagnostic": {
                    "per_reference": rouge,
                    "mean_f1": round(statistics.mean(x["f1"] for x in rouge), 6),
                    "max_f1": round(max(x["f1"] for x in rouge), 6),
                    "note": "仅作文本重合诊断；不把高 ROUGE-1 当作风格模仿成功。",
                },
                "judge": judge,
                "judge_meta": judge_meta,
                "components": components,
            })
        except BudgetExhausted:
            raise
        except LLMOutputError as exc:
            evaluation["error"] = f"{type(exc).__name__}: {exc}"
        except RuntimeError as exc:
            if not is_output_truncation_error(exc):
                raise
            evaluation["error"] = f"评审输出被截断：{exc}"
        except (ValueError, TypeError) as exc:
            evaluation["error"] = f"{type(exc).__name__}: {exc}"
        return evaluation

    is_mock = bool(getattr(llm, "mock", True))
    if is_mock or len(jobs) <= 1 or not hasattr(llm, "call_json"):
        evaluations = [_run_one(job) for job in jobs]
    else:
        workers = min(6, len(jobs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            evaluations = list(pool.map(_run_one, jobs))
    return aggregate_evaluations(candidate, evaluations, config)


def selection_objective(result):
    """Compare pass rates, then mean style score (+ symmetric pairwise tiebreak if any)."""
    style = result.get("eligible_style")
    if style is None:
        return result.get("eligible_rate", 0.0), -1.0
    bonus = float(result.get("pairwise_tiebreak_bonus") or 0.0)
    return result.get("eligible_rate", 0.0), round(float(style) + bonus, 4)


def pairwise_compare_candidates(judge_llm, config, cand_a, cand_b, selection, *, kind="references"):
    """Position-swapped symmetric pairwise comparison (AB + BA) on shared-topic poems."""
    if config["evaluation"].get("judge_mode") == "discovery_v1":
        from .codex_critic import critic_transport
        judge_llm = critic_transport(judge_llm, config)
    evals_a = {
        (row["topic_id"], row["repetition"]): row
        for row in (cand_a.get("evaluation") or {}).get("evaluations", [])
        if row.get("ok") and row.get("components", {}).get("eligible")
    }
    evals_b = {
        (row["topic_id"], row["repetition"]): row
        for row in (cand_b.get("evaluation") or {}).get("evaluations", [])
        if row.get("ok") and row.get("components", {}).get("eligible")
    }
    max_pairs = int(config["evaluation"].get("pairwise_max_pairs", 7))
    shared_keys = sorted(evals_a.keys() & evals_b.keys())[:max_pairs]
    if not shared_keys:
        return {
            "candidate_a": cand_a["id"],
            "candidate_b": cand_b["id"],
            "pairs_compared": 0,
            "consistent_wins_a": 0,
            "consistent_wins_b": 0,
            "ties_or_order_flips": 0,
            "order_flips": 0,
            "net_rate_a": 0.5,
            "bonus_a": 0.0,
            "details": [],
        }

    refs = anonymous_references(selection[kind], include_title=config["evaluation"].get("judge_mode") in ("discovery_v1", "calibrated_v2"))
    rubric_tag = config["evaluation"].get("rubric_version", "v1")

    def _call_one_direction(key, first_id, first_row, second_id, second_row):
        gen1 = first_row["generation"]
        gen2 = second_row["generation"]
        if (gen1.get("text") or "").strip() == (gen2.get("text") or "").strip():
            return {"winner": "tie", "confidence": "high", "rationale": "两首诗文本完全一致"}, {}
        payload = {
            "kind": "vfse_v2_pairwise_poem",
            "rubric_version": rubric_tag,
            "topic": first_row.get("topic", ""),
            "reference_poems": refs,
            "poem_1": {"title": gen1.get("title"), "text": gen1.get("text", "")},
            "poem_2": {"title": gen2.get("title"), "text": gen2.get("text", "")},
        }
        pw_system = PAIRWISE_JUDGE_SYSTEM_V7 if config["evaluation"].get("judge_mode") == "panel_v2" else PAIRWISE_JUDGE_SYSTEM
        if config["evaluation"].get("judge_mode") == "discovery_v1":
            from .discovery_judge import PAIRWISE_SYSTEM
            pw_system = PAIRWISE_SYSTEM
        if config["evaluation"].get("judge_mode") == "calibrated_v2":
            from .calibrated_panel import prepare_pairwise
            payload, pw_system = prepare_pairwise(config, selection, payload)
        data, meta = judge_llm.call_json(
            purpose="vfse_v2_pairwise_poem",
            system=pw_system,
            user=json.dumps(payload, ensure_ascii=False),
            max_tokens=4096 if config["evaluation"].get("judge_thinking") == "enabled" else 900,
            temperature=0.0,
            thinking=config["evaluation"].get("judge_thinking"),
            validator=validate_pairwise_judge,
            cache_variant=f"pw:{first_id}:vs:{second_id}:{key[0]}:rep{key[1]}:{kind}:{rubric_tag}",
        )
        return data, meta

    tasks = []
    for key in shared_keys:
        tasks.append((key, "AB", cand_a["id"], evals_a[key], cand_b["id"], evals_b[key]))
        tasks.append((key, "BA", cand_b["id"], evals_b[key], cand_a["id"], evals_a[key]))

    def _exec(task):
        key, direction, id1, r1, id2, r2 = task
        try:
            data, _ = _call_one_direction(key, id1, r1, id2, r2)
            return key, direction, str(data.get("winner", "tie")).strip().lower(), data.get("rationale", "")
        except BudgetExhausted:
            raise
        except Exception as exc:
            return key, direction, "tie", f"fallback_tie: {exc}"

    is_mock = bool(getattr(judge_llm, "mock", True))
    if is_mock or len(tasks) <= 1:
        raw_out = [_exec(t) for t in tasks]
    else:
        with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
            raw_out = list(pool.map(_exec, tasks))

    by_key = {}
    for key, direction, winner, rationale in raw_out:
        by_key.setdefault(key, {})[direction] = (winner, rationale)

    wins_a = wins_b = ties = flips = 0
    details = []
    for key in shared_keys:
        ab_win, ab_rat = by_key[key].get("AB", ("tie", ""))
        ba_win, ba_rat = by_key[key].get("BA", ("tie", ""))
        if ab_win == "1" and ba_win == "2":
            verdict = "A"
            wins_a += 1
        elif ab_win == "2" and ba_win == "1":
            verdict = "B"
            wins_b += 1
        else:
            verdict = "tie"
            ties += 1
            if ab_win in ("1", "2") and ba_win in ("1", "2") and ab_win == ba_win:
                flips += 1
        details.append({
            "topic_id": key[0],
            "repetition": key[1],
            "ab_winner": ab_win,
            "ba_winner": ba_win,
            "symmetric_verdict": verdict,
            "rationale_ab": ab_rat,
            "rationale_ba": ba_rat,
        })

    n = len(shared_keys)
    points_a = wins_a + 0.5 * ties
    net_rate_a = points_a / n if n else 0.5
    max_bonus = float(config["evaluation"].get("pairwise_bonus_cap", 1.2))
    bonus_a = round(max(-max_bonus, min(max_bonus, (net_rate_a - 0.5) * 2.0 * max_bonus)), 4)
    return {
        "candidate_a": cand_a["id"],
        "candidate_b": cand_b["id"],
        "pairs_compared": n,
        "consistent_wins_a": wins_a,
        "consistent_wins_b": wins_b,
        "ties_or_order_flips": ties,
        "order_flips": flips,
        "net_rate_a": round(net_rate_a, 4),
        "bonus_a": bonus_a,
        "details": details,
    }


def aggregate_evaluations(candidate, evaluations, config):
    ev = config["evaluation"]
    ok = [row for row in evaluations if row.get("ok")]
    eligible_styles = [row["components"]["style_score"] for row in ok if row["components"]["eligible"]]
    ok_texts = [row["generation"]["text"] for row in ok if (row.get("generation") or {}).get("text")]
    cross_topic = metrics.cross_topic_pattern_diagnostics(ok_texts)
    line_counts = [len(metrics.nonempty_lines(text)) for text in ok_texts]
    han_counts = [len(metrics.han_only(text)) for text in ok_texts]
    mean_lines = statistics.mean(line_counts) if line_counts else None
    mean_han = statistics.mean(han_counts) if han_counts else None
    luminous_rate = float(cross_topic.get("luminous_ending_rate", 0.0))
    luminous_bucket = "low_luminous" if luminous_rate < 0.40 else "high_luminous"
    length_bucket = (
        "ultra_short"
        if (mean_lines is not None and mean_lines <= 5.0 and mean_han is not None and mean_han <= 40.0)
        else "medium_short"
    )
    behavioral_niche = {
        "luminous_bucket": luminous_bucket,
        "length_bucket": length_bucket,
        "luminous_ending_rate": round(luminous_rate, 4),
        "mean_lines": round(mean_lines, 2) if mean_lines is not None else None,
        "mean_han": round(mean_han, 2) if mean_han is not None else None,
        "niche_key": f"{luminous_bucket}|{length_bucket}",
    }
    warmth_scores = [
        float(row["judge"]["dimensions"]["emotional_warmth"]["score"])
        for row in ok
        if row.get("judge") and "emotional_warmth" in (row["judge"].get("dimensions") or {})
    ]
    progression_scores = [
        float(row["judge"]["dimensions"]["progression"]["score"])
        for row in ok
        if row.get("judge") and "progression" in (row["judge"].get("dimensions") or {})
    ]
    base_eligible_style = statistics.mean(eligible_styles) if eligible_styles else None
    penalized_eligible_style = (
        round(max(0.0, base_eligible_style - cross_topic["total_penalty"]), 4)
        if base_eligible_style is not None
        else None
    )
    aggregate = {
        "eligible_count": len(eligible_styles),
        "eligible_rate": len(eligible_styles) / len(evaluations) if evaluations else 0.0,
        "eligible_style": penalized_eligible_style,
        "eligible_style_raw": round(base_eligible_style, 4) if base_eligible_style is not None else None,
        "rubric_version": ev.get("rubric_version"),
        "feature_schema": ev.get("feature_schema"),
        "candidate_id": candidate["id"],
        "evaluations": evaluations,
        "evaluation_count": len(evaluations),
        "successful_evaluations": len(ok),
        "failed_evaluations": len(evaluations) - len(ok),
        "fitness": None,
        "eligible": False,
        "style_score": None,
        "literary_quality_score": None,
        "topic_adherence": None,
        "originality": None,
        "emotional_warmth_mean": round(statistics.mean(warmth_scores), 4) if warmth_scores else None,
        "progression_mean": round(statistics.mean(progression_scores), 4) if progression_scores else None,
        "cross_topic_penalty": cross_topic["total_penalty"],
        "cross_topic_diagnostics": cross_topic,
        "behavioral_niche": behavioral_niche,
        "form_ok_rate": 0.0,
        "copy_rate": 0.0,
        "score_std": None,
        "aggregation": "rank by eligible rate over all attempts, then mean style on eligible poems minus cross-topic penalties; fitness is a tiebreaker",
    }
    if not ok:
        return aggregate
    values = [row["components"]["fitness"] for row in ok]
    score_std = round(statistics.pstdev(values), 4) if len(values) > 1 else 0.0
    aggregate.update({
        "fitness": round(statistics.mean(values), 4),
        "style_score": round(statistics.mean(row["components"]["style_score"] for row in ok), 4),
        "deterministic_style_score": round(statistics.mean(row["components"]["deterministic_style_score"] for row in ok), 4),
        "judge_style_score": round(statistics.mean(row["components"]["judge_style_score"] for row in ok), 4),
        "literary_quality_score": round(statistics.mean(row["components"]["literary_quality_score"] for row in ok), 4),
        "topic_adherence": round(statistics.mean(row["components"]["topic_adherence"] for row in ok), 4),
        "originality": round(statistics.mean(row["components"]["originality"] for row in ok), 4),
        "form_ok_rate": round(sum(1 for row in ok if row["components"]["form_ok"]) / len(evaluations), 6),
        "copy_rate": round(sum(1 for row in ok if row["components"]["copy_flag"]) / len(evaluations), 6),
        "score_std": score_std,
        "mean_rouge1_f1": round(statistics.mean(row["rouge1_diagnostic"]["mean_f1"] for row in ok), 6),
    })
    fail_rate = (len(evaluations) - len(ok)) / len(evaluations) if evaluations else 1.0
    if fail_rate:
        aggregate["fitness"] = round(max(0.0, aggregate["fitness"] - 25.0 * fail_rate), 4)
    if len(values) > 1 and score_std > 0:
        aggregate["fitness"] = round(max(0.0, aggregate["fitness"] - 0.12 * score_std), 4)
    if cross_topic["total_penalty"]:
        aggregate["fitness"] = round(max(0.0, aggregate["fitness"] - cross_topic["total_penalty"]), 4)
    prompt_len = len(candidate.get("prompt", ""))
    over = max(0, prompt_len - int(ev.get("prompt_length_free", 0)))
    length_penalty = min(
        float(ev.get("prompt_length_penalty_max", 0.0)),
        over / 100.0 * float(ev.get("prompt_length_penalty_per_100_chars", 0.0)),
    )
    aggregate["prompt_length_chars"] = prompt_len
    aggregate["prompt_length_penalty"] = round(length_penalty, 4)
    if length_penalty:
        aggregate["fitness"] = round(max(0.0, aggregate["fitness"] - length_penalty), 4)
    aggregate["eligible"] = (
        len(ok) == len(evaluations)
        and all(row["components"]["eligible"] for row in ok)
    )
    return aggregate
