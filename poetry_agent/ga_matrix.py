"""Multi-generation Genetic Algorithm (GA) candidate poetry matrix for VerseForge Step 1."""
from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
import re
from typing import Callable
from uuid import uuid4

from .client import DeepSeekClient
from .core import (
    CLASSICAL_AESTHETIC,
    MODERN_AESTHETIC,
    SYSTEM,
    Poem,
    Task,
    check,
    compose,
    load_optimal_style_prompt,
    load_vfse_v2_style_prompt,
    metrical_revision_feedback,
    style_engine_system_prompt,
)
from .runtime_budget import BudgetedClient
from .studio import (
    ALLOWED_EXPANSION_MODELS,
    ALLOWED_EXPANSION_MODES,
    _style_v4_diagnostics,
    _style_vfse_v2_diagnostics,
    _stylometry_fallback_score,
    final_meter,
    interpret_modular,
)
from .style import stylometry

ALLOWED_MATRIX_GENRES = ("auto", "modern", "gushi", "wujue", "qijue", "wulv", "qilv", "ci")
ALLOWED_STYLE_MODES = ("rpe_v6", "vfse_v2", "rpe_v4", "standard")
MUTATION_STRATEGIES = (
    ("forge_single_core", "聚核深化 · 单一核心张力"),
    ("sculptural_edge", "句法雕琢 · 音步与分行"),
    ("imagery_deepen", "意象炼意 · 去套话与实感"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_topic_phrase(prompt: str) -> str:
    first = next((line.strip() for line in (prompt or "").splitlines() if line.strip()), "无题")
    first = re.sub(r"^(?:主题|题目|题画绝句|要求)[:：]?\s*", "", first)
    return first[:28] or "诗心"


def _infer_genre(prompt: str, hint: str) -> str:
    if hint != "auto":
        return hint
    text = prompt or ""
    for kw, g in (
        ("忆江南", "ci"),
        ("五律", "wulv"),
        ("五言律诗", "wulv"),
        ("七律", "qilv"),
        ("七言律诗", "qilv"),
        ("五绝", "wujue"),
        ("五言绝句", "wujue"),
        ("五言律绝", "wujue"),
        ("七绝", "qijue"),
        ("七言绝句", "qijue"),
        ("古风", "gushi"),
        ("古诗", "gushi"),
    ):
        if kw in text:
            return g
    return "modern"


def _check_gushi(poem_dict: dict, max_lines: int) -> list[str]:
    issues = []
    lines = poem_dict.get("lines") or []
    if not lines:
        return ["古风正文为空"]
    if len(lines) > max_lines:
        issues.append(f"正文{len(lines)}句，超过上限{max_lines}句")
    for idx, line in enumerate(lines, 1):
        chars = re.findall(r"[\u4e00-\u9fff]", str(line))
        if len(chars) != 5:
            issues.append(f"第{idx}句须为5个汉字，当前{len(chars)}字")
    return issues


def _build_gushi_task(prompt: str, preference: str, max_lines: int = 8) -> tuple[dict, dict]:
    topic = _extract_topic_phrase(prompt)
    explicit = re.findall(r"(?:不超过|至多|最多|不多于|共)\s*(\d{1,2})\s*[行句]", prompt or "")
    target_lines = int(explicit[0]) if explicit else max_lines
    target_lines = max(4, min(16, target_lines))
    directions = [
        f"起跳切口：从「{topic}」的冷硬实物细节切入｜尺度关系：以静物微光映照时光流转｜发话姿态：平视低语",
        f"起跳切口：从「{topic}」中的人的动作与脚步切入｜尺度关系：空间开合对比夜色与灯火｜发话姿态：行旅独白",
        f"起跳切口：从「{topic}」的声响与留白切入｜尺度关系：远近声景呼应心境｜发话姿态：静默承接",
    ]
    brief = {
        "genre": "gushi",
        "topic": topic,
        "max_lines": target_lines,
        "requirements": [f"五言古风（共{target_lines}句，每句五个汉字）"],
        "examples": [],
        "required_words": [],
        "forbidden_words": [],
        "directions": directions,
        "selected_direction": 0,
        "pattern": None,
        "expansion_mode": "none",
    }
    task_dict = {
        "topic": topic,
        "genre": "gushi",
        "max_lines": target_lines,
        "required_words": [],
        "forbidden_words": [],
        "extra_requirements": (
            f"原题：{prompt}\n体裁：五言古风，共 {target_lines} 句，每句五个汉字。"
            + (f"\n创作偏好：{preference}" if preference else "")
        ),
    }
    return brief, task_dict


def _make_task_for_genre(topic: str, genre: str, max_lines: int, required: list[str], forbidden: list[str], extra: str) -> Task:
    kwargs = {}
    if genre == "wujue":
        kwargs["wujue_pattern"] = "ping_rhyme"
    elif genre == "qijue":
        kwargs["qijue_pattern"] = "ping_rhyme"
    elif genre in ("wulv", "qilv"):
        kwargs["lushi_pattern"] = "ping_rhyme"
    elif genre == "ci":
        kwargs["ci_profile"] = "baixiang_yijiangnan_liyu"
    return Task(topic, genre, max_lines, required, forbidden, extra, **kwargs)


def _evaluate_candidate(poem_dict: dict, *, genre: str, task_obj: Task | None, max_lines: int, style_mode: str, is_gushi: bool) -> dict:
    title = str(poem_dict.get("title") or "").strip()
    lines = [str(x) for x in (poem_dict.get("lines") or [])]
    text = "\n".join(lines)
    if is_gushi:
        hard_issues = _check_gushi(poem_dict, max_lines)
    elif task_obj is not None:
        try:
            hard_issues = check(Poem(title=title or "无题", lines=lines), task_obj)
        except Exception as exc:
            hard_issues = [str(exc)]
    else:
        hard_issues = []

    meter_info = None
    if not is_gushi and task_obj is not None and genre in ("wujue", "qijue", "wulv", "qilv", "ci"):
        try:
            meter_info = final_meter(poem_dict, task_obj)
        except Exception:
            meter_info = None

    if style_mode == "vfse_v2" and genre == "modern":
        diag = _style_vfse_v2_diagnostics(poem_dict)
    elif style_mode in ("rpe_v6", "rpe_v4") and genre == "modern":
        diag = _style_v4_diagnostics(poem_dict)
    else:
        sp = stylometry.profile(text)
        diag = {
            "corpus_available": False,
            "feature_schema": "stylometry-profile",
            "score": _stylometry_fallback_score(sp),
            "line_count": sp["line_count"],
            "stanza_count": sp["stanza_count"],
            "core_motif_span": round(sp["core_motif_span"], 3),
            "core_lexical_focus": round(sp["core_lexical_focus"], 3),
            "anti_slop_penalty": 0.0,
            "anti_slop_flags": [],
        }

    base_style = float(diag.get("score") or 60.0)
    nonempty = [ln.strip() for ln in lines if ln.strip()]
    unique_ratio = len(set(nonempty)) / max(1, len(nonempty))
    length_bonus = 4.0 if len(nonempty) >= 4 else 0.0
    penalty = len(hard_issues) * 14.0 + float(diag.get("anti_slop_penalty") or 0.0) * 20.0
    fitness = round(max(5.0, min(99.5, base_style * 0.78 + unique_ratio * 18.0 + length_bonus - penalty)), 2)

    return {
        "hard_issues": hard_issues,
        "constraints_passed": len(hard_issues) == 0,
        "final_meter": meter_info,
        "style_diagnostics": diag,
        "fitness": fitness,
    }


def _mock_poem_for_slot(prompt: str, genre: str, generation: int, slot: int, operator: str, strategy: str = "") -> dict:
    topic = _extract_topic_phrase(prompt)
    short_topic = re.sub(r"[，。！？；：,.!?;:\s]", "", topic)[:6] or "夜雪归舟"
    anchor_words = ["灯火", "石阶", "铁轨", "风声", "霜影", "旧窗", "江水", "钟声", "茶烟"]

    if genre in ("gushi", "wujue", "wulv"):
        bank = [
            ["寒烟生远渡", "微雪落孤舟", "岸火明还灭", "风声入夜流"],
            ["石径苔痕冷", "疏灯照旧门", "微霜沾客袖", "远水自无言"],
            ["夜气浮霜瓦", "残钟出旧城", "舟轻随浪转", "一灯守天明"],
            ["旧巷雪初晴", "竹影落窗棂", "拾阶听水响", "独行意自平"],
            ["孤屿泊寒沙", "微澜映晚霞", "归人未解缆", "先数岸边花"],
            ["风定江波平", "星垂野渡明", "衣寒知夜重", "舟向故山行"],
        ]
        lines = list(bank[(generation * 3 + slot) % len(bank)])
        if genre in ("gushi", "wulv"):
            extra_pair = bank[(generation + slot + 2) % len(bank)]
            lines = lines + extra_pair
        title_suffix = ["初稿", "交叉", "炼意"][slot % 3]
        return {"title": f"{short_topic}·第{generation}代{title_suffix}", "lines": lines}

    if genre in ("qijue", "qilv"):
        bank = [
            ["江雾初收水色寒", "一舟轻系石桥边", "夜深忽听风吹雪", "隔岸灯花落半湾"],
            ["独向长街踏雪行", "檐前铁马自叮咛", "人间多少未言事", "尽在寒灯半盏明"],
            ["微雪随风入旧巷", "青砖暗记晚来霜", "忽闻何处茶烟起", "便觉今宵夜未长"],
        ]
        lines = list(bank[(generation + slot) % len(bank)])
        if genre == "qilv":
            lines = lines + bank[(generation + slot + 1) % len(bank)]
        return {"title": f"{short_topic}（第{generation}代·{slot + 1}）", "lines": lines}

    if genre == "ci":
        lines = [
            f"{short_topic[:2]}暮色",
            "水冷烟轻舟未渡",
            "石桥风过雨声微",
            "灯火隔岸忽明灭",
            "独看星影落平湖",
        ]
        return {"title": f"忆江南·{short_topic[:4]}（G{generation}）", "lines": lines}

    # Modern poetry: distinct evolving stanzas across generations & operators
    motif = anchor_words[(generation * 2 + slot) % len(anchor_words)]
    op_hint = "交叉聚合" if operator == "crossover" else ("聚核" if "core" in strategy else ("炼句" if "edge" in strategy else "起兴"))
    stanzas = [
        [
            f"在「{topic}」的边缘，一盏未熄的{motif}",
            "把夜色切出一条窄而清晰的河道",
            "脚步落下时，地面还没有决定",
            "要记住重量，还是只留下回响",
            "",
            f"风从{anchor_words[(slot + 3) % len(anchor_words)]}的缝隙穿过",
            "没有人解释为什么门牌号停在冬天",
            "我们只把潮湿的衣领立起来",
            f"在{op_hint}之后，看见灯影比人更早抵达对岸",
        ],
        [
            f"雪压低了屋檐，却抬高了{motif}的亮度",
            f"关于「{topic}」，桌面上只剩半杯微温的水",
            "时间并不是一条向前的线",
            "它更像木纹里打转的年轮",
            "",
            "你伸手去接窗台上的霜",
            "指尖先认出了铁与风的温度",
            "而在所有未说出口的停顿里",
            "整座城市像一只合拢的贝壳，安安静静地呼吸",
        ],
        [
            f"从{motif}开始，万物把声音调低了两格",
            f"「{topic}」不再是一句抽象的提问",
            "它落在茶杯沿上，落在刚停稳的船舷",
            "",
            "先是水面记住了桅杆的倾斜",
            "然后是石阶接住鞋底的薄冰",
            "当远处的钟声终于穿过薄雾",
            "留在原地的人，忽然听见自己呼吸里的光",
        ],
    ]
    lines = stanzas[(generation + slot) % len(stanzas)]
    # Add subtle generation refinement on later generations so evolution shows clear progression
    if generation >= 2:
        lines = list(lines) + ["", f"（第{generation}代{op_hint}收敛：保留核心意象并收束尾音）"]
        # Replace parenthetical note with poetic closing line so it remains a pure poem
        lines[-1] = f"直到微光落定，所有的事物重新拥有了名字"
    return {"title": f"{short_topic}（第{generation}代·{op_hint}）", "lines": lines}


def _live_evolve_candidate(
    *,
    prompt: str,
    task_obj: Task | None,
    genre: str,
    max_lines: int,
    style_prompt: str | None,
    operator: str,
    strategy_key: str,
    strategy_label: str,
    parents: list[dict],
    client,
    is_gushi: bool,
) -> dict:
    use_rpe = style_prompt is not None and genre == "modern"
    if use_rpe:
        system = style_engine_system_prompt(style_prompt)
    else:
        system = SYSTEM + (MODERN_AESTHETIC if genre == "modern" else CLASSICAL_AESTHETIC)

    parent_payload = [
        {
            "id": p["id"],
            "title": p["poem"]["title"],
            "lines": p["poem"]["lines"],
            "fitness": p["fitness"],
            "hard_issues": p["hard_issues"],
            "anti_slop_flags": (p.get("style_diagnostics") or {}).get("anti_slop_flags", []),
        }
        for p in parents
    ]

    if operator == "crossover" and len(parents) >= 2:
        instruction = (
            "执行【精英语义交叉】：吸收父母两稿各自最有张力的意象、句法节奏与核心关系，"
            "去除重复与套话，解决已知硬条件冲突，写出一首统一而完整的全新定稿。"
        )
    else:
        strategy_guide = {
            "forge_single_core": "聚焦唯一主脉与核心矛盾，强化中后段纵向掘进，删去分散装饰比喻。",
            "sculptural_edge": "打磨分行、长短句节奏、音步与停顿，消除散文化句尾。",
            "imagery_deepen": "深化具象物象与动作关联，去除陈词套话与解释性结尾。",
        }.get(strategy_key, "综合提升诗意集中度并修复问题。")
        instruction = f"执行【定向变异 · {strategy_label}】：基于父代诗稿进化出更好的一版。{strategy_guide}"

    payload = {
        "prompt": prompt,
        "genre": genre,
        "max_lines": max_lines,
        "instruction": instruction,
        "parents": parent_payload,
        "required_output": '{"title":"标题","lines":["第一行","第二行"]}',
    }
    if task_obj is not None and not is_gushi:
        payload["task"] = asdict(task_obj)
        fb = metrical_revision_feedback(parents[0]["poem"], task_obj)
        if fb:
            payload["metrical_feedback"] = fb

    settings = {}
    if not getattr(client, "mock", False):
        if genre != "modern" or use_rpe:
            settings["thinking"] = "enabled"
            settings["max_tokens"] = 65536
    resp = client.complete(system, json.dumps(payload, ensure_ascii=False), timeout=90, **settings)
    parsed = Poem.parse(resp["content"], allow_stanza_breaks=(genre == "modern"))
    return {"title": parsed.title, "lines": parsed.lines}


def _live_compose_gushi(prompt: str, max_lines: int, direction: str, client) -> dict:
    system = (
        "你是一位古典诗人。请严格按题目创作一首五言古风（古体诗，非近体律诗），"
        f"共 {max_lines} 句，每句严格五个汉字，偶句自然押韵，读音自然清晰适合朗诵。"
        '只返回合法 JSON：{"title":"标题","lines":["每句五个汉字", ...]}。'
    )
    user = f"题目：{prompt}\n构思方向：{direction}\n共 {max_lines} 句，每句五个汉字。"
    resp = client.complete(system, user, timeout=90, max_tokens=2048, thinking="disabled")
    parsed = Poem.parse(resp["content"], allow_stanza_breaks=False)
    return {"title": parsed.title, "lines": parsed.lines}


def run_ga_poem_matrix(
    prompt: str,
    *,
    genre: str = "modern",
    style_mode: str = "rpe_v6",
    expansion_mode: str = "expand_v1",
    expansion_model: str = "deepseek-reasoner",
    auto_polish: bool = False,
    preference: str = "",
    previous: dict | None = None,
    generations: int = 3,
    population_size: int = 3,
    client=None,
    mock: bool = False,
    progress_cb: Callable[[dict], None] | None = None,
    total_budget_seconds: int = 360,
    total_max_calls: int = 48,
) -> dict:
    """Run a multi-generation GA poem evolution matrix and keep ALL candidates for user selection."""
    if not isinstance(prompt, str) or len(prompt.strip()) < 2:
        raise ValueError("请输入至少 2 个字的创作主题或样题")
    if genre not in ALLOWED_MATRIX_GENRES:
        raise ValueError(f"不支持的体裁：{genre}")
    if style_mode not in ALLOWED_STYLE_MODES:
        raise ValueError(f"不支持的风格引擎：{style_mode}")
    if expansion_mode not in ALLOWED_EXPANSION_MODES:
        raise ValueError(f"不支持的扩写模式：{expansion_mode}")
    if expansion_model not in ALLOWED_EXPANSION_MODELS:
        raise ValueError(f"不支持的扩写模型：{expansion_model}")
    if type(generations) is not int or not 1 <= generations <= 5:
        raise ValueError("generations 须为 1—5 的整数")
    if type(population_size) is not int or not 2 <= population_size <= 6:
        raise ValueError("population_size 须为 2—6 的整数")

    prompt = prompt.strip()
    effective_genre = _infer_genre(prompt, genre)
    is_gushi = effective_genre == "gushi"
    total_candidates = generations * population_size
    matrix_id = "ga-" + uuid4().hex[:12]

    def emit(event: dict) -> None:
        if progress_cb is not None:
            try:
                progress_cb(event)
            except Exception:
                pass

    budgeted = None
    exp_client = None
    if not mock:
        raw_client = client or DeepSeekClient()
        budgeted = BudgetedClient(raw_client, total_budget_seconds, total_max_calls)
        if expansion_model != "default" and not getattr(raw_client, "mock", False) and isinstance(raw_client, DeepSeekClient):
            exp_client = BudgetedClient(DeepSeekClient(model=expansion_model), total_budget_seconds, total_max_calls)
        else:
            exp_client = budgeted

    # Step A: Interpret prompt & build initial directions
    emit({
        "event": "ga_stage",
        "stage": "planning",
        "message": "解析创作要求并构建多向诗核构思...",
        "percent": 2,
    })
    task_obj: Task | None = None
    if is_gushi:
        brief, task_dict = _build_gushi_task(prompt, preference)
        max_lines = brief["max_lines"]
    elif mock:
        topic = _extract_topic_phrase(prompt)
        max_lines = 12 if effective_genre == "modern" else (8 if effective_genre in ("wulv", "qilv") else (5 if effective_genre == "ci" else 4))
        directions = [
            f"起跳切口：由「{topic}」的器物微光切入｜尺度关系：局部细节映照宏大时间｜发话姿态：平视低语",
            f"起跳切口：从「{topic}」中的身体动作与触感切入｜尺度关系：静与动对峙｜发话姿态：内省独白",
            f"起跳切口：从「{topic}」的声音与停顿切入｜尺度关系：远近声景回返｜发话姿态：静默承接",
        ]
        anchors = [
            {"entry_anchor": f"{topic}微物切口", "world_scale": "眼前器物与时间尺度对峙", "stance_and_relation": "平视克制低语", "arc_turn": "由外物收束到内在命名", "avoid": "空泛抒情口号"},
            {"entry_anchor": f"{topic}动作触感", "world_scale": "身体感知与空间开合", "stance_and_relation": "沉静独白", "arc_turn": "从动作延迟转入豁然停驻", "avoid": "流水账叙事"},
            {"entry_anchor": f"{topic}声景留白", "world_scale": "远近声音回响", "stance_and_relation": "静默承接", "arc_turn": "以声停处照亮前文", "avoid": "总结说教"},
        ]
        brief = {
            "genre": effective_genre,
            "topic": topic,
            "max_lines": max_lines,
            "requirements": [f"体裁：{effective_genre}"],
            "examples": [],
            "required_words": [],
            "forbidden_words": [],
            "directions": directions,
            "anchors": anchors,
            "selected_direction": 0,
            "expansion_mode": expansion_mode,
            "expansion_model": expansion_model,
        }
        task_obj = _make_task_for_genre(topic, effective_genre, max_lines, [], [], prompt + ("\n" + preference if preference else ""))
        task_dict = asdict(task_obj)
    else:
        brief, task_obj = interpret_modular(
            prompt,
            genre if genre != "auto" else "auto",
            preference,
            previous,
            budgeted,
            expansion_mode=expansion_mode,
            expansion_client=exp_client,
            use_rpe_stanza_hint=(style_mode in ("rpe_v6", "rpe_v4") and effective_genre == "modern"),
        )
        if task_obj is None:
            raise ValueError(brief.get("unsupported_reason") or "当前暂不支持题目所指定的体裁。")
        effective_genre = task_obj.genre
        max_lines = task_obj.max_lines
        task_dict = asdict(task_obj)

    directions = list(brief.get("directions") or ["原题直出"])
    while len(directions) < population_size:
        idx = len(directions)
        directions.append(f"{directions[idx % len(directions)]}（视角变奏 #{idx + 1}）")

    use_rpe = style_mode in ("rpe_v6", "rpe_v4", "vfse_v2") and effective_genre == "modern"
    active_style_prompt = None
    if use_rpe:
        active_style_prompt = load_vfse_v2_style_prompt() if style_mode == "vfse_v2" else load_optimal_style_prompt()

    emit({
        "event": "ga_brief",
        "matrix_id": matrix_id,
        "brief": brief,
        "generations": generations,
        "population_size": population_size,
        "total_candidates": total_candidates,
    })

    rows: list[dict] = []
    candidates_by_id: dict[str, dict] = {}
    completed = 0

    for gen in range(1, generations + 1):
        gen_candidates: list[dict] = []
        prev_ranked = []
        if gen > 1 and rows:
            prev_ranked = sorted(
                rows[-1]["candidates"],
                key=lambda c: (0 if c["constraints_passed"] else 1, len(c["hard_issues"]), -c["fitness"]),
            )

        for slot in range(population_size):
            cid = f"G{gen}-C{slot + 1}"
            if gen == 1:
                operator = "init"
                operator_label = "初始构思"
                strategy_key = "init"
                parent_ids = []
                direction_text = directions[slot % len(directions)]
            elif slot == 0 and len(prev_ranked) >= 2:
                operator = "crossover"
                operator_label = "精英语义交叉"
                strategy_key = "crossover"
                parent_ids = [prev_ranked[0]["id"], prev_ranked[1]["id"]]
                direction_text = f"交叉融合 {parent_ids[0]} × {parent_ids[1]}"
            else:
                operator = "mutation"
                strategy_key, strategy_cn = MUTATION_STRATEGIES[(gen + slot) % len(MUTATION_STRATEGIES)]
                operator_label = f"定向变异 · {strategy_cn}"
                parent_choice = prev_ranked[slot % len(prev_ranked)]
                parent_ids = [parent_choice["id"]]
                direction_text = f"基于 {parent_choice['id']} 定向变异（{strategy_cn}）"

            # Produce candidate poem
            if mock:
                poem_dict = _mock_poem_for_slot(prompt, effective_genre, gen, slot, operator, strategy_key)
                # Ensure mock Gen 1 has slight variety and Gen 2+ demonstrates realistic progression
                eval_res = _evaluate_candidate(
                    poem_dict,
                    genre=effective_genre,
                    task_obj=task_obj,
                    max_lines=max_lines,
                    style_mode=style_mode,
                    is_gushi=is_gushi,
                )
                # Differentiate fitness deterministically per generation/slot while preserving real issues
                gen_boost = round((gen - 1) * 3.1 + (1.4 if operator == "crossover" else 0.4 * slot), 2)
                eval_res["fitness"] = round(min(99.5, eval_res["fitness"] + gen_boost), 2)
            elif gen == 1:
                if is_gushi:
                    poem_dict = _live_compose_gushi(prompt, max_lines, direction_text, budgeted)
                else:
                    marker = "\n本次构思方向（可以自然调整，不可凌驾原题）："
                    base_extra = task_obj.extra_requirements
                    selected_dir = brief["directions"][brief.get("selected_direction", 0)]
                    slot_extra = base_extra.replace(marker + selected_dir, marker + direction_text, 1) if (marker + selected_dir) in base_extra else (base_extra + "\n" + direction_text)
                    slot_task = replace(task_obj, extra_requirements=slot_extra)
                    run = compose(
                        slot_task,
                        budgeted,
                        max_revisions=1,
                        budget=90,
                        aesthetic=False,
                        generation_thinking="enabled" if (effective_genre != "modern" or use_rpe) else "disabled",
                        style_prompt=active_style_prompt,
                    )
                    poem_dict = run.get("poem") or {"title": f"{brief['topic']}·{cid}", "lines": []}
                eval_res = _evaluate_candidate(
                    poem_dict,
                    genre=effective_genre,
                    task_obj=task_obj,
                    max_lines=max_lines,
                    style_mode=style_mode,
                    is_gushi=is_gushi,
                )
            else:
                parents_objs = [candidates_by_id[pid] for pid in parent_ids]
                poem_dict = _live_evolve_candidate(
                    prompt=prompt,
                    task_obj=task_obj,
                    genre=effective_genre,
                    max_lines=max_lines,
                    style_prompt=active_style_prompt,
                    operator=operator,
                    strategy_key=strategy_key,
                    strategy_label=operator_label,
                    parents=parents_objs,
                    client=budgeted,
                    is_gushi=is_gushi,
                )
                eval_res = _evaluate_candidate(
                    poem_dict,
                    genre=effective_genre,
                    task_obj=task_obj,
                    max_lines=max_lines,
                    style_mode=style_mode,
                    is_gushi=is_gushi,
                )

            parent_avg = (
                sum(candidates_by_id[pid]["fitness"] for pid in parent_ids) / len(parent_ids)
                if parent_ids
                else None
            )
            delta_fitness = round(eval_res["fitness"] - parent_avg, 2) if parent_avg is not None else None

            cand = {
                "id": cid,
                "generation": gen,
                "slot": slot + 1,
                "operator": operator,
                "operator_label": operator_label,
                "strategy": strategy_key,
                "parents": parent_ids,
                "direction": direction_text,
                "poem": poem_dict,
                "hard_issues": eval_res["hard_issues"],
                "constraints_passed": eval_res["constraints_passed"],
                "final_meter": eval_res["final_meter"],
                "style_diagnostics": eval_res["style_diagnostics"],
                "fitness": eval_res["fitness"],
                "delta_fitness": delta_fitness,
            }
            gen_candidates.append(cand)
            candidates_by_id[cid] = cand
            completed += 1
            emit({
                "event": "ga_candidate",
                "matrix_id": matrix_id,
                "generation": gen,
                "total_generations": generations,
                "slot": slot + 1,
                "population_size": population_size,
                "completed_candidates": completed,
                "total_candidates": total_candidates,
                "percent": round(5 + 93 * (completed / total_candidates)),
                "candidate": cand,
                "rows": [*rows, {"generation": gen, "candidates": list(gen_candidates)}],
            })

        rows.append({"generation": gen, "candidates": gen_candidates})

    all_candidates = list(candidates_by_id.values())
    champion = min(
        all_candidates,
        key=lambda c: (0 if c["constraints_passed"] else 1, len(c["hard_issues"]), -c["fitness"], -c["generation"]),
    )

    # Optional independent polish on champion when requested & live
    polished_from = None
    if auto_polish and not mock and not is_gushi and task_obj is not None and budgeted is not None:
        try:
            from .editor import edit_rounds

            emit({
                "event": "ga_stage",
                "stage": "polishing",
                "message": f"对最优候选 {champion['id']} 进行独立审校打磨...",
                "percent": 98,
            })
            ed = edit_rounds(prompt, champion["poem"], task_obj, brief.get("requirements", []), budgeted, style_prompt=active_style_prompt)
            if ed.get("adopted") and ed.get("poem"):
                polished_poem = ed["poem"]
                eval_p = _evaluate_candidate(
                    polished_poem,
                    genre=effective_genre,
                    task_obj=task_obj,
                    max_lines=max_lines,
                    style_mode=style_mode,
                    is_gushi=is_gushi,
                )
                polished_from = champion["id"]
                champion["poem"] = polished_poem
                champion.update(eval_p)
                champion["operator_label"] = champion["operator_label"] + " · 已审校打磨"
        except Exception:
            pass

    emit({
        "event": "ga_completed",
        "matrix_id": matrix_id,
        "recommended_id": champion["id"],
        "total_candidates": len(all_candidates),
        "percent": 100,
    })

    return {
        "matrix_id": matrix_id,
        "status": "awaiting_selection",
        "created_at_utc": _utc_now(),
        "prompt": prompt,
        "genre": effective_genre,
        "style_mode": style_mode,
        "expansion_mode": expansion_mode,
        "expansion_model": expansion_model,
        "auto_polish": auto_polish,
        "mock": bool(mock),
        "generations": generations,
        "population_size": population_size,
        "total_candidates": len(all_candidates),
        "brief": brief,
        "task": task_dict,
        "rows": rows,
        "candidates_by_id": candidates_by_id,
        "recommended_id": champion["id"],
        "recommended_poem": champion["poem"],
        "polished_from": polished_from,
        "runtime_budget": budgeted.summary() if budgeted is not None else None,
    }
