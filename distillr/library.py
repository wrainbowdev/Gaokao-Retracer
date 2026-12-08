"""经验库契约、严格解析和可回退的文件保存。"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from .errors import UserError
from .fileio import bounded_read, write_lock

TOPICS = {
    "study-method": "学习方法", "study-planning": "学习规划",
    "time-management": "时间管理", "mindset": "学习心态",
    "subject-selection": "选科", "college-application": "志愿经验",
}
ID = {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 100}
TEXT = {"type": "string", "minLength": 1, "maxLength": 12000}
OPTIONAL_TEXT = {"type": ["string", "null"], "maxLength": 12000}
STRINGS = {"type": "array", "items": TEXT, "maxItems": 80}
TIME = {"type": "string", "format": "date-time"}


def obj(properties: dict) -> dict:
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


CONTRIBUTOR_SCHEMA = obj({
    "id": ID, "alias": TEXT, "province": {"const": "广东"},
    "graduation_year": {"type": ["integer", "null"], "minimum": 1900, "maximum": 2200},
    "subjects": STRINGS, "background": OPTIONAL_TEXT,
})
EVIDENCE_SCHEMA = obj({
    "source_id": ID, "source_type": {"enum": ["text", "chat-text", "chat-image", "interview"]},
    "basis": {"enum": ["first-person", "second-hand", "uncertain"]}, "summary": TEXT,
})
EXPERIENCE_SCHEMA = obj({
    "id": ID, "revision": {"type": "integer", "minimum": 1}, "contributor_id": ID,
    "topic": {"enum": list(TOPICS)}, "subjects": STRINGS, "title": TEXT, "problem": TEXT,
    "context": obj({"stage": OPTIONAL_TEXT, "baseline": OPTIONAL_TEXT,
                    "goal": OPTIONAL_TEXT, "constraints": STRINGS}),
    "steps": {**STRINGS, "minItems": 1}, "rationale": OPTIONAL_TEXT,
    "observed_outcome": OPTIONAL_TEXT, "limitations": STRINGS,
    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA, "minItems": 1, "maxItems": 100},
    "open_questions": STRINGS,
    "relations": {"type": "array", "items": obj({
        "type": {"enum": ["supports", "complements", "conflicts", "supersedes"]},
        "experience_id": ID,
    }), "maxItems": 100},
    "review": obj({"status": {"enum": ["draft", "reviewed"]},
                   "reviewed_at": {"type": ["string", "null"], "format": "date-time"}}),
})
LIBRARY_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Distillr study library 1.0",
    **obj({
        "format": {"const": "distillr-study-library"}, "schema_version": {"const": "1.0"},
        "library_id": {"type": "string", "format": "uuid"},
        "revision": {"type": "integer", "minimum": 1}, "title": TEXT,
        "created_at": TIME, "updated_at": TIME,
        "contributors": {"type": "array", "items": CONTRIBUTOR_SCHEMA, "maxItems": 2000},
        "experiences": {"type": "array", "items": EXPERIENCE_SCHEMA, "maxItems": 20000},
    }),
}
VALIDATOR = Draft202012Validator(LIBRARY_SCHEMA, format_checker=FormatChecker())
EXPERIENCE_VALIDATOR = Draft202012Validator(EXPERIENCE_SCHEMA, format_checker=FormatChecker())


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_library(title: str) -> dict:
    stamp = now()
    return {"format": "distillr-study-library", "schema_version": "1.0",
            "library_id": str(uuid.uuid4()), "revision": 1, "title": title,
            "created_at": stamp, "updated_at": stamp, "contributors": [], "experiences": []}


def library_filename(title: str, library_id: str | None = None) -> str:
    """从库名称生成可在 Windows 使用的文件名。"""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:80].rstrip(" .")
    if not name:
        name = "经验库"
    if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", name, re.I):
        name = "_" + name
    suffix = f"-{library_id}" if library_id else ""
    return f"{name}{suffix}.json"


def format_size(target: Path | int | float | None) -> str:
    """格式化文件或字节大小为易读的存储空间字符串（B / KB / MB）。"""
    if target is None:
        return "0 B"
    if isinstance(target, Path):
        try:
            if not target.exists():
                return "0 B"
            bytes_val = target.stat().st_size
        except OSError:
            return "未知大小"
    else:
        try:
            bytes_val = int(target)
        except (ValueError, TypeError):
            return "0 B"
    if bytes_val < 1024:
        return f"{bytes_val} B"
    elif bytes_val < 1024 * 1024:
        return f"{bytes_val / 1024:.1f} KB"
    else:
        return f"{bytes_val / (1024 * 1024):.2f} MB"


def validate(data: dict) -> None:
    error = next(VALIDATOR.iter_errors(data), None)
    if error:
        where = "/".join(map(str, error.absolute_path)) or "顶层"
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = sorted(set(error.validator_value) - error.instance.keys())
            raise UserError(f"经验库格式错误：{where}缺少字段 {'、'.join(missing)}。请选择完整的经验库 JSON。")
        # jsonschema 的原始错误可能包含整个实例，不能展示其中的私密文本。
        raise UserError(f"经验库格式错误：{where}（{error.validator}）。请按数据规范修改。")
    contributors = [c["id"] for c in data["contributors"]]
    entries = [e["id"] for e in data["experiences"]]
    if len(set(contributors)) != len(contributors) or len(set(entries)) != len(entries):
        raise UserError("经验库存在重复的贡献者或经验 ID。")
    def check_time(value):
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError):
            raise UserError("经验库日期必须是带时区的 ISO 8601 时间。") from None
    for field in ("created_at", "updated_at"):
        check_time(data[field])
    for entry in data["experiences"]:
        if entry["contributor_id"] not in contributors:
            raise UserError(f"经验 {entry['id']} 引用了不存在的贡献者。")
        for relation in entry["relations"]:
            if relation["experience_id"] not in entries or relation["experience_id"] == entry["id"]:
                raise UserError(f"经验 {entry['id']} 存在失效或自引用关系。")
        review = entry["review"]
        if (review["status"] == "reviewed") != (review["reviewed_at"] is not None):
            raise UserError(f"经验 {entry['id']} 的审核状态与时间不一致。")
        if review["reviewed_at"] is not None:
            check_time(review["reviewed_at"])


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise UserError("JSON 含重复字段，未加载该文件。")
        result[key] = value
    return result


def parse_json(text: str):
    def invalid_constant(_):
        raise ValueError("non-standard JSON constant")
    try:
        return json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=invalid_constant)
    except (ValueError, UnicodeError) as exc:
        raise UserError("JSON 无法解析，检查文件是否完整以及是否含非标准数字。") from exc


def read_json(path: Path):
    try:
        return parse_json(bounded_read(path, 50 * 1024 * 1024,
                                     "文件超过 50 MB，请拆分为多个经验库。").decode("utf-8-sig"))
    except (OSError, UnicodeError) as exc:
        raise UserError("无法读取本地文件，请检查文件位置、权限和 UTF-8 编码。") from exc


def load_library_snapshot(path: Path) -> tuple[dict, str]:
    try:
        raw = bounded_read(path, 50 * 1024 * 1024, "文件超过 50 MB，请拆分为多个经验库。")
        data = parse_json(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError):
        raise UserError("无法读取经验库，请检查文件位置、权限和 UTF-8 编码。") from None
    if isinstance(data, dict) and data.get("mode") in {"contribute", "consult"} and "history" in data:
        raise UserError("所选文件是会话进度，不是经验库。请在经验库页面查看库文件位置，再选择该 JSON。")
    validate(data)
    return data, hashlib.sha256(raw).hexdigest()


def load_library(path: Path) -> dict:
    return load_library_snapshot(path)[0]


def fingerprint(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def atomic_json(path: Path, data, *, expected: str | None = None, check_conflict=False) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with write_lock(path):
        return _atomic_json_locked(path, data, expected=expected, check_conflict=check_conflict)


def _atomic_json_locked(path, data, *, expected, check_conflict):
    if check_conflict and fingerprint(path) != expected:
        raise UserError("文件已被其他操作修改，请重新加载后再保存。本次未覆盖原文件。")
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary = None
    retain_temporary = False
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".distillr-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if check_conflict and fingerprint(path) != expected:
            retain_temporary = True
            raise UserError(f"保存期间文件发生变化，请重新加载。本次未覆盖原文件。待保存内容保留在：{temporary}")
        os.replace(temporary, path)
        return fingerprint(path)
    except OSError as exc:
        raise UserError("保存失败，原有文件保持不变。请检查磁盘空间与权限。") from exc
    finally:
        if temporary and temporary.exists() and not retain_temporary:
            temporary.unlink()


def save_library(path: Path, data: dict, *, expected=None, check_conflict=False) -> str:
    validate(data)
    return atomic_json(path, data, expected=expected, check_conflict=check_conflict)


def touch(data: dict) -> None:
    data["revision"] += 1
    data["updated_at"] = now()


def next_id(prefix: str, items: list[dict]) -> str:
    used = {item["id"] for item in items}
    number = 1
    while f"{prefix}-{number:03d}" in used:
        number += 1
    return f"{prefix}-{number:03d}"


def add_contributor(data: dict, alias: str, year=None, subjects=None) -> dict:
    contributor = {"id": next_id("contributor", data["contributors"]), "alias": alias.strip(),
                   "province": "广东", "graduation_year": year,
                   "subjects": subjects or [], "background": None}
    data["contributors"].append(contributor)
    validate(data)
    return contributor


def merge_experiences(data: dict, candidates: list[dict]) -> tuple[int, int]:
    """仅合并语义内容完全相同的经验；相似和矛盾经历留待审核。"""
    def identity(entry):
        fields = ["contributor_id", "topic", "subjects", "problem", "context", "steps",
                  "rationale", "observed_outcome", "limitations", "open_questions", "relations"]
        return json.dumps({k: entry[k] for k in fields}, sort_keys=True, ensure_ascii=False)
    known = {identity(entry): entry for entry in data["experiences"]}
    added = merged = 0
    modified = False
    for candidate in candidates:
        candidate = copy.deepcopy(candidate)
        key = identity(candidate)
        if key in known:
            entry = known[key]
            changed = False
            for evidence in candidate["evidence"]:
                if evidence not in entry["evidence"]:
                    entry["evidence"].append(evidence)
                    changed = True
            if changed:
                modified = True
                entry["revision"] += 1
                entry["review"] = {"status": "draft", "reviewed_at": None}
            merged += 1
        else:
            candidate["id"] = next_id("experience", data["experiences"])
            data["experiences"].append(candidate)
            known[key] = candidate
            added += 1
    if added or modified:
        touch(data)
    validate(data)
    return added, merged


def remove_entries(data: dict, ids: set[str]) -> dict:
    result = copy.deepcopy(data)
    result["experiences"] = [entry for entry in result["experiences"] if entry["id"] not in ids]
    for entry in result["experiences"]:
        relations = [r for r in entry["relations"] if r["experience_id"] not in ids]
        if relations != entry["relations"]:
            entry["relations"] = relations
            entry["revision"] += 1
            entry["review"] = {"status": "draft", "reviewed_at": None}
    touch(result)
    validate(result)
    return result


def delete_experience(data: dict, experience_id: str) -> dict:
    """从经验库中删除单条经验，清理关联引用并严格校验。"""
    if not any(e["id"] == experience_id for e in data.get("experiences", [])):
        raise UserError(f"未找到待删除的经验 ID：{experience_id}")
    return remove_entries(data, {experience_id})


def update_experience(data: dict, updated_entry: dict, *, preserve_evidence: bool = True) -> dict:
    """更新经验库中的单条经验，校验字段与引用合法性，自动递增版本号并重置为草稿状态。"""
    entry_id = updated_entry.get("id")
    if not entry_id:
        raise UserError("待更新经验缺少 ID。")
    result = copy.deepcopy(data)
    target_idx = None
    for idx, e in enumerate(result.get("experiences", [])):
        if e["id"] == entry_id:
            target_idx = idx
            break
    if target_idx is None:
        raise UserError(f"未找到待更新的经验 ID：{entry_id}")

    old_entry = result["experiences"][target_idx]
    entry_copy = copy.deepcopy(updated_entry)
    entry_copy["revision"] = old_entry.get("revision", 1) + 1
    entry_copy["review"] = {"status": "draft", "reviewed_at": None}

    if preserve_evidence and "evidence" in old_entry:
        existing_ev_sigs = {
            (ev.get("source_id"), ev.get("source_type"), ev.get("basis"), ev.get("summary"))
            for ev in old_entry.get("evidence", [])
        }
        merged_evidence = copy.deepcopy(old_entry.get("evidence", []))
        for ev in entry_copy.get("evidence", []):
            sig = (ev.get("source_id"), ev.get("source_type"), ev.get("basis"), ev.get("summary"))
            if sig not in existing_ev_sigs:
                merged_evidence.append(ev)
                existing_ev_sigs.add(sig)
        entry_copy["evidence"] = merged_evidence

    validate_experience(entry_copy, library_data=result)
    result["experiences"][target_idx] = entry_copy
    touch(result)
    validate(result)
    return result


def validate_experience(entry: dict, library_data: dict | None = None) -> None:
    """严格校验单条经验结构，并可检查其对经验库贡献者与关系的引用合法性。"""
    error = next(EXPERIENCE_VALIDATOR.iter_errors(entry), None)
    if error:
        where = "/".join(map(str, error.absolute_path)) or "顶层"
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = sorted(set(error.validator_value) - error.instance.keys())
            raise UserError(f"经验格式错误：{where}缺少字段 {'、'.join(missing)}。")
        raise UserError(f"经验格式错误：{where}（{error.validator}）。请按数据规范修改。")
    review = entry.get("review", {})
    if (review.get("status") == "reviewed") != (review.get("reviewed_at") is not None):
        raise UserError(f"经验 {entry.get('id', '')} 的审核状态与时间不一致。")
    if review.get("reviewed_at") is not None:
        try:
            parsed = datetime.fromisoformat(review["reviewed_at"])
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError):
            raise UserError("经验审核日期必须是带时区的 ISO 8601 时间。") from None
    if library_data is not None:
        contributors = {c["id"] for c in library_data.get("contributors", [])}
        if contributors and entry.get("contributor_id") not in contributors:
            raise UserError(f"经验引用了不存在的贡献者 ID：{entry.get('contributor_id')}。")
        entries = {e["id"] for e in library_data.get("experiences", []) if e["id"] != entry.get("id")}
        for relation in entry.get("relations", []):
            if relation.get("experience_id") not in entries or relation.get("experience_id") == entry.get("id"):
                raise UserError(f"经验关联了不存在或自引用的经验 ID：{relation.get('experience_id')}。")


def merge_libraries(
    libraries: list[dict],
    new_title: str,
    *,
    deduplicate: bool = True,
    merge_contributors: bool = True,
    reset_review: bool = False,
) -> dict:
    """合并多个经验库，支持贡献者合并、内容去重、关系重映射和审核状态设置。"""
    if not libraries or len(libraries) < 2:
        raise UserError("请至少提供两个经验库以进行合并。")
    title = new_title.strip()
    if not title:
        raise UserError("新经验库名称不能为空。")

    result = new_library(title)

    # 1. 贡献者映射与合并
    contrib_map: dict[tuple[int, str], str] = {}
    known_contribs: dict[tuple[str, int | None, str], dict] = {}

    for lib_idx, lib in enumerate(libraries):
        for c in lib.get("contributors", []):
            c_copy = copy.deepcopy(c)
            key = (c_copy["alias"].strip(), c_copy.get("graduation_year"), c_copy.get("province", "广东"))
            if merge_contributors and key in known_contribs:
                existing = known_contribs[key]
                existing_subjects = set(existing.get("subjects", []))
                for s in c_copy.get("subjects", []):
                    if s not in existing_subjects:
                        existing["subjects"].append(s)
                if not existing.get("background") and c_copy.get("background"):
                    existing["background"] = c_copy["background"]
                contrib_map[(lib_idx, c["id"])] = existing["id"]
            else:
                new_cid = next_id("contributor", result["contributors"])
                c_copy["id"] = new_cid
                result["contributors"].append(c_copy)
                if merge_contributors:
                    known_contribs[key] = c_copy
                contrib_map[(lib_idx, c["id"])] = new_cid

    # 2. 经验映射与去重
    def identity(entry):
        fields = ["contributor_id", "topic", "subjects", "problem", "context", "steps",
                  "rationale", "observed_outcome", "limitations", "open_questions"]
        return json.dumps({k: entry[k] for k in fields}, sort_keys=True, ensure_ascii=False)

    known_entries: dict[str, dict] = {}
    exp_map: dict[tuple[int, str], str] = {}
    raw_candidates: list[tuple[int, dict]] = []

    for lib_idx, lib in enumerate(libraries):
        for exp in lib.get("experiences", []):
            exp_copy = copy.deepcopy(exp)
            old_cid = exp_copy["contributor_id"]
            exp_copy["contributor_id"] = contrib_map.get((lib_idx, old_cid), old_cid)
            raw_candidates.append((lib_idx, exp_copy))

    for lib_idx, candidate in raw_candidates:
        candidate = copy.deepcopy(candidate)
        old_id = candidate["id"]
        if deduplicate:
            key = identity(candidate)
            if key in known_entries:
                existing = known_entries[key]
                for evidence in candidate.get("evidence", []):
                    if evidence not in existing["evidence"]:
                        existing["evidence"].append(evidence)
                exp_map[(lib_idx, old_id)] = existing["id"]
                continue

        new_eid = next_id("experience", result["experiences"])
        candidate["id"] = new_eid
        candidate["revision"] = 1
        if reset_review:
            candidate["review"] = {"status": "draft", "reviewed_at": None}
        result["experiences"].append(candidate)
        exp_map[(lib_idx, old_id)] = new_eid
        if deduplicate:
            known_entries[identity(candidate)] = candidate

    # 3. 关联关系重映射与清理
    valid_eids = {e["id"] for e in result["experiences"]}
    for entry in result["experiences"]:
        entry["relations"] = []
    for lib_idx, exp in raw_candidates:
        new_eid = exp_map.get((lib_idx, exp["id"]))
        if not new_eid:
            continue
        entry = next((e for e in result["experiences"] if e["id"] == new_eid), None)
        if not entry:
            continue
        valid_relations = entry["relations"]
        for rel in exp.get("relations", []):
            mapped_target = exp_map.get((lib_idx, rel["experience_id"]))
            if mapped_target and mapped_target in valid_eids and mapped_target != new_eid:
                rel_dict = {"type": rel["type"], "experience_id": mapped_target}
                if rel_dict not in valid_relations:
                    valid_relations.append(rel_dict)
        entry["relations"] = valid_relations

    touch(result)
    validate(result)
    return result


def split_library(
    source: dict,
    experience_ids: set[str],
    new_title: str,
    *,
    remove_from_source: bool = False,
) -> tuple[dict, dict]:
    """从源经验库中分离指定经验为新经验库，并可选择是否从源库移除。"""
    if not experience_ids:
        raise UserError("请至少选择一条经验进行分离。")
    title = new_title.strip()
    if not title:
        raise UserError("新经验库名称不能为空。")

    new_lib = new_library(title)

    selected_entries = [copy.deepcopy(e) for e in source.get("experiences", []) if e["id"] in experience_ids]
    if not selected_entries:
        raise UserError("在源经验库中未找到所选经验条目。")

    referenced_contrib_ids = {e["contributor_id"] for e in selected_entries}
    new_lib["contributors"] = [copy.deepcopy(c) for c in source.get("contributors", []) if c["id"] in referenced_contrib_ids]

    selected_id_set = {e["id"] for e in selected_entries}
    for e in selected_entries:
        e["relations"] = [r for r in e.get("relations", []) if r["experience_id"] in selected_id_set]
        e["revision"] = 1
    new_lib["experiences"] = selected_entries

    touch(new_lib)
    validate(new_lib)

    updated_source = remove_entries(source, experience_ids) if remove_from_source else copy.deepcopy(source)
    return new_lib, updated_source

