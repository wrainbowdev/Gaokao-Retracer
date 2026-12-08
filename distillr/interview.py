"""高中经验访谈的主题覆盖、去重和本地收尾策略。"""
import re
from difflib import SequenceMatcher
from .library import TOPICS

AGENDA = {
    "study-method": "高中学习中，你有没有一科尝试过有效或无效的方法？可以讲一个具体例子；没有可跳过。",
    "study-planning": "高中不同阶段，你如何安排复习、调整目标或做考后复盘？没有相关经验可跳过。",
    "time-management": "高中作业、复习和休息冲突时，你通常怎样取舍？没有相关经验可跳过。",
    "mindset": "高中考试失利或备考压力大时，你尝试过哪些应对方式？没有相关经验可跳过。",
    "subject-selection": "当时选科时你考虑了什么，有没有值得后来同学参考的取舍？没有相关经验可跳过。",
    "college-application": "高考后填报志愿时，你当时如何比较选择、收集信息？只分享当时经历，没有可跳过。",
}
MAIN_SUBJECTS = ["语文", "数学", "英语"]
SUBJECT_AGENDA = {
    "语文": "语文的阅读、古诗文或作文，你用过什么具体做法或踩过什么坑？没有可跳过。",
    "数学": "数学选填限时、中档题起手或计算检查，你有什么具体做法或避坑经历？没有可跳过。",
    "英语": "英语词汇、阅读或作文，你坚持过什么有效习惯？没有可跳过。",
    "物理": "物理综合题或实验题，你怎样找起手思路、避免卡壳？没有可跳过。",
    "化学": "化学方程式、工艺流程或计算，你怎样归类和取舍？没有可跳过。",
    "生物": "生物概念和大题表述，你怎样抓重点、纠错？没有可跳过。",
    "政治": "政治主观题和时政材料，你怎样整理框架？没有可跳过。",
    "历史": "历史时间轴、史料题或论述题，你有什么做法或避坑体会？没有可跳过。",
    "地理": "地理推导或综合题踩点，你怎样找到答题切入点？没有可跳过。",
}
STAGE_AGENDA = {
    "一轮复习": "高三一轮复习时，你怎样平衡学校进度和自己的薄弱模块？没有可跳过。",
    "二轮与模考冲刺": "高三二轮和模考阶段，你怎样复盘试卷、调整考场时间？没有可跳过。",
}
PAIN_POINT_PROMPTS = {
    "选填总粗心": "选填题怎样区分粗心和知识不熟？你具体如何检查？",
    "中档题没思路": "中档题卡住时，你怎样总结第一步的思路？",
    "错题本流于形式": "你怎样精简错题记录、安排重做，避免只抄题？",
    "英语单词背了忘": "你怎样安排单词复习，防止背了又忘？",
    "晚自习作业写不完": "晚自习作业写不完时，你怎样排序和决定休息时间？",
    "一轮跟不上老师": "一轮复习跟不上时，你怎样补薄弱模块？",
    "理综/选科时间不够": "考试时间不够时，你怎样决定跳题和回头检查？",
    "模考暴跌心态崩": "模考失利后，你做了哪些具体调整？",
    "白天上课犯困": "白天犯困时，你怎样安排休息和重点课程？",
    "偏科急救": "弱势科目最关键的一两个止损动作是什么？",
}


def compute_coverage(data: dict, contributor_id: str) -> dict:
    person = next((c for c in data.get("contributors", []) if c.get("id") == contributor_id), {})
    declared = [s.strip() for s in person.get("subjects", []) if isinstance(s, str) and s.strip()]
    target = list(dict.fromkeys((MAIN_SUBJECTS if declared else []) + declared))
    owned = [e for e in data.get("experiences", []) if e.get("contributor_id") == contributor_id]
    topics = {e.get("topic") for e in owned}
    subjects = {s for e in owned for s in e.get("subjects", []) if s}
    stages = {stage for e in owned for stage in STAGE_AGENDA
              if stage in (e.get("context", {}).get("stage") or "")}
    return {"entry_count": len(owned),
            "reviewed_count": sum(e.get("review", {}).get("status") == "reviewed" for e in owned),
            "target_subjects": target, "covered_subjects": sorted(subjects),
            "missing_subjects": [s for s in target if s in SUBJECT_AGENDA and s not in subjects],
            "covered_topics": sorted(topics & TOPICS.keys()),
            "missing_topics": [t for t in TOPICS if t not in topics],
            "covered_stages": sorted(stages),
            "missing_stages": [s for s in STAGE_AGENDA if s not in stages]}
BACKGROUND = """高中常识背景（用于理解和提问，不当作贡献者经历）：
高中常见高一适应与选科、高二学科学习、高三阶段复习、模考与高考备考；各校进度不同，不能强套统一日程。
上课、自习、作业、订正、考试复盘、午休、走读或住宿共同限制可用时间，课间补觉等个人做法未必有固定时长。
六科选科组合、各科满分和考试类型应按贡献者实际情况理解，不能把一次分数当成稳定能力。
困倦时站立或吃糖只是个人应对，不能替代睡眠，也不能推导为值得推广的有效方法。
信息已能说明背景、做法及适用局限时就足以整理；结果、次数、精确分钟数可未知，不要求每条字段都填满。
本项目只讨论高中学习、备考、选科和当次高考志愿经历；不询问大学生活或高中毕业后方法是否沿用。
贡献者限定范围（如只谈高中）、拒答、不确定和不固定应被接受，不能被当作新的经验事实继续盘问。
"""

def key(question):
    text = re.sub(r"[\W\d_]", "", question)
    for pattern, name in [(r"课间.*(多长|多久|时长|几分钟)", "课间补觉时长"),
                          (r"午睡.*(固定|每天|困了)", "午睡固定性"),
                          (r"(高中之后|毕业后|此后|以后).*(沿用|变化|调整|适用)", "毕业后适用性")]:
        if re.search(pattern, text):
            return name
    return text

def scope_ok(q):
    return not re.search(r"高中之后|毕业后|大学期间|大学生活|此后|以后.*(沿用|适用|变化)|高考后.*(听歌|补觉|睡前)", q)

def _format_clue(clue: str) -> str:
    s = clue.strip()
    s = re.sub(r"[，,、；;：:\s]*(具体内容|具体做法)?(在)?(口述中|资料中|文中|前面|本轮)?(尚未展开|未展开|待补充|未说明|未细说)[。.]?$", "", s)
    if s and not s.endswith(("?", "？", "。")):
        s = s.rstrip("。.，,；;") + "，当时具体是怎么做的？"
    elif s and s.endswith("。") and "跳过" not in s:
        s = s[:-1] + "，当时具体是怎么做的？"
    return s

def _is_asked(q: str, asked: list[str]) -> bool:
    k = key(q)
    return not k or any(k == a or SequenceMatcher(None, k, a).ratio() > .72 for a in asked)

def _strip_exam_skip(text: str) -> str:
    return re.sub(r"(?:单题|卡壳|卡题|不会|难题|做题|考试|先|画星号|标记)[^，。；！？\n]{0,12}跳过", "", text or "")

def select_questions(state, data, questions, text, *, material_priority=False, seed_clues=None):
    control = state.setdefault("interview_control", {})
    control.setdefault("seed_clues", [])
    for clue in seed_clues or []:
        if isinstance(clue, str) and clue.strip():
            formatted = _format_clue(clue)
            if formatted and formatted not in control["seed_clues"]:
                control["seed_clues"].append(formatted)
    rounds = control.get("rounds", 0) + 1
    control["rounds"] = rounds
    covered = set(control.get("covered", []))
    covered.update(e["topic"] for e in data["experiences"] if e["contributor_id"] == state["contributor_id"])
    intent_text = _strip_exam_skip(text)
    if re.search(r"跳过|不清楚|不知道|没有相关经验", intent_text):
        control["skipped"] = list(dict.fromkeys(control.get("skipped", []) + [key(q) for q in state.get("pending_questions", [])]))
    last = control.get("agenda_topic")
    if last and text.strip():
        covered.add(last)  # 包括“没有、跳过、不清楚”，不强求编造经历。
    control["covered"] = sorted(covered)
    last_subject = control.pop("agenda_subject", None)
    if last_subject and text.strip():
        control["covered_subjects"] = list(dict.fromkeys(control.get("covered_subjects", []) + [last_subject]))
    last_stage = control.pop("agenda_stage", None)
    if last_stage and text.strip():
        control["covered_stages"] = list(dict.fromkeys(control.get("covered_stages", []) + [last_stage]))
    selected = state.get("interview_topics", list(TOPICS))
    asked = list(control.get("asked", []))
    if not asked:
        for item in state.get("history", []):
            if item["role"] == "assistant":
                asked.extend(key(q) for q in re.findall(r"(?:^|\n)\d+[.、] (.+)", item["text"]))
    end = bool(re.search(r"结束访谈|不再追问|到此为止|今天就到这|没有要补充", text))

    # 针对材料篇幅与内容复杂度动态调整追问轮数上限与总预算：材料越长、经历越多，追问轮数越多
    owned = [e for e in data.get("experiences", []) if e.get("contributor_id") == state.get("contributor_id")]
    open_q_count = sum(len(e.get("open_questions", [])) for e in owned)
    text_len = len(text.strip()) if text else 0
    history_user_len = sum(len(item.get("text", "")) for item in state.get("history", []) if item.get("role") == "user")
    max_len = max(control.get("max_material_len", 0), text_len, history_user_len)
    control["max_material_len"] = max_len

    if max_len >= 1000 or len(owned) >= 3:
        budget_rounds = 20
    elif max_len >= 400 or len(owned) >= 2:
        budget_rounds = 16
    else:
        budget_rounds = 12
    coverage = compute_coverage(data, state["contributor_id"])
    extended = bool(control.get("expansion_enabled"))
    if extended:
        budget_rounds = max(budget_rounds, 24)

    # 自动清理已被回答或对应学科已沉淀经验的陈旧 seed_clues
    done_subjects = set(coverage["covered_subjects"]) | set(control.get("covered_subjects", []))
    pruned_clues = []
    for clue in control["seed_clues"]:
        if _is_asked(clue, asked):
            continue
        clue_subjs = [s for s in SUBJECT_AGENDA if s in clue]
        if clue_subjs and all(s in done_subjects for s in clue_subjs):
            continue
        pruned_clues.append(clue)
    control["seed_clues"] = pruned_clues

    if end or rounds >= budget_rounds or not selected:
        control.update(finished=True, reason="manual" if end else "budget")
        return []
    if material_priority:
        # 图片正在处理时不插入主题问卷，也不能因普通去重/轮数策略丢掉身份确认。
        material_questions = [q for q in questions if scope_ok(q)][:2]
        if state.get("pending_material") and not material_questions:
            stage = state["pending_material"].get("stage")
            material_questions = ["图片里哪位是你？请说明左侧、右侧或昵称。" if stage == "needs_identity"
                                  else "这批图片尚未整理出经验。请补充图片中的说话者或主要内容；若图片不清楚，可重新导入清晰片段。"]
        if material_questions:
            control.update(finished=False, material_pending=True, asked=asked + [key(q) for q in material_questions])
            return material_questions
        control["material_pending"] = False

    # 依据材料篇幅与条目复杂度动态设定深入追问轮数上限（材料越长，追问轮数越多）
    if max_len >= 1000 or (len(owned) >= 3 and max_len >= 400):
        max_depth = 5
    elif max_len >= 500 or len(owned) >= 2 or open_q_count >= 2:
        max_depth = 4
    elif max_len >= 200:
        max_depth = 3
    else:
        max_depth = 2

    # 长材料或多条目时，每轮允许选取至多 3 个高质量追问
    question_limit = 3 if (max_len >= 200 or len(owned) >= 2 or open_q_count >= 2) else 2
    depth = control.get("depth", 0)
    fresh = []
    if depth < max_depth and control.get("stagnant", 0) < 2 and not re.search(r"跳过|不清楚|不固定|看情况|只讨论|只谈", intent_text):
        for q in questions:
            if re.search(r"(尚未展开|未展开|待补充|未说明)[。.]?$", q.strip()):
                q = _format_clue(q)
            if scope_ok(q) and not _is_asked(q, asked):
                fresh.append(q)
    if fresh:
        chosen = fresh[:question_limit]
        # 若本轮问题尚有余量且存在未展开的半截话线索，顺带追问一条线索，加速少资料扩充
        while extended and control["seed_clues"] and len(chosen) < min(question_limit, 2):
            clue = control["seed_clues"].pop(0)
            if scope_ok(clue) and not _is_asked(clue, asked + [key(q) for q in chosen]):
                chosen.append(clue)
        control["depth"] = depth + 1
        control.pop("agenda_topic", None)
    else:
        chosen = []
        queued = control.get("queued_pain_points", []) if extended else []
        while queued and not chosen:
            point = queued.pop(0)
            if point in PAIN_POINT_PROMPTS and not _is_asked(PAIN_POINT_PROMPTS[point], asked):
                chosen = [PAIN_POINT_PROMPTS[point]]
        if not chosen:
            while control["seed_clues"] and len(chosen) < min(question_limit, 2):
                clue = control["seed_clues"].pop(0)
                if scope_ok(clue) and not _is_asked(clue, asked + [key(q) for q in chosen]):
                    chosen.append(clue)
        if not chosen and extended and "study-method" in selected and coverage["target_subjects"]:
            missing = [s for s in coverage["missing_subjects"]
                       if s not in control.get("covered_subjects", [])]
            if missing:
                control["agenda_subject"] = missing[0]
                chosen = [SUBJECT_AGENDA[missing[0]]]
        if not chosen and extended and coverage["target_subjects"] and "study-planning" in selected:
            missing_stages = [s for s in coverage["missing_stages"]
                              if s not in control.get("covered_stages", [])]
            if missing_stages:
                control["agenda_stage"] = missing_stages[0]
                chosen = [STAGE_AGENDA[missing_stages[0]]]
        if not chosen:
            remaining = [t for t in selected if t not in covered]
            if not remaining:
                control.update(finished=True, reason="covered")
                return []
            topic = remaining[0]
            chosen = [AGENDA[topic]]
            control["agenda_topic"] = topic
        control["depth"] = 0
        control["stagnant"] = 0
    control.update(finished=False, asked=asked + [key(q) for q in chosen])
    return chosen
