"""Host-side selection of genuine human ratings for preference calibration."""


PREFERENCE_CONTEXT = """你要预测本项目用户的审美取舍，而非给出泛泛的文学好感分。
user_preference_examples 中 user_rating 是已有的真实人工评分（1—5分）；
developer_interpretation 是开发者解释，不冒充用户原话，也不是必须接受的解读。
这些例子只用于理解评分尺度。待评诗及其受控改写的原作已排除；不得猜其身份。
同题作品可以有截然不同的高低分，不能按题目或关键词套分。
reference_poems 只提供风格观察，不保证每一首都是高质量范本；实际人工偏好优先。
请具体比较至少一个高分例子和一个低分例子的有效关系，说明待评诗更接近哪一边。
不能为圆通添加诗里没有的历史、心理或社会背景。读得顺、拟人有趣、气氛好看
只说明表达可能通畅，不能自动证明有新的认识或真实情感。直接判断和身份宣言
也可以有力量，不能因为缺少道具就扣分。最终判断按人工取舍校准，仍须有原文依据。"""

PREFERENCE_CONTRACT = PREFERENCE_CONTEXT + """
在现有JSON结构外增加 preference_comparison 对象：
{high_anchor:高分例子的label, low_anchor:低分例子的label,
  explanation:待评诗与这两个例子在有效关系上的具体异同}。"""


def select_examples(anchors, poem, excluded_texts=()):
    excluded = {s.strip() for s in excluded_texts}
    excluded.add(poem.get("text", "").strip())
    examples = []
    for i, anchor in enumerate(anchors, 1):
        if anchor["text"].strip() in excluded:
            continue
        examples.append({
            "label": f"A{i:02d}",
            "title": anchor["title"],
            "text": anchor["text"],
            "user_rating": anchor["user_rating"],
            "developer_interpretation": anchor.get("explanation", ""),
        })
    return examples


def validate_comparison(value, examples):
    comparison = value.get("preference_comparison") if isinstance(value, dict) else None
    if not isinstance(comparison, dict):
        return ["preference_comparison必须是对象"]
    by_label = {a["label"]: a for a in examples}
    issues = []
    for key, high in (("high_anchor", True), ("low_anchor", False)):
        label = comparison.get(key)
        anchor = by_label.get(label) if isinstance(label, str) else None
        if anchor is None or not (anchor["user_rating"] >= 4 if high else anchor["user_rating"] <= 2):
            issues.append(f"preference_comparison.{key}必须指向实际存在的相应高分或低分例子")
    explanation = comparison.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        issues.append("preference_comparison.explanation必须具体说明异同")
    return issues
