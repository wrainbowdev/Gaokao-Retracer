import copy
import json
from PIL import Image
import pytest
from conftest import FakeClient
from test_ui import qt_app, window
from distillr.api import ModelClient, ModelConfig
from distillr.library import add_contributor, new_library, save_library, load_library
from distillr.workspace import Workspace
from distillr.workflows import ContributionSession
from distillr.interview import select_questions


def test_identity_only_answer_replays_original_twenty_images(tmp_path, extraction_response):
    workspace = Workspace(tmp_path / "private")
    library = new_library("恢复图片测试")
    person = add_contributor(library, "测试化名", 2025)
    path = tmp_path / "library.json"
    save_library(path, library)
    image = tmp_path / "screenshot.png"
    Image.new("RGB", (50, 100), "white").save(image)
    state = workspace.new_session("contribute", library_path=str(path), contributor_id=person["id"],
                                  speaker_hint="自动判断", input_kind="text", sources=[])
    client = FakeClient({"summary": "读到了睡眠和做题建议，身份需确认。", "questions": ["你是左侧还是右侧？"],
                         "experiences": [], "material_status": "needs_identity"})
    session = ContributionSession(workspace, state)
    first, questions = session.process(client, images=[image]*20)
    assert questions == ["你是左侧还是右侧？"]
    assert session.state["pending_material"]
    # 从磁盘恢复，模拟重启后只补充身份；不重新选图。
    restored = ContributionSession(workspace, workspace.load_session(workspace.session_path(state["id"])))
    restored.state["input_kind"] = "interview"
    client.response = copy.deepcopy(extraction_response)
    client.response["material_status"] = "processed"
    client.response["questions"] = ["截图中的记录耗时方法，你当时是怎样使用的？"]
    restored.process(client, text="我是右侧，我已毕业，左侧是在读同学。")
    payload = json.loads(client.calls[-1][1])
    assert payload["material_context"]["replaying"]
    assert payload["input_kind"] == "interview"
    assert len(client.calls[-1][2]["images"]) == 20
    assert load_library(path)["experiences"]
    assert not restored.state.get("pending_material")
    assert "截图中的记录耗时" in restored.state["pending_questions"][0]
    assert len(client.calls) == 2  # 用户两次提交各一次，没有额外自动调用。


def test_material_question_has_priority_over_generic_agenda(library):
    state = {"contributor_id": library["contributors"][0]["id"], "history": [],
             "pending_material": {"stage": "needs_identity"},
             "interview_control": {"depth": 2, "stagnant": 2, "asked": []}}
    assert select_questions(state, library, ["图片中右侧是你吗？"], "我已毕业", material_priority=True) == ["图片中右侧是你吗？"]
    assert "agenda_topic" not in state["interview_control"]


def test_legacy_empty_extraction_recovers_images(tmp_path):
    workspace = Workspace(tmp_path / "private")
    data = new_library("旧进度")
    person = add_contributor(data, "测试")
    path = tmp_path / "library.json"
    save_library(path, data)
    image = tmp_path / "old.png"
    Image.new("RGB", (10, 10), "white").save(image)
    state = workspace.new_session("contribute", library_path=str(path), contributor_id=person["id"],
        input_kind="interview", sources=[{"source_id": "source-001", "images": [str(image)]}])
    client = FakeClient({"summary": "仍有疑问", "questions": [], "experiences": []})
    ContributionSession(workspace, state).process(client, text="我是右侧")
    assert client.calls[0][2]["images"] == [image]
    assert state["pending_material"]
    assert state["pending_questions"]


@pytest.mark.parametrize("effort", ["low", "high", "max"])
def test_effort_matches_request(monkeypatch, effort):
    client = ModelClient(ModelConfig("dummy", reasoning_effort=effort))
    captured = {}
    def request(path, payload):
        captured.update(payload)
        return {"choices": [{"message": {"content": '{"ok":true}'}}]}
    monkeypatch.setattr(client, "_request", request)
    client.complete_json("json", "test")
    assert captured["thinking"]["type"] == "enabled"
    assert captured["reasoning_effort"] == effort


def test_default_high_and_user_switch_persist(window):
    assert window.api_thinking.isChecked()
    assert window.api_effort.currentText() == "high"
    window.api_key.setText("dummy")
    window.api_effort.setCurrentText("max")
    window.sync_client()
    assert window.client.config.reasoning_effort == "max"
    assert window.workspace.preferences()["reasoning_effort"] == "max"


def test_next_batch_selects_twenty_unprocessed_fragments(window, tmp_path):
    from PySide6.QtCore import Qt
    window.alias.setText("分批测试")
    window.start_contribution()
    paths = []
    for i in range(40):
        path = tmp_path / f"fragment-{i}.png"
        Image.new("RGB", (2, 2), "white").save(path)
        paths.append(str(path))
    window.contribution.state["materials"] = paths
    window.contribution.state["sources"] = [{"images": paths[:20]}]
    window.refresh_materials()
    window.select_next_materials()
    selected = [window.materials.item(i).data(Qt.ItemDataRole.UserRole) for i in range(40)
                if window.materials.item(i).checkState() == Qt.CheckState.Checked]
    assert selected == paths[20:]
    assert window.client.usage["calls"] == 0
