import copy
import json

import pytest
from jsonschema import Draft202012Validator

from distillr.errors import UserError
from distillr.library import (LIBRARY_SCHEMA, delete_experience, fingerprint, format_size, library_filename, load_library, load_library_snapshot,
    merge_experiences, merge_libraries, new_library, parse_json, remove_entries, save_library, split_library,
    update_experience, validate, validate_experience)


@pytest.mark.parametrize(("title", "expected"), [
    ("高考经验/分享", "高考经验_分享.json"),
    ("CON.txt", "_CON.txt.json"),
    (" . ", "经验库.json"),
    ("a" * 100, "a" * 80 + ".json"),
])
def test_library_filename(title, expected):
    assert library_filename(title) == expected


def test_schema_itself_is_valid(library):
    Draft202012Validator.check_schema(LIBRARY_SCHEMA)
    validate(library)


@pytest.mark.parametrize("value", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{bad'])
def test_strict_json(value):
    with pytest.raises(UserError):
        parse_json(value)


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(schema_version="2.0"),
    lambda d: d.update(secret="must-not-be-accepted"),
    lambda d: d["experiences"][0].update(contributor_id="missing"),
    lambda d: d["contributors"].append(copy.deepcopy(d["contributors"][0])),
    lambda d: d["experiences"][0]["relations"].append({"type": "supports", "experience_id": "experience-001"}),
    lambda d: d["experiences"][0]["review"].update(reviewed_at=None),
    lambda d: d.update(revision=True),
    lambda d: d.update(updated_at="2026-10-29T12:00:00"),
    lambda d: d.update(updated_at="invalid"),
])
def test_bad_contract_is_rejected(library, mutation):
    mutation(library)
    with pytest.raises(UserError):
        validate(library)


def test_atomic_save_conflict_keeps_other_edit(tmp_path, library):
    path = tmp_path / "library.json"
    save_library(path, library)
    data, expected = load_library_snapshot(path)
    changed = copy.deepcopy(library)
    changed["title"] = "其他人的修改"
    save_library(path, changed)
    data["title"] = "过期修改"
    with pytest.raises(UserError, match="修改"):
        save_library(path, data, expected=expected, check_conflict=True)
    assert load_library(path)["title"] == "其他人的修改"
    assert not list(tmp_path.glob(".distillr-*.tmp"))


def test_delete_removes_relations(library):
    other = copy.deepcopy(library["experiences"][0])
    other["id"] = "experience-002"
    other["relations"] = [{"type": "complements", "experience_id": "experience-001"}]
    library["experiences"].append(other)
    result = remove_entries(library, {"experience-001"})
    assert len(result["experiences"]) == 1
    assert result["experiences"][0]["relations"] == []
    assert result["experiences"][0]["review"]["status"] == "draft"
    assert len(library["experiences"]) == 2


def test_identical_experience_adds_evidence_not_duplicate(library):
    candidate = copy.deepcopy(library["experiences"][0])
    candidate["evidence"][0]["source_id"] = "source-002"
    added, merged = merge_experiences(library, [candidate])
    assert (added, merged) == (0, 1)
    assert len(library["experiences"]) == 1
    assert len(library["experiences"][0]["evidence"]) == 2
    assert library["experiences"][0]["review"]["status"] == "draft"


def test_different_outcome_is_not_overwritten(library):
    candidate = copy.deepcopy(library["experiences"][0])
    candidate["observed_outcome"] = "效果不明显"
    added, merged = merge_experiences(library, [candidate])
    assert (added, merged) == (1, 0)
    assert len(library["experiences"]) == 2


def test_validate_experience(library):
    entry = copy.deepcopy(library["experiences"][0])
    validate_experience(entry, library)

    bad_entry = copy.deepcopy(entry)
    bad_entry["contributor_id"] = "non-existent"
    with pytest.raises(UserError, match="不存在的贡献者"):
        validate_experience(bad_entry, library)

    bad_review = copy.deepcopy(entry)
    bad_review["review"] = {"status": "reviewed", "reviewed_at": None}
    with pytest.raises(UserError, match="审核状态与时间不一致"):
        validate_experience(bad_review)

    bad_relation = copy.deepcopy(entry)
    bad_relation["relations"] = [{"type": "supports", "experience_id": entry["id"]}]
    with pytest.raises(UserError, match="自引用"):
        validate_experience(bad_relation, library)


def test_merge_libraries(library):
    lib1 = copy.deepcopy(library)
    lib1["title"] = "数学经验库"

    lib2 = copy.deepcopy(library)
    lib2["title"] = "理综经验库"
    lib2["library_id"] = "00000000-0000-0000-0000-000000000002"
    lib2["experiences"][0]["title"] = "物理做题策略"
    lib2["experiences"][0]["problem"] = "物理时间不够"

    merged = merge_libraries([lib1, lib2], "高考综合库")
    assert merged["title"] == "高考综合库"
    assert len(merged["contributors"]) == 1  # 同名同届同省合并
    assert len(merged["experiences"]) == 2
    assert {e["title"] for e in merged["experiences"]} == {"合成：分析数学失分", "物理做题策略"}

    # 测试完全相同经验去重
    lib3 = copy.deepcopy(lib1)
    lib3["library_id"] = "00000000-0000-0000-0000-000000000003"
    merged_dedup = merge_libraries([lib1, lib3], "去重库", deduplicate=True)
    assert len(merged_dedup["experiences"]) == 1

    # 测试重置为草稿
    merged_draft = merge_libraries([lib1, lib2], "草稿库", reset_review=True)
    assert all(e["review"]["status"] == "draft" for e in merged_draft["experiences"])

    # 边界情况：少于2个库
    with pytest.raises(UserError, match="至少提供两个"):
        merge_libraries([lib1], "库名")

    with pytest.raises(UserError, match="不能为空"):
        merge_libraries([lib1, lib2], "   ")


def test_split_library(library):
    entry2 = copy.deepcopy(library["experiences"][0])
    entry2["id"] = "experience-002"
    entry2["title"] = "第二条经验"
    entry2["relations"] = [{"type": "supports", "experience_id": "experience-001"}]
    library["experiences"].append(entry2)

    # 仅分离 entry2
    new_lib, updated_source = split_library(library, {"experience-002"}, "分离子库", remove_from_source=True)
    assert new_lib["title"] == "分离子库"
    assert len(new_lib["experiences"]) == 1
    assert new_lib["experiences"][0]["title"] == "第二条经验"
    # 因为 experience-001 没有被分离，所以 entry2 的 relation 应被清理
    assert new_lib["experiences"][0]["relations"] == []
    assert len(new_lib["contributors"]) == 1

    # 源库已移除 entry2
    assert len(updated_source["experiences"]) == 1
    assert updated_source["experiences"][0]["id"] == "experience-001"

    # 空选择校验
    with pytest.raises(UserError, match="至少选择一条"):
        split_library(library, set(), "新库")


def test_format_size(tmp_path):
    assert format_size(None) == "0 B"
    assert format_size(500) == "500 B"
    assert format_size(2048) == "2.0 KB"
    assert format_size(1048576 * 3) == "3.00 MB"

    f = tmp_path / "test.txt"
    f.write_bytes(b"a" * 1500)
    assert format_size(f) == "1.5 KB"


def test_delete_experience(library):
    entry2 = copy.deepcopy(library["experiences"][0])
    entry2["id"] = "experience-002"
    entry2["relations"] = [{"type": "supports", "experience_id": "experience-001"}]
    library["experiences"].append(entry2)

    updated = delete_experience(library, "experience-001")
    assert len(updated["experiences"]) == 1
    assert updated["experiences"][0]["id"] == "experience-002"
    # 关系中对 experience-001 的引用应已被清理
    assert updated["experiences"][0]["relations"] == []

    with pytest.raises(UserError, match="未找到待删除的经验 ID"):
        delete_experience(library, "non-existent-id")


def test_update_experience(library):
    target = copy.deepcopy(library["experiences"][0])
    target["title"] = "更新后的标题"
    target["observed_outcome"] = "更新后的见效观察"
    target["review"] = {"status": "reviewed", "reviewed_at": "2026-10-30T12:00:00+08:00"}

    # 更新条目：自动递增 revision 并重置为 draft
    updated = update_experience(library, target)
    entry = updated["experiences"][0]
    assert entry["title"] == "更新后的标题"
    assert entry["observed_outcome"] == "更新后的见效观察"
    assert entry["revision"] == 2
    assert entry["review"]["status"] == "draft"
    assert entry["review"]["reviewed_at"] is None
    # 证据被安全保留
    assert len(entry["evidence"]) >= 1

    # 不存在的经验 ID 报错
    target["id"] = "experience-999"
    with pytest.raises(UserError, match="未找到待更新的经验 ID"):
        update_experience(library, target)


