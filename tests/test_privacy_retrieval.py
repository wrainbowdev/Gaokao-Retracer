import copy

import pytest

from distillr.errors import UserError
from distillr.library import add_contributor, validate
from distillr.privacy import describe_finding, export_library, redact, scan
from distillr.retrieval import retrieve


def test_redact_direct_identifiers():
    text = "联系13812345678，邮箱sample@example.com，微信号：example123，密钥sk-abcdefghijklmnopqrstuv"
    result = redact(text)
    assert "13812345678" not in result
    assert "sample@example.com" not in result
    assert "example123" not in result
    assert "sk-" not in result
    assert not scan(result)


def test_findings_do_not_repeat_private_values():
    findings = scan({"memo": "电话：13812345678"})
    assert findings
    assert "13812345678" not in repr(findings)


@pytest.mark.parametrize("text", ["在练习中学习并总结方法", "在高中学习时整理错题", "从题目中学习解题方法", "在实践中学到知识", "在练习中学会分析"])
def test_learning_phrases_are_not_school_names(text):
    assert not scan(text)


@pytest.mark.parametrize("text", ["就读示例中学", "来自示例附中", "高三（12）班", "示例中学学生"])
def test_school_and_class_clues_remain_blocked(library, text):
    library["experiences"][0]["steps"] = [text]
    assert scan(text)
    with pytest.raises(UserError, match="隐私"):
        export_library(library, {"experience-001"}, confirmed=True)


def test_finding_identity_survives_selection_reindexing(library):
    entry = copy.deepcopy(library["experiences"][0])
    entry.update(id="experience-009", title="检查定位")
    entry["steps"] = ["普通步骤"] * 5 + ["就读示例中学"]
    library["experiences"].append(entry)
    before = describe_finding(library, scan(library)[0])
    library["experiences"] = [entry]
    after = describe_finding(library, scan(library)[0])
    assert before == after
    assert "experience-009《检查定位》" in after
    assert "第 6 个步骤" in after
    assert "命中片段：就读示例中学" in after


def test_learning_phrase_exports_without_changing_source(library):
    library["experiences"][0]["steps"] = ["在练习中学习并总结方法"]
    before = copy.deepcopy(library)
    result = export_library(library, {"experience-001"}, confirmed=True)
    assert result["experiences"][0]["steps"] == before["experiences"][0]["steps"]
    assert library == before


@pytest.mark.parametrize("confirmed", [False, True])
def test_privacy_blocks_export(library, confirmed):
    library["experiences"][0]["steps"].append("联系13812345678")
    with pytest.raises(UserError):
        export_library(library, {"experience-001"}, confirmed=confirmed)


def test_export_review_and_relation_filtering(library):
    library["experiences"][0]["review"] = {"status": "draft", "reviewed_at": None}
    other = copy.deepcopy(library["experiences"][0])
    other["id"] = "experience-002"
    library["experiences"].append(other)
    library["experiences"][0]["relations"] = [{"type": "complements", "experience_id": "experience-002"}]
    result = export_library(library, {"experience-001"}, confirmed=True)
    validate(result)
    assert result["experiences"][0]["review"]["status"] == "reviewed"
    assert result["experiences"][0]["relations"] == []
    assert library["experiences"][0]["review"]["status"] == "draft"
    assert result["revision"] > library["revision"]


def test_uncertain_attribution_blocks_export(library):
    library["experiences"][0]["evidence"][0]["basis"] = "uncertain"
    with pytest.raises(UserError, match="归属"):
        export_library(library, {"experience-001"}, confirmed=True)


def test_custom_private_terms_block_export(library):
    with pytest.raises(UserError, match="隐私"):
        export_library(library, {"experience-001"}, confirmed=True, private_values=["测试同学甲"])


def test_retrieval_respects_scope_and_review(library):
    person = add_contributor(library, "测试同学乙")
    second = copy.deepcopy(library["experiences"][0])
    second.update(id="experience-002", contributor_id=person["id"])
    library["experiences"].append(second)
    selected = {(library["library_id"], person["id"])}
    results = retrieve([library], "数学丢分", contributors=selected)
    assert len(results) == 1
    assert results[0]["contributor"]["id"] == person["id"]
    second["review"] = {"status": "draft", "reviewed_at": None}
    assert retrieve([library], "数学丢分", contributors=selected) == []
    assert retrieve([library], "数学", contributors=set()) == []


def test_same_library_is_not_counted_twice(library):
    assert len(retrieve([library, library], "数学")) == 1


def test_deleted_entry_is_not_retrieved(library):
    assert retrieve([library], "数学")
    library["experiences"].clear()
    assert not retrieve([library], "数学")
