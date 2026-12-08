"""少资料扩充的离线回归；模型回复使用明确的测试替身。"""

import copy

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from conftest import FakeClient
from test_ui import qt_app, window
from distillr.interview import PAIN_POINT_PROMPTS, SUBJECT_AGENDA, compute_coverage, select_questions
from distillr.library import save_library
from distillr.workspace import Workspace
from distillr.workflows import ContributionSession


def test_seed_clues_extraction_and_priority(tmp_path, library, extraction_response):
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
                                  contributor_id=library["contributors"][0]["id"],
                                  history=[], input_kind="text")
    response = copy.deepcopy(extraction_response)
    response["questions"] = []
    response["seed_clues"] = ["你提到化学踩坑，后来具体怎么补上来的？"]
    session = ContributionSession(workspace, state)
    _, questions = session.process(FakeClient(response), text="我高二化学踩过坑，高三才补上来")
    assert questions == response["seed_clues"]
    assert state["interview_control"]["seed_clues"] == []
    assert state["interview_control"]["expansion_enabled"]


def test_subject_gap_radar_progression(library):
    person_id = library["contributors"][0]["id"]
    state = {"contributor_id": person_id, "history": [], "interview_topics": ["study-method"],
             "interview_control": {"expansion_enabled": True}}
    assert compute_coverage(library, person_id)["missing_subjects"] == ["语文", "英语", "物理", "化学", "生物"]
    questions = select_questions(state, library, [], "数学这条已经讲完")
    assert questions == [SUBJECT_AGENDA["语文"]]
    for subject in ["英语", "物理", "化学", "生物"]:
        questions = select_questions(state, library, [], "跳过")
        assert questions == [SUBJECT_AGENDA[subject]]
    assert "物理" in state["interview_control"]["covered_subjects"]


def test_pain_point_chips_injection(window, qt_app, tmp_path, library):
    page = window.contribute_page
    workspace = Workspace(tmp_path / "private")
    path = tmp_path / "library.json"
    save_library(path, library)
    state = workspace.new_session("contribute", library_path=str(path),
                                  contributor_id=library["contributors"][0]["id"], history=[])
    window.contribution = ContributionSession(workspace, state)
    window.workspace = workspace
    point = next(iter(PAIN_POINT_PROMPTS))
    page.pain_point_checks[point].setChecked(True)
    page.queue_pain_points()
    assert state["interview_control"]["queued_pain_points"] == [point]
    assert point in page.material_text.toPlainText()
    assert page.input_kind.currentData() == "interview"


@pytest.mark.parametrize("draft", ["", "我已有一段想分享的经历"])
def test_pain_points_before_start_are_saved_and_used(window, qt_app, draft):
    page = window.contribute_page
    assert window.contribution is None
    page.material_text.setPlainText(draft)
    first, second = list(PAIN_POINT_PROMPTS)[:2]
    queue_button = next(b for b in page.findChildren(QPushButton)
                        if b.text() == "围绕勾选痛点提问")
    page.pain_point_checks[first].setChecked(True)
    queue_button.click()
    queue_button.click()
    page.pain_point_checks[first].setChecked(False)
    page.pain_point_checks[second].setChecked(True)
    queue_button.click()
    expected_text = draft or f"我想聊聊【{first}】的经历："
    assert page.material_text.toPlainText() == expected_text

    page.alias.setText("合成痛点测试贡献者")
    page.start_contribution()
    state = window.contribution.state
    assert state["interview_control"]["expansion_enabled"]
    assert state["interview_control"]["queued_pain_points"] == [first, second]
    assert page.material_text.toPlainText() == expected_text
    saved = window.workspace.load_session(window.workspace.session_path(state["id"]))
    assert saved["interview_control"]["queued_pain_points"] == [first, second]
    assert saved["unsent_text"] == expected_text
    data = window.libraries[page.target_library.currentData()][1]
    assert select_questions(state, data, [], "继续") == [PAIN_POINT_PROMPTS[first]]

    # 已消费的暂存选择不会因创建另一会话而再次入队。
    page.start_contribution()
    assert not window.contribution.state.get("interview_control", {}).get("queued_pain_points")


def test_pain_points_survive_failed_start(window, qt_app, monkeypatch):
    page = window.contribute_page
    monkeypatch.setattr(window, "guarded", lambda action: action())
    point = next(iter(PAIN_POINT_PROMPTS))
    page.pain_point_checks[point].setChecked(True)
    page.queue_pain_points()
    page.alias.clear()
    from distillr.errors import UserError
    with pytest.raises(UserError, match="请先填写贡献者化名"):
        page.start_contribution()
    assert window.contribution is None
    page.alias.setText("合成重试贡献者")
    page.start_contribution()
    assert window.contribution.state["interview_control"]["queued_pain_points"] == [point]


def test_library_coverage_health_bar(window, qt_app, tmp_path, library):
    path = tmp_path / "library.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    page = window.library_page
    page.library_list.setCurrentRow(0)
    assert "主题 1/6" in page.coverage_label.text()
    assert "数学(1)" in page.coverage_label.text()
    assert "物理" in page.coverage_label.text()
    page.fill_gap_btn.click()
    assert window.nav.currentRow() == 1
    assert window.target_library.currentData() == library["library_id"]
    assert window.target_person.currentData() == library["contributors"][0]["id"]
    assert window.topic_checks["study-planning"].isChecked()
    assert window.topic_checks["study-method"].isChecked()  # 仍有学科缺口
    assert window.contribution.state["contributor_id"] == library["contributors"][0]["id"]


def test_seed_clue_formatting_and_subject_pruning(library):
    person_id = library["contributors"][0]["id"]
    state = {
        "contributor_id": person_id,
        "history": [],
        "interview_topics": ["study-method"],
        "interview_control": {
            "expansion_enabled": True,
            "seed_clues": ["数学错题本有一套四等分做法，口述中未展开"],
        },
    }
    # 数学已在 library 中覆盖，陈旧的数学 seed_clue 应被自动清理，直接推进到未覆盖的语文
    questions = select_questions(
        state,
        library,
        [],
        "继续",
        seed_clues=["英语阅读有一套不背单词书、只记原句的做法，口述中未展开"],
    )
    assert questions == ["英语阅读有一套不背单词书、只记原句的做法，当时具体是怎么做的？"]
    assert state["interview_control"]["seed_clues"] == []


def test_interview_new_subject_does_not_overwrite_single_prior_entry(tmp_path, library, extraction_response):
    from distillr.workflows import extract

    physics_resp = copy.deepcopy(extraction_response)
    physics_resp["experiences"][0]["topic"] = "study-method"
    physics_resp["experiences"][0]["subjects"] = ["物理"]
    physics_resp["experiences"][0]["title"] = "物理电磁感应四步建模法"
    physics_resp["experiences"][0]["problem"] = "物理大题不知如何列方程"
    updated, _, _, _ = extract(
        FakeClient(physics_resp),
        library,
        library["contributors"][0]["id"],
        text="物理大题我按四步建模",
        input_kind="interview",
    )
    assert len(updated["experiences"]) == 2
    assert [e["subjects"] for e in updated["experiences"]] == [["数学"], ["物理"]]


def test_exam_skip_phrase_does_not_suppress_model_questions(library):
    person_id = library["contributors"][0]["id"]
    state = {"contributor_id": person_id, "history": [], "interview_control": {"expansion_enabled": True}}
    speech = "我晚自习先写数学和物理，单题卡壳超过4分钟立刻画星号跳过，不会的题先跳过。其实我高二化学也踩过大坑。"
    model_qs = [
        "你在演讲中提到高二化学踩过大坑、高三一轮靠流程表救回来，这套流程表具体怎么用？",
        "英语阅读只记原句的做法，每天具体花几分钟、怎么复习？",
    ]
    chosen = select_questions(state, library, model_qs, speech)
    assert chosen == model_qs
    assert state["interview_control"]["depth"] == 1
