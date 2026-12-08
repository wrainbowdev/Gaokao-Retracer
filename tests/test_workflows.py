import copy
import json

import pytest

from conftest import FakeClient
from distillr.errors import UserError
from distillr.library import load_library, save_library
from distillr.workflows import BOUNDARY, ContributionSession, consult, extract
from distillr.workspace import Workspace


def test_ask_keeps_history_available(library):
    client = FakeClient({"action": "ask", "intro": "先确认失分类型。", "topic": "study-method",
                         "questions": ["主要在哪些环节失分？"], "sections": []})
    history = [{"role": "user", "text": "高三数学90分，满分150。"}]
    text, metadata = consult(client, [library], history, "数学怎么提升？")
    sent = json.loads(client.calls[0][1])
    assert "90分" in sent["history"][0]["text"]
    assert metadata["action"] == "ask"
    assert "失分" in text
    assert len(client.calls) == 1


def test_sources_are_added_from_loaded_records(library):
    key = library["library_id"] + "/experience-001"
    client = FakeClient({"action": "answer", "intro": "先分析失分。", "topic": "study-method",
                         "questions": [], "sections": [{"text": "分类记录。", "source_ids": [key]}]})
    answer, metadata = consult(client, [library], [], "数学丢分怎么分析？")
    assert key in answer
    assert "测试同学甲" in answer
    assert "> **经验库引用**：" in answer
    assert "Markdown" in client.calls[0][0]
    assert metadata["sources"][0]["revision"] == library["revision"]


def test_invented_citation_is_rejected(library):
    client = FakeClient({"action": "answer", "intro": "建议", "questions": [],
                         "sections": [{"text": "无效来源", "source_ids": ["made-up"]}]})
    with pytest.raises(UserError, match="来源"):
        consult(client, [library], [], "数学")


def test_admissions_has_mandatory_boundary():
    client = FakeClient({"action": "answer", "intro": "先理清偏好。", "topic": "college-application",
                         "questions": [], "sections": [{"text": "列出选择因素。", "source_ids": []}]})
    answer, _ = consult(client, [], [], "志愿怎么选专业？")
    assert BOUNDARY in answer
    assert "没有匹配" in answer
    assert "综合建议" in answer


def test_extraction_is_draft_and_does_not_mutate_input(library, extraction_response):
    client = FakeClient(extraction_response)
    before = copy.deepcopy(library)
    result, questions, summary, _ = extract(client, library, library["contributors"][0]["id"], text="合成文字")
    assert library == before
    assert result["experiences"][-1]["review"]["status"] == "draft"
    assert questions and summary
    assert len(client.calls) == 1


def test_bad_extraction_does_not_partially_save(library, extraction_response):
    bad = copy.deepcopy(extraction_response["experiences"][0])
    bad["topic"] = "invalid"
    extraction_response["experiences"].append(bad)
    before = copy.deepcopy(library)
    with pytest.raises(UserError):
        extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="合成文字")
    assert library == before


def test_followup_can_complete_existing_draft(library, extraction_response):
    library["experiences"][0]["review"] = {"status": "draft", "reviewed_at": None}
    entry = extraction_response["experiences"][0]
    entry.update(existing_id="experience-001", change_kind="supplement", observed_outcome="更清楚耗时分布")
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="补充测试")
    assert len(result["experiences"]) == 1
    assert result["experiences"][0]["observed_outcome"] == "更清楚耗时分布"
    assert len(result["experiences"][0]["evidence"]) == 2
    assert result["experiences"][0]["context"]["baseline"] == "90/150"


def test_partial_supplement_preserves_old_fields(library, extraction_response):
    extraction_response["experiences"] = [{"existing_id": "experience-001", "basis": "first-person",
        "evidence_summary": "合成的补充证据。", "context": {"goal": "新目标"}, "extra": "忽略"}]
    old = copy.deepcopy(library["experiences"][0])
    result, *_ = extract(FakeClient(extraction_response), library, old["contributor_id"], text="补充")
    entry = result["experiences"][0]
    assert entry["steps"] == old["steps"]
    assert entry["context"]["baseline"] == old["context"]["baseline"]
    assert entry["context"]["goal"] == "新目标"
    assert entry["review"]["status"] == "draft"


def test_supplement_null_problem_preserves_existing(library, extraction_response):
    entry = extraction_response["experiences"][0]
    entry.update(existing_id="experience-001", change_kind="supplement", problem=None)
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="补充")
    assert result["experiences"][0]["problem"] == library["experiences"][0]["problem"]


def test_invalid_model_response_is_saved_without_changing_library(tmp_path, library, extraction_response):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
        contributor_id=library["contributors"][0]["id"], sources=[])
    extraction_response["experiences"][0]["problem"] = ["类型错误"]
    with pytest.raises(UserError, match="模型回复已保存在私有工作区"):
        ContributionSession(workspace, state).process(FakeClient(extraction_response), text="补充")
    assert load_library(path) == library
    saved = list((workspace.root / "sessions").glob("*-rejected-*.json"))
    assert len(saved) == 1
    assert json.loads(saved[0].read_text(encoding="utf-8"))["response"] == extraction_response


def test_new_entry_with_null_problem_marks_uncertainty(library, extraction_response):
    extraction_response["experiences"][0]["problem"] = None
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="补充")
    entry = result["experiences"][-1]
    assert entry["problem"] == "具体问题未说明；相关经验：合成：记录作业耗时"
    assert "该经验针对的具体问题未说明。" in entry["open_questions"]


def test_new_entry_requires_supported_core_fields(library, extraction_response):
    del extraction_response["experiences"][0]["steps"]
    before = copy.deepcopy(library)
    with pytest.raises(UserError, match="steps"):
        extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="补充")
    assert library == before


def test_session_resume_and_repeat_import_cost_zero(tmp_path, library, extraction_response):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
        contributor_id=library["contributors"][0]["id"], speaker_hint="自述", sources=[], pending_questions=[])
    session = ContributionSession(workspace, state)
    client = FakeClient(extraction_response)
    session.process(client, text="独立的合成访谈材料")
    restored = ContributionSession(workspace, workspace.load_session(workspace.session_path(state["id"])))
    assert restored.state["pending_questions"] == extraction_response["questions"]
    assert restored.state["history"]
    with pytest.raises(UserError, match="已处理"):
        restored.process(client, text="独立的合成访谈材料")
    assert len(client.calls) == 1


def test_paid_result_survives_concurrent_file_change(tmp_path, library, extraction_response):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
        contributor_id=library["contributors"][0]["id"], speaker_hint="自述", sources=[])
    class ConcurrentClient(FakeClient):
        def complete_json(self, *args, **kwargs):
            changed = copy.deepcopy(library)
            changed["title"] = "并发修改"
            save_library(path, changed)
            return super().complete_json(*args, **kwargs)
    with pytest.raises(UserError, match="无需再次调用"):
        ContributionSession(workspace, state).process(ConcurrentClient(extraction_response), text="测试")
    assert load_library(path)["title"] == "并发修改"
    assert (workspace.root / "sessions" / f"{state['id']}-pending.json").exists()


def test_preferences_and_sessions_reject_secret_fields(tmp_path):
    workspace = Workspace(tmp_path)
    with pytest.raises(UserError):
        workspace.save_preferences({"api_key": "not-a-real-key"})
    with pytest.raises(UserError):
        workspace.new_session("consult", api_key="not-a-real-key")


def test_session_filename_and_legacy_progress(tmp_path):
    workspace = Workspace(tmp_path)
    session = workspace.new_session("contribute", filename_title="高考/经验库", sources=[])
    path = workspace.session_path(session["id"])
    assert path.name.startswith("高考_经验库-")
    assert path.name.endswith(session["id"] + ".json")
    session["history"].append({"role": "user", "text": "保存"})
    workspace.save_session(session)
    assert len(list((tmp_path / "sessions").glob("*.json"))) == 1
    assert workspace.load_session(path)["history"] == session["history"]
    legacy = workspace.new_session("consult")
    old_path = workspace.session_path(legacy["id"])
    legacy_path = tmp_path / "sessions" / (legacy["id"] + ".json")
    old_path.rename(legacy_path)
    workspace.save_session(workspace.load_session(legacy_path))
    assert workspace.session_path(legacy["id"]) == legacy_path


def test_same_interview_answer_for_different_questions_is_not_duplicate(tmp_path, library):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
        contributor_id=library["contributors"][0]["id"], speaker_hint="本人访谈", input_kind="interview",
        pending_questions=["这个方法是否曾经无效？"], sources=[])
    session = ContributionSession(workspace, state)
    client = FakeClient({"summary": "已记录回答。", "questions": ["是否还试过其他方法？"], "experiences": []})
    session.process(client, text="没有")
    client.response["questions"] = ["还想补充什么？"]
    session.process(client, text="没有")
    assert len(client.calls) == 2
    assert len(session.state["history"]) == 4


def test_explicit_interview_confirmation_resolves_old_attribution(library, extraction_response):
    from distillr.privacy import export_library
    old = library["experiences"][0]
    old["evidence"][0]["basis"] = "uncertain"
    old["open_questions"] = ["[归属] 这是你的经历吗？"]
    raw = extraction_response["experiences"][0]
    raw.update(existing_id=old["id"], change_kind="correction", resolved_attribution=True)
    result, *_ = extract(FakeClient(extraction_response), library, old["contributor_id"],
        text="确认，截图中这个经历是我本人的。", input_kind="interview")
    assert all(e["basis"] == "first-person" for e in result["experiences"][0]["evidence"])
    assert result["experiences"][0]["review"]["status"] == "draft"
    assert export_library(result, {old["id"]}, confirmed=True)


def test_ordinary_supplement_cannot_clear_old_attribution(library, extraction_response):
    from distillr.privacy import export_library
    old = library["experiences"][0]
    old["evidence"][0]["basis"] = "uncertain"
    raw = extraction_response["experiences"][0]
    raw.update(existing_id=old["id"], change_kind="supplement")
    result, *_ = extract(FakeClient(extraction_response), library, old["contributor_id"], text="补充一个细节")
    with pytest.raises(UserError, match="归属"):
        export_library(result, {old["id"]}, confirmed=True)


def test_material_cannot_self_confirm_speaker(library, extraction_response):
    raw = extraction_response["experiences"][0]
    raw.update(existing_id="experience-001", resolved_attribution=True)
    library["experiences"][0]["evidence"][0]["basis"] = "uncertain"
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="普通导入资料")
    assert result["experiences"][0]["evidence"][0]["basis"] == "uncertain"


def test_long_text_limit_prevents_request(library, extraction_response):
    client = FakeClient(extraction_response)
    with pytest.raises(UserError, match="12000"):
        extract(client, library, library["contributors"][0]["id"], text="字" * 12001)
    assert not client.calls


def test_credential_probe_does_not_use_real_service(monkeypatch):
    from distillr.workspace import CredentialStore
    values = {}
    services = []
    class DummyBackend:
        def set_password(self, service, user, password):
            services.append(service)
            values[(service, user)] = password
        def get_password(self, service, user):
            return values.get((service, user))
        def delete_password(self, service, user):
            del values[(service, user)]
    monkeypatch.setattr(CredentialStore, "_backend", lambda: DummyBackend())
    report = CredentialStore.probe()
    assert report["success"] and report["real_key_used"] is False
    assert all(service.startswith("Distillr-simulation-") for service in services)
    assert not values


@pytest.mark.parametrize("change", ["deleted", "revised", "excluded"])
def test_old_consult_answer_is_not_reused_after_source_changes(library, change):
    key = library["library_id"] + "/experience-001"
    history = [{"role": "user", "text": "高三，数学90/150。"},
               {"role": "assistant", "text": "必须移除的旧经验内容", "sources": [{"key": key, "revision": 1}]}]
    people = None
    if change == "deleted":
        library["experiences"] = []
    elif change == "revised":
        library["revision"] += 1
    else:
        people = set()
    response = {"action": "answer", "intro": "按当前资料给建议。", "questions": [],
                "sections": [{"text": "先观察失分类型。", "source_ids": []}]}
    client = FakeClient(response)
    consult(client, [library], history, "数学学习继续怎么安排？", contributors=people)
    sent = json.loads(client.calls[0][1])
    assert all("旧经验" not in item["text"] for item in sent["history"])
    assert any("90/150" in item["text"] for item in sent["history"])



def test_extraction_top_level_deleted_ids(library, extraction_response):
    extraction_response["deleted_ids"] = ["experience-001"]
    extraction_response["experiences"] = []
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="删除第一条经验")
    assert len(result["experiences"]) == 0


def test_extraction_item_change_kind_delete(library, extraction_response):
    extraction_response["experiences"] = [{"existing_id": "experience-001", "change_kind": "delete"}]
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="删除第一条经验")
    assert len(result["experiences"]) == 0


def test_extraction_invalid_delete_id_rejected(library, extraction_response):
    extraction_response["deleted_ids"] = ["experience-999"]
    with pytest.raises(UserError, match="待删除经验 ID 无效"):
        extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="删除")


def test_followup_change_kind_update(library, extraction_response):
    entry = extraction_response["experiences"][0]
    entry.update(existing_id="experience-001", change_kind="update", observed_outcome="更新见效显著")
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="更新测试")
    assert len(result["experiences"]) == 1
    assert result["experiences"][0]["observed_outcome"] == "更新见效显著"
    assert result["experiences"][0]["revision"] == 2


def test_followup_uses_id_instead_of_existing_id(library, extraction_response):
    entry = extraction_response["experiences"][0]
    entry.pop("existing_id", None)
    entry["id"] = "experience-001"
    entry["change_kind"] = "update"
    entry["steps"] = ["新补充的步骤一", "新补充的步骤二"]
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"], text="追问回答")
    # 必须更新已有经验，严禁作为新条目追加
    assert len(result["experiences"]) == 1
    assert result["experiences"][0]["id"] == "experience-001"
    assert result["experiences"][0]["steps"] == ["新补充的步骤一", "新补充的步骤二"]
    assert result["experiences"][0]["revision"] == 2


def test_followup_heuristic_match_single_prior_in_interview(library, extraction_response):
    entry = extraction_response["experiences"][0]
    entry.pop("existing_id", None)
    entry.pop("id", None)
    entry["topic"] = library["experiences"][0]["topic"]
    entry["steps"] = ["单条启发式匹配更新的步骤"]
    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"],
                         text="回答助教追问：具体步骤是...", input_kind="interview")
    # 即使模型漏传 existing_id，也应精准对齐已有条目，避免产生重复经验
    assert len(result["experiences"]) == 1
    assert result["experiences"][0]["id"] == "experience-001"
    assert result["experiences"][0]["steps"] == ["单条启发式匹配更新的步骤"]
    assert result["experiences"][0]["revision"] == 2


def test_followup_heuristic_match_by_title(library, extraction_response):
    entry2 = copy.deepcopy(library["experiences"][0])
    entry2["id"] = "experience-002"
    entry2["title"] = "第二条完全不同的经验标题"
    entry2["topic"] = "time-management"
    library["experiences"].append(entry2)

    entry = extraction_response["experiences"][0]
    entry.pop("existing_id", None)
    entry.pop("id", None)
    entry["title"] = library["experiences"][0]["title"]
    entry["steps"] = ["按标题匹配更新的步骤"]

    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"],
                         text="回答追问", input_kind="interview")
    # 总条目数保持 2 条，不会新增第 3 条
    assert len(result["experiences"]) == 2
    assert result["experiences"][0]["id"] == "experience-001"
    assert result["experiences"][0]["steps"] == ["按标题匹配更新的步骤"]
    assert result["experiences"][0]["revision"] == 2



def test_update_with_nested_evidence_or_omitted_basis_summary(library, extraction_response):
    # 模拟真实大模型返回更新经验时提供嵌套 evidence 数组且未提供顶层 basis / evidence_summary 的情况
    entry = extraction_response["experiences"][0]
    entry["existing_id"] = "experience-001"
    entry["change_kind"] = "supplement"
    entry.pop("basis", None)
    entry.pop("evidence_summary", None)
    entry["evidence"] = [
        {"source_id": "source-001", "source_type": "interview", "basis": "first-person", "summary": "旧证据"},
        {"source_id": "source-002", "source_type": "interview", "basis": "first-person", "summary": "访谈补充新证据"}
    ]
    result, questions, summary, source_id = extract(
        FakeClient(extraction_response), library, library["contributors"][0]["id"],
        text="补充新步骤与证据", input_kind="interview"
    )
    assert len(result["experiences"]) == 1
    updated = result["experiences"][0]
    assert updated["id"] == "experience-001"
    assert updated["revision"] == 2
    # 验证新证据已合并且未重复旧证据
    summaries = [e["summary"] for e in updated["evidence"]]
    assert "访谈补充新证据" in summaries


@pytest.mark.parametrize("change", ["supplement", "update", "correction"])
@pytest.mark.parametrize("nested_basis", [None, "missing", "second-hand", "uncertain", "first-person"])
def test_update_missing_attribution_never_assumes_first_person(library, extraction_response, change, nested_basis):
    old = library["experiences"][0]
    old["evidence"][0]["basis"] = "uncertain"
    original_evidence = copy.deepcopy(old["evidence"])
    entry = extraction_response["experiences"][0]
    entry["existing_id"] = old["id"]
    entry["change_kind"] = change
    entry.pop("basis")
    entry.pop("evidence_summary")
    # 缺失 basis 时，即使模型同时声称已确认归属，也不能提升证据可信度。
    entry["resolved_attribution"] = nested_basis in {None, "missing"}
    if nested_basis is not None:
        evidence = {"source_id": "source-nested", "source_type": "interview", "summary": "合成的本轮补充"}
        if nested_basis != "missing":
            evidence["basis"] = nested_basis
        entry["evidence"] = [evidence]

    result, *_ = extract(FakeClient(extraction_response), library, library["contributors"][0]["id"],
                         text="转述他人的补充做法，尚未确认归属", input_kind="interview")

    updated = result["experiences"][0]
    assert len(result["experiences"]) == 1
    assert updated["revision"] == old["revision"] + 1
    assert updated["evidence"][:len(original_evidence)] == original_evidence
    added = updated["evidence"][len(original_evidence):]
    assert added
    expected_basis = "uncertain" if nested_basis in {None, "missing"} else nested_basis
    assert all(ev["basis"] == expected_basis for ev in added)
    assert old["evidence"] == original_evidence


def test_consult_explicit_reference_details(library):
    key = library["library_id"] + "/experience-001"
    client = FakeClient({"action": "answer", "intro": "导语：分析问题。", "topic": "study-method",
                         "questions": [], "sections": [{"text": "## 一、方法核心\n具体内容。", "source_ids": [key]}]})
    answer, metadata = consult(client, [library], [], "数学题怎么分析？")
    assert "📚 本次回答引用的经验条目详情" in answer
    assert f"《{library['experiences'][0]['title']}》" in answer
    assert library["experiences"][0]["problem"] in answer
    assert f"distillr-jump://{library['library_id']}/experience-001" in answer

