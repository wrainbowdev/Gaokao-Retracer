import copy
import json
from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QFileDialog, QMessageBox
from conftest import FakeClient
from test_ui import qt_app, window
from distillr.diagnostics import Diagnostics
from distillr.interview import select_questions, key
from distillr.library import load_library, save_library, TOPICS
from distillr.media import transform_images
from distillr.api import ModelClient, ModelConfig
from distillr.workflows import extract


def test_invalid_optional_attribution_flag_keeps_entire_response(library, extraction_response, tmp_path):
    raw = extraction_response["experiences"][0]
    raw["resolved_attribution"] = True  # 新条目错误携带此标志，正是原来整轮报错的条件。
    client = FakeClient(extraction_response)
    client.diagnostics = Diagnostics(tmp_path)
    result, _, _, _ = extract(client, library, library["contributors"][0]["id"], text="合成的本人回答", input_kind="interview")
    assert len(result["experiences"]) == 2
    record = json.loads(client.diagnostics.text())
    assert record["code"] == "attribution_flag_ignored" and record["existing"] is False
    assert "合成的本人回答" not in client.diagnostics.text()


def test_diagnostic_export_excludes_arbitrary_values(tmp_path):
    log = Diagnostics(tmp_path)
    log.event("model_response", code="sk-secret-123456789012345", prompt_tokens=12,
              api_key="sensitive", text="private content", error_type="private content")
    out = tmp_path / "export.jsonl"
    log.export(out)
    data = out.read_text(encoding="utf-8")
    assert "sensitive" not in data and "private content" not in data and "sk-secret" not in data
    assert json.loads(data)["prompt_tokens"] == 12


def test_interview_deduplicates_and_respects_high_school_scope(library):
    state = {"contributor_id": library["contributors"][0]["id"], "history": [],
             "interview_control": {"asked": [key("课间补觉大概能睡多久？")]}}
    questions = select_questions(state, library, ["课间补觉一般能睡多久？", "高中之后是否还沿用？"], "不固定，看情况")
    assert questions and all("补觉" not in q and "高中之后" not in q for q in questions)
    assert state["interview_control"]["agenda_topic"] == "study-planning"


def test_interview_covers_missing_topics_and_finishes(library):
    state = {"contributor_id": library["contributors"][0]["id"], "history": []}
    seen = set()
    for _ in range(10):
        questions = select_questions(state, library, [], "没有相关经验，跳过")
        if not questions:
            break
        topic = state["interview_control"]["agenda_topic"]
        assert topic not in seen
        seen.add(topic)
    assert seen == set(TOPICS) - {"study-method"}
    assert state["interview_control"]["finished"]


def test_interview_has_local_round_budget_and_manual_end(library):
    for text, rounds in [("结束访谈", 0), ("补充回答", 11)]:
        state = {"contributor_id": library["contributors"][0]["id"], "interview_control": {"rounds": rounds}}
        assert not select_questions(state, library, ["新的问题？"], text)
        assert state["interview_control"]["finished"]


def test_long_material_interview_scales_depth_and_question_count(library):
    # 短材料（< 250字）：仅允许2轮追问，每轮至多2题
    short_state = {"contributor_id": library["contributors"][0]["id"], "history": []}
    q1 = select_questions(short_state, library, ["草稿纸具体怎么折？", "卡片具体如何记录？", "错题何时重做？"], "短输入经验分享")
    assert len(q1) == 2  # 短输入截取2个问题
    assert short_state["interview_control"]["depth"] == 1
    q2 = select_questions(short_state, library, ["晚自习时间如何分配？", "考试跳题原则是什么？"], "短回答")
    assert len(q2) == 2
    assert short_state["interview_control"]["depth"] == 2
    q3 = select_questions(short_state, library, ["遇到不会的题问老师吗？"], "再次简答")
    # depth达到2上限，不再继续追问，而是切入AGENDA未覆盖主题
    assert short_state["interview_control"]["depth"] == 0
    assert short_state["interview_control"]["agenda_topic"] == "study-planning"

    # 长材料（>= 500字）：支持多达4轮深入追问，且每轮可提3个问题
    long_text = "我高三时数学成绩一直在90分出头徘徊，主要失分在选填后两题和大题算不下去。" * 20  # > 700字
    long_state = {"contributor_id": library["contributors"][0]["id"], "history": []}
    lq1 = select_questions(long_state, library, ["草稿纸四等分如何定位步骤？", "起手卡片包含哪些专题？", "复盘时间如何固定？", "选填限时多少分钟？"], long_text)
    assert len(lq1) == 3  # 长材料单轮支持3题
    assert long_state["interview_control"]["depth"] == 1

    lq2 = select_questions(long_state, library, ["动量守恒模型如何拆解？", "平衡常数计算卡在哪里？", "错题隔几天二刷？"], "简短补充答复1")
    assert len(lq2) == 3
    assert long_state["interview_control"]["depth"] == 2

    lq3 = select_questions(long_state, library, ["熄灯后没写完的作业第二天何时补？", "大课间闭目如何避免睡过头？"], "简短补充答复2")
    assert len(lq3) == 2
    assert long_state["interview_control"]["depth"] == 3  # 成功突破了原有的2轮限制！

    lq4 = select_questions(long_state, library, ["二模失利后允许自己难过多久？"], "简短补充答复3")
    assert len(lq4) == 1
    assert long_state["interview_control"]["depth"] == 4  # 深入到第4轮追问！


def test_batch_crop_and_mask_leave_originals_unchanged(tmp_path):
    sources = []
    for i, size in enumerate([(100, 200), (200, 400)]):
        path = tmp_path / f"image-{i}.png"
        Image.new("RGB", size, "red").save(path)
        sources.append(path)
    before = [p.read_bytes() for p in sources]
    result = transform_images(sources, tmp_path / "output", crop=(.1, 0, 0, 0), rectangles=[(.2, .1, .4, .3)])
    for source, destination in zip(sources, result):
        with Image.open(source) as original, Image.open(destination) as changed:
            assert changed.width == round(original.width * .9)
            assert changed.getpixel((round(original.width*.2), round(original.height*.2))) == (255, 255, 255)
    assert before == [p.read_bytes() for p in sources]


def test_twenty_images_are_sent_in_one_request(tmp_path, monkeypatch):
    path = tmp_path / "image.png"
    Image.new("RGB", (4, 4), "white").save(path)
    client = ModelClient(ModelConfig("dummy"))
    requests = []
    def request(path, data):
        requests.append(data)
        return {"choices": [{"message": {"content": '{"ok":true}'}}]}
    monkeypatch.setattr(client, "_request", request)
    assert client.complete_json("json", "test", images=[path]*20) == {"ok": True}
    assert len(requests) == 1 and len(requests[0]["messages"][1]["content"]) == 21


def test_library_and_contributor_rename_keep_ids(window):
    window.alias.setText("原化名")
    window.library_title.setText("自定的经验库")
    window.start_contribution()
    before = load_library(window.contribution.library_path)
    window.alias.setText("新化名")
    window.library_title.setText("重命名的经验库")
    window.rename_contribution()
    after = load_library(window.contribution.library_path)
    assert after["title"] == "重命名的经验库"
    assert after["contributors"][0]["alias"] == "新化名"
    assert after["contributors"][0]["id"] == before["contributors"][0]["id"]
    assert after["library_id"] == before["library_id"]


def test_help_and_list_selection_actions(window, library, tmp_path, qt_app):
    path = tmp_path / "library.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    for index in range(4):
        page = window.stack.widget(index)
        assert any(b.text() == "?" for b in page.findChildren(QPushButton))
    window.nav.setCurrentRow(2)
    for name, checked in [("全选", Qt.CheckState.Checked), ("取消全选", Qt.CheckState.Unchecked)]:
        action = next(b for b in window.stack.currentWidget().findChildren(QPushButton) if b.text() == name)
        action.click()
        assert window.entries.item(0, 0).checkState() == checked


def test_finish_saves_unsent_answer_without_api(window):
    window.alias.setText("模拟访谈")
    window.start_contribution()
    window.material_text.setPlainText("尚未发送的回答")
    window.finish_interview()
    state = window.workspace.load_session(window.workspace.session_path(window.contribution.state["id"]))
    assert state["unsent_text"] == "尚未发送的回答"
    assert state["interview_control"]["finished"]
    assert window.client.usage["calls"] == 0


def test_batch_dialog_integration_only_replaces_checked_images(window, tmp_path, monkeypatch):
    from distillr.dialogs import BatchImageDialog
    window.alias.setText("模拟裁切")
    window.start_contribution()
    paths = []
    for i in range(2):
        path = tmp_path / f"original-{i}.png"
        Image.new("RGB", (100, 200), "red").save(path)
        paths.append(path)
    original = paths[0].read_bytes()
    window.contribution.state["materials"] = list(map(str, paths))
    window.refresh_materials()
    window.materials.item(0).setCheckState(Qt.CheckState.Checked)
    def accept(dialog):
        dialog.margins[0].setValue(10)
        dialog.apply()
        return 1
    monkeypatch.setattr(BatchImageDialog, "exec", accept)
    window.batch_images()
    current = window.contribution.state["materials"]
    assert current[0] != str(paths[0]) and current[1] == str(paths[1])
    assert paths[0].read_bytes() == original
    with Image.open(current[0]) as changed:
        assert changed.width == 90
    assert not window.send_consent.isChecked()


def test_about_export_produces_valid_diagnostic_lines(window, tmp_path, monkeypatch):
    destination = tmp_path / "diagnostics.jsonl"
    window.diagnostics.event("model_response", prompt_tokens=12)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(destination), ""))
    window.export_logs()
    assert json.loads(destination.read_text(encoding="utf-8"))["prompt_tokens"] == 12


def test_skip_round_persists_mode_and_does_not_generate(window):
    window.alias.setText("模拟跳过")
    window.start_contribution()
    window.skip_interview()
    state = window.workspace.load_session(window.workspace.session_path(window.contribution.state["id"]))
    assert state["pending_questions"]
    assert state["input_kind"] == state["material_mode"] == "interview"
    assert window.client.usage["calls"] == 0
