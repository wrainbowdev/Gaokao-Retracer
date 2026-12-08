"""保守的本地隐私线索检查；无法替代人工审核。"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass

from .errors import UserError
from .library import now, touch, validate

PATTERNS = {
    "API 密钥": re.compile(r"(?i)(?<![a-z0-9_-])sk-[a-z0-9_-]{12,}(?![a-z0-9_-])"),
    "手机号": re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)"),
    "邮箱": re.compile(r"[\w.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    "证件号码": re.compile(r"(?<!\d)\d{17}[\dXx](?!\w)"),
    "联系方式": re.compile(r"(?i)(?:微信号?|wechat|QQ|电话|手机|身份证)\s*[:：]\s*[^\s，。；;]{4,}"),
    "本地路径": re.compile(r"(?:[a-zA-Z]:[\\/]|\\\\)[^\n\r\"<>|]{2,}"),
}
CONTEXT_PATTERNS = {
    # “练习中学习”“实践中学到”等是动词短语，不应当作学校名称。
    "学校或班级线索": re.compile(r"(?:[\u4e00-\u9fff]{2,12}(?:中学(?![习到会得着])|附中)|高[一二三123][（(]?\d{1,2}[)）]?班)"),
    "姓名线索": re.compile(r"(?:姓名|真名|我叫)\s*[:：]?\s*[\u4e00-\u9fff]{2,4}"),
}


@dataclass(frozen=True)
class Finding:
    location: str
    kind: str


def redact(text: str) -> str:
    for kind, pattern in PATTERNS.items():
        text = pattern.sub(f"[{kind}已遮盖]", text)
    return text


def scan(value, location="", *, private_values=()) -> list[Finding]:
    findings = []
    if isinstance(value, dict):
        for key, item in value.items():
            findings.extend(scan(item, f"{location}/{key}", private_values=private_values))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            findings.extend(scan(item, f"{location}/{index}", private_values=private_values))
    elif isinstance(value, str):
        for kind, pattern in {**PATTERNS, **CONTEXT_PATTERNS}.items():
            if pattern.search(value):
                findings.append(Finding(location, kind))
        for token in private_values:
            if token and len(token) >= 2 and token in value:
                findings.append(Finding(location, "用户指定的私密内容"))
    return findings


def redact_object(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [redact_object(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_object(item) for key, item in value.items()}
    return value


def describe_finding(data: dict, finding: Finding) -> str:
    """仅在本地审核界面展示定位与片段，不写入诊断日志。"""
    parts = finding.location.strip("/").split("/")
    value = data
    for part in parts:
        value = value[int(part)] if isinstance(value, list) else value[part]
    where = finding.location
    if len(parts) >= 3 and parts[0] == "experiences":
        entry = data["experiences"][int(parts[1])]
        where = f"经验 {entry['id']}《{entry['title']}》"
        if len(parts) == 4 and parts[2] == "steps":
            where += f"，第 {int(parts[3]) + 1} 个步骤"
        else:
            where += "，字段 " + "/".join(parts[2:])
    pattern = {**PATTERNS, **CONTEXT_PATTERNS}.get(finding.kind)
    match = pattern.search(value) if pattern and isinstance(value, str) else None
    snippet = f"；命中片段：{match.group(0)}" if match else ""
    return f"{finding.kind}：{where}{snippet}"


def export_library(data: dict, selected: set[str], *, confirmed=False, private_values=()) -> dict:
    validate(data)
    if not confirmed:
        raise UserError("请先查看本批摘要和待确认项，并确认本批提炼内容。")
    result = copy.deepcopy(data)
    result["experiences"] = [e for e in result["experiences"] if e["id"] in selected]
    if not result["experiences"]:
        raise UserError("请至少选择一条经验。")
    if {e["id"] for e in result["experiences"]} != selected:
        raise UserError("选择内容已变化，请重新打开导出摘要。")
    # 自动检查发现的线索不经覆盖开关放行；修订后重新审核。
    for entry in result["experiences"]:
        if any(item["basis"] == "uncertain" for item in entry["evidence"]):
            raise UserError(f"{entry['id']} 的资料归属尚未确认，请先补充或取消选择。")
        if any(q.startswith(("[归属]", "[隐私]", "[事实]")) for q in entry["open_questions"]):
            raise UserError(f"{entry['id']} 有关键待确认项，请先处理或取消选择。")
        entry["relations"] = [r for r in entry["relations"] if r["experience_id"] in selected]
        if entry["review"]["status"] != "reviewed":
            entry["revision"] += 1
            entry["review"] = {"status": "reviewed", "reviewed_at": now()}
    used = {entry["contributor_id"] for entry in result["experiences"]}
    result["contributors"] = [c for c in result["contributors"] if c["id"] in used]
    if scan(result, private_values=private_values):
        raise UserError("拟导出内容仍有隐私线索，请查看检查结果并修改；本次未生成分发包。")
    touch(result)
    validate(result)
    return result
