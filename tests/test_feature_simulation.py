"""连续功能模拟：真实 Qt 控件、工作流和文件；只有模型服务明确使用合成替身。"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from test_ui import qt_app, window
from distillr.app import MainWindow
from distillr.dialogs import ExportDialog, ImageDialog, JsonEditor
from distillr.errors import UserError
from distillr.library import load_library, save_library
from distillr.workspace import CredentialStore, Workspace
from scripts.offline_gateway import TEST_KEY, TEST_MODEL, model_reply


def wait_idle(win, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if win.job is None and win.stack.isEnabled():
            return
        QTest.qWait(10)
    pytest.fail("本地模拟任务未在限时内结束。")


@pytest.fixture
def messages(monkeypatch):
    result = {"warning": [], "info": [], "questions": []}
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: result["warning"].append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: result["info"].append(args[-1]))
    def question(*args):
        result["questions"].append(args[-1])
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", question)
    return result


def simulated_transport(win, monkeypatch):
    requests = []
    def request(path, data=None):
        if path == "/models":
            requests.append({"kind": "models"})
            return {"data": [{"id": TEST_MODEL, "input_modalities": ["text", "image"]}]}
        content = data["messages"][1]["content"]
        images = sum(part["type"] == "image_url" for part in content) if isinstance(content, list) else 0
        user = content[0]["text"] if isinstance(content, list) else content
        payload = json.loads(user)
        requests.append({"kind": "generation", "images": images, "payload": payload})
        response = model_reply(data["messages"][0]["content"], payload, images)
        return {"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(response, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
    monkeypatch.setattr(win.client, "_request", request)
    win.api_key.setText(TEST_KEY)
    win.api_model.setText(TEST_MODEL)
    win.api_address.setText("http://127.0.0.1:1/v1")
    return requests


def confirm_export(dialog):
    """模拟测试者在真实导出对话框里一次确认；不代表真实贡献者审核。"""
    dialog.confirm.setChecked(True)
    dialog.check()
    return int(dialog.result is not None)


def test_text_interview_export_reload_and_multi_library_consult(window, qt_app, tmp_path, monkeypatch, messages, library):
    """导入→提炼→补问→暂停→新窗口恢复→审核导出→多库问答→来源切换。"""
    requests = simulated_transport(window, monkeypatch)
    dummy_key = tmp_path / "dummy-credential.txt"
    dummy_key.write_text(TEST_KEY, encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(dummy_key), ""))
    window.read_key_file()
    window.apply_settings()
    assert TEST_KEY not in (window.workspace.root / "settings.json").read_text(encoding="utf-8")
    window.check_connection()
    wait_idle(window)
    assert "支持图片" in window.connection_note.text()
    assert window.client.usage["calls"] == 0

    window.alias.setText("模拟学长甲")
    window.year.setValue(2025)
    window.subjects.setText("物理，化学，生物")
    window.start_contribution()
    original_session = window.contribution.state["id"]
    text_path = tmp_path / "合成聊天.txt"
    text_path.write_text("我高三数学90/150，按概念和计算归类失分。联系13812345678。RAW_ONLY_NOT_FOR_EXPORT", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(text_path), ""))
    window.import_text()
    assert "13812345678" not in window.material_text.toPlainText()
    window.send_consent.setChecked(True)
    window.process_contribution()
    wait_idle(window)
    assert not messages["warning"]
    draft = load_library(window.contribution.library_path)
    assert len(draft["experiences"]) == 1
    assert draft["experiences"][0]["review"]["status"] == "draft"
    assert window.input_kind.currentData() == "interview"

    window.material_text.setPlainText("执行了两周，计算失分减少了一些。")
    window.send_consent.setChecked(True)
    window.process_contribution()
    wait_idle(window)
    draft = load_library(window.contribution.library_path)
    assert len(draft["experiences"]) == 1
    assert draft["experiences"][0]["observed_outcome"]
    assert draft["experiences"][0]["evidence"][-1]["source_type"] == "interview"
    window.material_text.setPlainText("尚未发送的下一次补充")
    window.input_kind.setCurrentIndex(1)
    window.pause_contribution()
    session_path = window.workspace.session_path(original_session)
    window.close()

    restored = MainWindow(Workspace(window.workspace.root))
    restored.show()
    try:
        assert restored.api_key.text() == ""
        next_requests = simulated_transport(restored, monkeypatch)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(session_path), ""))
        restored.resume_contribution()
        assert restored.contribution.state["id"] == original_session
        assert restored.material_text.toPlainText() == "尚未发送的下一次补充"
        assert restored.input_kind.currentData() == "interview"
        assert not next_requests

        destination = tmp_path / "exported.json"
        monkeypatch.setattr(ExportDialog, "exec", confirm_export)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(destination), ""))
        restored.entries.item(0, 0).setCheckState(Qt.CheckState.Checked)
        restored.export_selected()
        public = load_library(destination)
        assert public["experiences"][0]["review"]["status"] == "reviewed"
        serialized = destination.read_text(encoding="utf-8")
        assert all(value not in serialized for value in ("RAW_ONLY_NOT_FOR_EXPORT", "13812345678", "history", "library_path", TEST_KEY))
        restored.unload_library()
        restored._import_library(destination)

        library["contributors"][0]["alias"] = "模拟学长乙"
        library["experiences"][0]["steps"] = ["先做基础练习，观察数学计算的错误类型"]
        peer = tmp_path / "peer.json"
        save_library(peer, library)
        restored._import_library(peer)
        assert restored.consult_sources.count() == 2
        restored.question.setPlainText("数学怎么提升？")
        restored.send_consult()
        wait_idle(restored)
        assert restored.consult_session["history"][-1]["action"] == "ask"
        restored.question.setPlainText("高三数学90/150，主要计算失分，每天可用半小时。")
        restored.send_consult()
        wait_idle(restored)
        assert restored.consult_session["history"][-1]["action"] == "answer"
        assert "模拟学长甲" in restored.consult_log.toPlainText()

        restored.consult_mode.setCurrentIndex(1)
        restored.question.setPlainText("比较两位学长的数学方法及适用条件。")
        restored.send_consult()
        wait_idle(restored)
        comparison = restored.consult_session["history"][-1]["text"]
        assert "模拟学长甲" in comparison and "模拟学长乙" in comparison
        assert "经验" in comparison or "条目" in comparison
        assert len(next_requests[-1]["payload"]["candidates"]) >= 2

        restored.consult_mode.setCurrentIndex(0)
        chosen = (public["library_id"], public["contributors"][0]["id"])
        for index in range(restored.consult_sources.count()):
            item = restored.consult_sources.item(index)
            item.setCheckState(Qt.CheckState.Checked if tuple(item.data(Qt.ItemDataRole.UserRole)) == chosen else Qt.CheckState.Unchecked)
        restored.question.setPlainText("现在只参考所选学长的数学方法。")
        restored.send_consult()
        wait_idle(restored)
        latest = next_requests[-1]["payload"]
        assert all(c["key"].startswith(public["library_id"]) for c in latest["candidates"])
        assert all("模拟学长乙" not in turn["text"] for turn in latest["history"] if turn["role"] == "assistant")
        assert not messages["warning"]
        assert all(r.get("images", 0) == 0 for r in requests + next_requests)
    finally:
        if restored.job:
            restored.job.wait(5000)
            QApplication.processEvents()
        restored.close()
        restored.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_image_preview_mask_and_import_preserve_original(window, qt_app, tmp_path, monkeypatch, messages):
    from distillr.media import prepare_images
    source = tmp_path / "合成长截图.png"
    Image.new("RGB", (650, 3600), "white").save(source)
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    window.alias.setText("截图模拟甲")
    window.start_contribution()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    window.import_media()
    wait_idle(window)
    assert window.materials.count() == 3
    assert sum(window.materials.item(i).checkState() == Qt.CheckState.Checked for i in range(3)) == 1
    path = Path(window.materials.item(0).data(Qt.ItemDataRole.UserRole))
    dialog = ImageDialog(path, window)
    dialog.show()
    qt_app.processEvents()
    start = dialog.view.mapFromScene(QPointF(70, 70))
    end = dialog.view.mapFromScene(QPointF(170, 170))
    QTest.mousePress(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(dialog.view.viewport(), end)
    QTest.mouseRelease(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert len(dialog.view.rectangles) == 1
    dialog.view.undo()
    assert not dialog.view.rectangles
    QTest.mousePress(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(dialog.view.viewport(), end)
    QTest.mouseRelease(dialog.view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    dialog.save()
    with Image.open(path) as masked:
        assert masked.getpixel((100, 100)) == (0, 0, 0)
        assert masked.getpixel((300, 300)) == (255, 255, 255)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original
    requests = simulated_transport(window, monkeypatch)
    window.speaker.setCurrentText("左侧发言者")
    window.send_consent.setChecked(True)
    window.process_contribution()
    wait_idle(window)
    assert requests[-1]["images"] == 1
    assert all(window.materials.item(i).checkState() == Qt.CheckState.Unchecked for i in range(3))
    assert "✓" in window.materials.item(0).text()
    window.pause_contribution()
    state_path = window.workspace.session_path(window.contribution.state["id"])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(state_path), ""))
    window.resume_contribution()
    assert window.materials.count() == 3 and "✓" in window.materials.item(0).text()
    assert not messages["warning"]


def test_pdf_import_from_sample_is_local_and_preserves_pdf(window, qt_app, monkeypatch, messages):
    source = next((Path(__file__).resolve().parents[1] / "samplematerials").glob("*.pdf"), None)
    if source is None:
        pytest.skip("本地样本不随源码分发；未提供 PDF 时跳过这一项真实素材检查。")
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    window.alias.setText("PDF模拟甲")
    window.start_contribution()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    window.import_media()
    wait_idle(window, 25)
    assert window.materials.count() > 1
    assert window.client.usage["calls"] == 0
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert len(window.contribution.state["materials"]) == window.materials.count()
    assert not messages["warning"]


def test_failed_consult_can_resume_without_automatic_retry(window, qt_app, tmp_path, monkeypatch, messages):
    window.api_key.setText(TEST_KEY)
    calls = []
    def fail(*args):
        calls.append(True)
        raise UserError("离线模拟：模型服务暂时不可用。")
    monkeypatch.setattr(window.client, "_request", fail)
    window.question.setPlainText("数学怎么提升？")
    window.send_consult()
    wait_idle(window)
    assert len(calls) == 1
    assert window.consult_session["pending_message"] == "数学怎么提升？"
    assert window.consult_session["history"] == []
    assert messages["warning"]
    path = window.workspace.session_path(window.consult_session["id"])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    window.resume_consult()
    assert window.question.toPlainText() == "数学怎么提升？"
    assert len(calls) == 1
    requests = simulated_transport(window, monkeypatch)
    window.send_consult()
    wait_idle(window)
    assert window.consult_session["history"][-1]["action"] == "ask"
    assert len(requests) == 1


def test_local_edit_delete_reload_and_reexport(window, qt_app, tmp_path, monkeypatch, messages, library):
    path = tmp_path / "working.json"
    second = copy.deepcopy(library["experiences"][0])
    second["id"] = "experience-002"
    second["title"] = "合成：待删除的方法"
    library["experiences"].append(second)
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    # 模拟外部 agent 修改背景及删除指定条目，并按规范重新保存。
    edited = load_library(path)
    edited["experiences"] = [e for e in edited["experiences"] if e["id"] != "experience-002"]
    edited["contributors"][0]["background"] = "联系电话：13812345678"
    edited["revision"] += 1
    save_library(path, edited)
    window.reload_library()
    assert window.entries.rowCount() == 1
    window.check_privacy()
    assert any("手机号" in info or "联系方式" in info for info in messages["info"])
    window.redact_library()
    cleaned = load_library(path)
    assert "13812345678" not in json.dumps(cleaned, ensure_ascii=False)
    assert cleaned["experiences"][0]["review"]["status"] == "draft"
    destination = tmp_path / "clean-export.json"
    monkeypatch.setattr(ExportDialog, "exec", confirm_export)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(destination), ""))
    window.entries.item(0, 0).setCheckState(Qt.CheckState.Checked)
    window.export_selected()
    public = load_library(destination)
    assert all(e["id"] != "experience-002" for e in public["experiences"])
    assert not messages["warning"]


def test_json_edit_and_delete_commands_save_valid_library(window, tmp_path, monkeypatch, messages, library):
    path = tmp_path / "working.json"
    related = copy.deepcopy(library["experiences"][0])
    related["id"] = "experience-002"
    related["relations"] = [{"type": "complements", "experience_id": "experience-001"}]
    library["experiences"].append(related)
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    def edit(dialog):
        data = copy.deepcopy(dialog.original)
        data["experiences"][0]["title"] = "模拟人工修订后的标题"
        dialog.editor.setPlainText(json.dumps(data, ensure_ascii=False))
        dialog.validate_edit()
        return int(dialog.result is not None)
    monkeypatch.setattr(JsonEditor, "exec", edit)
    window.edit_library()
    edited = load_library(path)
    assert edited["experiences"][0]["title"] == "模拟人工修订后的标题"
    assert edited["experiences"][0]["review"]["status"] == "draft"
    window.entries.item(0, 0).setCheckState(Qt.CheckState.Checked)
    window.delete_selected()
    result = load_library(path)
    assert [e["id"] for e in result["experiences"]] == ["experience-002"]
    assert result["experiences"][0]["relations"] == []
    assert list((window.workspace.root / "backups").glob("*.json"))
    assert any("私有会话" in info for info in messages["info"])
    assert not messages["warning"]


def test_settings_credential_buttons_use_adapter_without_plaintext(window, monkeypatch, messages):
    saved = {}
    monkeypatch.setattr(CredentialStore, "set", lambda key: saved.update(value=key))
    monkeypatch.setattr(CredentialStore, "get", lambda: saved.get("value", ""))
    monkeypatch.setattr(CredentialStore, "delete", lambda: saved.clear())
    window.api_key.setText(TEST_KEY)
    window.remember_key.setChecked(True)
    window.apply_settings()
    assert saved.get("value") == TEST_KEY
    window.api_key.clear()
    window.load_preferences()
    assert window.api_key.text() == TEST_KEY
    assert TEST_KEY not in (window.workspace.root / "settings.json").read_text(encoding="utf-8")
    window.forget_key()
    assert not saved and not window.api_key.text() and not window.client.config.api_key
    assert not messages["warning"]


@pytest.mark.parametrize("question", ["数学怎么提升？", "作业太多怎么办？", "高考志愿如何选择专业？"])
def test_question_modes_skip_and_admissions_boundary(window, qt_app, monkeypatch, messages, question):
    simulated_transport(window, monkeypatch)
    window.question.setPlainText(question)
    window.send_consult()
    wait_idle(window)
    if "志愿" in question:
        assert "学长个人经验" in window.consult_session["history"][-1]["text"]
        assert "自行查询比对" in window.consult_session["history"][-1]["text"]
    else:
        assert window.consult_session["history"][-1]["action"] == "ask"
        window.send_consult(skip=True)
        wait_idle(window)
        text = window.consult_session["history"][-1]["text"]
        assert "没有匹配" in text and "综合建议" in text
        assert window.consult_session["history"][-1]["action"] == "answer"
    assert not messages["warning"]
