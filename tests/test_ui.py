"""真实 Qt 控件的离线交互检查，不调用模型，不替代人工操作验收。"""

import copy
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox, QPushButton
from PySide6.QtTest import QTest

from distillr.app import MainWindow, load_system_fonts, transcript


def test_export_dialog_identifies_selected_entry(qt_app, library):
    from PySide6.QtWidgets import QPlainTextEdit
    from distillr.dialogs import ExportDialog
    entry = copy.deepcopy(library["experiences"][0])
    entry.update(id="experience-009", title="定位检查")
    entry["steps"] = ["普通步骤"] * 5 + ["就读示例中学"]
    library["experiences"].append(entry)
    dialog = ExportDialog(library, {entry["id"]})
    issues = dialog.findChildren(QPlainTextEdit)[0].toPlainText()
    assert "experience-009《定位检查》" in issues
    assert "第 6 个步骤" in issues
    assert "命中片段：就读示例中学" in issues
    dialog.close()


def test_transcript_renders_markdown_without_loading_images(qt_app):
    from PySide6.QtWidgets import QTextBrowser
    view = QTextBrowser()
    transcript(view, "assistant", "## 标题\n\n**重点**\n\n> **经验库引用**：[来源]\n\n![图](file:///missing.png)\n\n<script>危险</script>")
    rendered = view.toHtml()
    assert "标题" in view.toPlainText()
    assert "font-weight:700" in rendered
    assert "#52689b" in rendered
    assert "<img" not in rendered
    assert "<script>" not in rendered
    transcript(view, "user", "**原样输入**")
    assert "**原样输入**" in view.toPlainText()


def test_message_after_numbered_list_is_not_part_of_list(qt_app):
    from PySide6.QtWidgets import QTextBrowser
    view = QTextBrowser()
    transcript(view, "assistant", "1. 第一个问题\n2. 第二个问题\n3. 第三个问题")
    transcript(view, "user", "我的回答")
    html = view.toHtml()
    assert html.count("<li ") == 3
    assert html.index("</ol>") < html.index("我的回答")


def test_source_details_are_compact_and_accessible(qt_app, monkeypatch):
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QMessageBox, QTextBrowser
    from distillr.app import show_source_details
    view = QTextBrowser()
    transcript(view, "assistant", "建议。\n\n> **经验库引用**：[测试同学｜库/experience-001｜库v2]")
    assert "查看来源详情" in view.toPlainText()
    assert "experience-001" not in view.toPlainText()
    block = view.document().begin()
    href = None
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid() and fragment.charFormat().isAnchor():
                href = fragment.charFormat().anchorHref()
            it += 1
        block = block.next()
    captured = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: captured.append(text))
    assert href
    show_source_details(view, QUrl(href))
    assert "测试同学｜库/experience-001｜库v2" in captured[0]


def test_consult_export_selection_and_markdown(window, qt_app, tmp_path, monkeypatch):
    from distillr.consult_export import ConsultExportDialog
    messages = [
        {"role": "user", "text": "第一问 **原文**"},
        {"role": "assistant", "text": "不选的回答"},
        {"role": "user", "text": "不选的问题"},
        {"role": "assistant", "text": "## 复习步骤\n\n1. 先检查\n\n> **经验库引用**：[测试同学｜库/experience-001｜库v2]"},
    ]
    dialog = ConsultExportDialog(messages, window)
    dialog.show()
    qt_app.processEvents()
    assert not dialog.export_button.isEnabled()
    for title, expected in (("全选", True), ("取消全选", False)):
        next(b for b in dialog.findChildren(QPushButton) if b.text() == title).click()
        assert all(check.isChecked() == expected for check in dialog.checks)
    dialog.checks[0].setChecked(True)
    dialog.checks[3].setChecked(True)
    path = tmp_path / "部分咨询.md"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), "Markdown (*.md)"))
    notices = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: notices.append(args[-1]))
    dialog.export_button.click()
    text = path.read_text(encoding="utf-8")
    assert "不选的" not in text
    assert text.index("我的问题") < text.index("助教回答")
    assert r"第一问 \*\*原文\*\*" in text
    assert "## 复习步骤" in text
    assert "测试同学｜库/experience-001｜库v2" in text
    assert notices and "2 条消息" in notices[0]
    assert messages[0]["text"] == "第一问 **原文**"
    dialog.close()


def test_consult_export_pdf_pagination_and_sources(qt_app, tmp_path):
    import pypdfium2 as pdfium
    from distillr.consult_export import export_consultation
    path = tmp_path / "咨询.pdf"
    answer = "## 复习建议\n\n" + "\n\n".join(f"{i}. 每天检查计算过程，记录错题。" for i in range(1, 100))
    answer += "\n\n> **经验库引用**：[测试同学｜库/experience-001｜库v2]\n\n![图](missing.png)"
    messages = [{"role": "user", "text": "怎样复习数学？"}, {"role": "assistant", "text": answer}]
    export_consultation(path, messages)
    assert path.read_bytes().startswith(b"%PDF-")
    with pdfium.PdfDocument(path) as pdf:
        assert len(pdf) > 1
        texts = []
        for page in pdf:
            textpage = page.get_textpage()
            try:
                texts.append(textpage.get_text_range())
            finally:
                textpage.close()
            page.close()
        text = "".join(texts)
        assert "怎样复习数学" in text
        assert "experience-001" in text
        assert "图片未显示" in text
        image = pdf[0].render(scale=1).to_pil()
        preview = Path(__file__).resolve().parents[1] / ".codex-work/ui-review/consult-export-pdf.png"
        preview.parent.mkdir(parents=True, exist_ok=True)
        image.save(preview)


def test_consult_export_cancel_and_format(window, tmp_path, monkeypatch):
    from distillr.consult_export import ConsultExportDialog
    dialog = ConsultExportDialog([{"role": "user", "text": "我的问题"}], window)
    dialog.select_all(True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: ("", ""))
    dialog.save_selected()
    assert not list(tmp_path.glob("*.pdf"))
    # 切换格式时，即使文件名仍带 .md，也应实际生成 PDF。
    name = tmp_path / "切换格式.md"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(name), "PDF (*.pdf)"))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    dialog.save_selected()
    assert not name.exists()
    assert name.with_suffix(".pdf").read_bytes().startswith(b"%PDF-")
    dialog.close()


def test_consult_export_button_uses_current_history(window, monkeypatch):
    seen = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: seen.append("empty"))
    window.export_consult()
    assert seen == ["empty"]
    window.consult_session = {"history": [{"role": "user", "text": "当前咨询"}]}
    monkeypatch.setattr("distillr.app.ConsultExportDialog.exec", lambda dialog: seen.append(dialog.messages))
    next(b for b in window.findChildren(QPushButton) if b.text() == "选择导出").click()
    assert seen[-1] == window.consult_session["history"]


def test_consult_export_redacts_and_handles_write_failure(qt_app, tmp_path, monkeypatch):
    from distillr.consult_export import ConsultExportDialog, export_consultation
    from distillr.errors import UserError
    messages = [{"role": "assistant", "text": "手机：13812345678，API sk-abcdefghijklmnop"}]
    path = tmp_path / "脱敏.md"
    export_consultation(path, messages)
    content = path.read_text(encoding="utf-8")
    assert "13812345678" not in content and "sk-abcdefghijklmnop" not in content
    with pytest.raises(UserError, match="无法写入"):
        export_consultation(tmp_path / "不存在的目录" / "咨询.pdf", messages)
    dialog = ConsultExportDialog(messages)
    dialog.select_all(True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "不存在的目录" / "咨询.md"), "Markdown (*.md)"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    dialog.save_selected()
    assert warnings
    assert dialog.checks[0].isChecked()
    dialog.close()


def test_multiple_citations_keep_separate_blocks(qt_app):
    from PySide6.QtWidgets import QTextBrowser
    view = QTextBrowser()
    transcript(view, "assistant", "第一段。\n\n> **经验库引用**：[来源一]\n\n第二段。\n\n> **经验库引用**：[来源二]\n\n第三段。\n\n> **经验库引用**：[来源三]")
    text = view.toPlainText()
    assert text.count("查看来源详情") == 3
    assert "第一段。\n经验库引用" in text
    assert "来源一" not in text and "来源二" not in text and "来源三" not in text
from distillr.dialogs import (ExperienceEditorDialog, ExperienceEditorWidget, ExportDialog, JsonEditor, MergeLibrariesDialog, SplitLibraryDialog)
from distillr.library import load_library, save_library
from distillr.workspace import CredentialStore, Workspace


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    load_system_fonts()
    return app


@pytest.fixture
def window(qt_app, tmp_path, monkeypatch):
    monkeypatch.setattr(CredentialStore, "get", lambda: "")
    win = MainWindow(Workspace(tmp_path / "private"))
    win.show()
    qt_app.processEvents()
    yield win
    if win.job:
        win.job.wait(5000)
        qt_app.processEvents()
    win.close()
    win.deleteLater()
    qt_app.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_create_contributor_without_api(window):
    window.alias.setText("界面测试甲")
    window.start_contribution()
    assert window.contribution
    data = load_library(window.contribution.library_path)
    assert data["contributors"][0]["alias"] == "界面测试甲"
    assert Path(window.contribution.library_path).name == f"界面测试甲的经验库-{data['library_id']}.json"
    assert window.client.usage["calls"] == 0
    assert window.workspace.sessions("contribute")


def test_all_pages_render(window, qt_app, library):
    root = Path(__file__).resolve().parents[1] / ".codex-work/ui-review"
    root.mkdir(parents=True, exist_ok=True)
    path = window.workspace.root / "libraries/synthetic.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    for page in range(window.stack.count()):
        window.nav.setCurrentRow(page)
        qt_app.processEvents()
        assert window.grab().save(str(root / f"page-{page}.png"))
    assert window.consult_sources.count() == 1
    assert window.entries.rowCount() == 1


def test_loaded_library_is_shared_with_consult(window, library):
    path = window.workspace.root / "libraries" / "shared.json"
    save_library(path, library)
    window._import_library(path)
    assert window.library_list.count() == 1
    assert window.consult_sources.count() == 1
    assert "1 条已审核" in window.consult_sources.item(0).text()


def test_session_file_is_not_a_library(window):
    session = window.workspace.new_session("contribute", library_path="unused", contributor_id="test")
    with pytest.raises(Exception, match="会话进度"):
        window._import_library(window.workspace.session_path(session["id"]))


@pytest.mark.parametrize("target_name", ["library_page", "library_list", "entries"])
def test_drop_library_moves_and_persists(window, library, tmp_path, qt_app, target_name):
    from PySide6.QtCore import QMimeData, QPoint, QPointF, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    window.nav.setCurrentRow(2)
    qt_app.processEvents()
    source = tmp_path / "拖入的经验库.JSON"
    save_library(source, library)
    original = source.read_bytes()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(source))])
    target = getattr(window, target_name)
    if hasattr(target, "viewport"):
        target = target.viewport()
    enter = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(target, enter)
    assert enter.isAccepted()
    drop = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(target, drop)
    assert drop.isAccepted()
    destination = window.libraries[library["library_id"]][0]
    assert destination.parent == (window.workspace.root / "libraries").resolve()
    assert destination.read_bytes() == original
    assert not source.exists()
    assert window.library_list.count() == window.consult_sources.count() == 1
    assert window.workspace.preferences()["library_paths"] == [str(destination)]


def test_drop_batch_keeps_invalid_and_duplicate_sources(window, library, tmp_path, monkeypatch):
    paths = [tmp_path / name for name in ("valid.json", "duplicate.json", "session.json", "broken.json")]
    for path in paths[:2]:
        save_library(path, library)
    paths[2].write_text('{"mode":"consult","history":[]}', encoding="utf-8")
    paths[3].write_text('{broken', encoding="utf-8")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    window.drop_libraries(paths)
    assert not paths[0].exists()
    assert all(path.exists() for path in paths[1:])
    assert window.library_list.count() == 1
    assert len(warnings) == 1
    assert all(path.name in warnings[0] for path in paths[1:])


@pytest.mark.parametrize("url_kind", ["remote", "text", "directory"])
def test_drop_rejects_unsupported_urls(window, tmp_path, url_kind):
    from PySide6.QtCore import QMimeData, QPoint, QUrl
    from PySide6.QtGui import QDragEnterEvent
    path = tmp_path / ("folder.json" if url_kind == "directory" else "note.txt")
    if url_kind == "directory":
        path.mkdir()
    else:
        path.write_text("test", encoding="utf-8")
    url = QUrl("https://example.com/library.json") if url_kind == "remote" else QUrl.fromLocalFile(str(path))
    mime = QMimeData()
    mime.setUrls([url])
    event = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window.library_page, event)
    assert not event.isAccepted()
    assert window.library_list.count() == 0


def test_pause_restores_unsent_text(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *_: None)
    window.alias.setText("恢复测试")
    window.start_contribution()
    state_id = window.contribution.state["id"]
    window.material_text.setPlainText("尚未发送的合成经历")
    window.pause_contribution()
    window.material_text.clear()
    path = window.workspace.session_path(state_id)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    window.resume_contribution()
    assert window.material_text.toPlainText() == "尚未发送的合成经历"
    assert window.contribution.state["id"] == state_id


def test_finish_does_not_continue_when_progress_save_fails(window, monkeypatch):
    from distillr.errors import UserError
    window.alias.setText("测试")
    window.start_contribution()
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: None)
    def fail(_state):
        raise UserError("模拟保存失败")
    monkeypatch.setattr(window.workspace, "save_session", fail)
    window.finish_interview()
    assert not window.contribution.state.get("interview_control", {}).get("finished", False)
    monkeypatch.undo()


@pytest.mark.parametrize("old_filename", [False, True])
def test_save_button_and_restart_restores_named_and_old_libraries(window, qt_app, monkeypatch, old_filename):
    monkeypatch.setattr(QMessageBox, "information", lambda *_: None)
    if old_filename:
        from distillr.library import new_library, add_contributor
        data = new_library("旧库")
        add_contributor(data, "旧用户", 2025, [])
        path = window.workspace.root / "libraries" / (data["library_id"] + ".json")
        save_library(path, data)
        window.add_library(path)
        window.refresh_all()
        window.target_library.setCurrentIndex(window.target_library.findData(data["library_id"]))
        window.target_person.setCurrentIndex(window.target_person.findData(data["contributors"][0]["id"]))
    else:
        window.alias.setText("新用户")
        window.library_title.setText("中文库名")
    window.start_contribution()
    state_id = window.contribution.state["id"]
    window.material_text.setPlainText("重启前未发送的文字")
    save_button = next(b for b in window.findChildren(QPushButton) if b.text() == "保存进度 / 暂停")
    save_button.click()
    path = window.workspace.session_path(state_id)
    assert window.workspace.load_session(path)["unsent_text"] == "重启前未发送的文字"
    window.close()
    reopened = MainWindow(window.workspace)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    reopened.resume_contribution()
    assert reopened.material_text.toPlainText() == "重启前未发送的文字"
    assert reopened.contribution.library_path.exists()
    reopened.close()
    reopened.deleteLater()


def test_settings_file_has_no_key(window):
    secret = "not-a-real-secret-123"
    window.api_key.setText(secret)
    window.sync_client()
    text = (window.workspace.root / "settings.json").read_text(encoding="utf-8")
    assert secret not in text
    assert "api_key" not in text
    assert window.api_key.echoMode() == window.api_key.EchoMode.Password


def test_page_headings_and_year_fit_minimum_window(window, qt_app):
    window.resize(1080, 720)
    for index in range(window.stack.count()):
        window.nav.setCurrentRow(index)
        qt_app.processEvents()
        page = window.stack.widget(index)
        heading = page.findChild(QLabel, "heading")
        assert heading.geometry().top() >= 0, f"页面 {index} 标题顶部被裁切"
        assert heading.geometry().bottom() < page.height()
    window.nav.setCurrentRow(1)
    qt_app.processEvents()
    text_width = window.year.fontMetrics().horizontalAdvance(window.year.specialValueText())
    assert window.year.lineEdit().contentsRect().width() >= text_width + 4


def test_question_shortcut_preserves_draft_and_does_not_send(window, qt_app):
    window.question.setPlainText("我在高二")
    shortcut = next(b for b in window.findChildren(QPushButton) if b.text() == "数学怎么提升？")
    QTest.mouseClick(shortcut, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    assert window.question.toPlainText() == "我在高二\n数学怎么提升？"
    assert window.question.hasFocus()
    assert window.question.parentWidget().property("active") is True
    assert window.client.usage["calls"] == 0


def test_empty_source_hint_tracks_loaded_and_removed_library(window, qt_app, library, tmp_path):
    assert not window.source_hint.isHidden()
    assert not window.entries_hint.isHidden()
    path = tmp_path / "synthetic.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    qt_app.processEvents()
    assert window.source_hint.isHidden()
    assert window.entries_hint.isHidden()
    window.unload_library()
    qt_app.processEvents()
    assert not window.source_hint.isHidden()
    assert not window.entries_hint.isHidden()


def test_primary_actions_fit_minimum_window(window, qt_app):
    window.resize(1080, 720)
    assert window.width() == 1080
    for index in range(3):
        window.nav.setCurrentRow(index)
        qt_app.processEvents()
        page = window.stack.currentWidget()
        for control in page.findChildren(QPushButton):
            if index == 1 and window.materials_panel.isAncestorOf(control):
                # 窄窗口的资料操作放在可滚动面板中；滚到对应按钮后应完整可见。
                window.materials_panel.ensureWidgetVisible(control)
                qt_app.processEvents()
                viewport = window.materials_panel.viewport()
                position = control.mapTo(viewport, control.rect().topLeft())
                assert position.y() >= 0 and position.y() + control.height() <= viewport.height(), control.text()
                continue
            position = control.mapTo(page, control.rect().topLeft())
            assert position.x() >= 0 and position.y() >= 0, control.text()
            assert position.x() + control.width() <= page.width(), control.text()
            assert position.y() + control.height() <= page.height(), control.text()
        if index == 1:
            assert window.contribution_log.height() >= 130


def test_export_subset_handles_external_relation(qt_app, library):
    other = copy.deepcopy(library["experiences"][0])
    other["id"] = "experience-002"
    library["experiences"].append(other)
    library["experiences"][0]["relations"] = [{"type": "complements", "experience_id": other["id"]}]
    dialog = ExportDialog(library, {"experience-001"})
    dialog.confirm.setChecked(True)
    dialog.check()
    assert dialog.result["experiences"][0]["relations"] == []


def test_json_editor_cannot_self_approve_modified_content(qt_app, library):
    dialog = JsonEditor(library)
    changed = copy.deepcopy(library)
    changed["experiences"][0]["steps"] = ["修改过的合成步骤"]
    dialog.editor.setPlainText(json.dumps(changed, ensure_ascii=False))
    dialog.validate_edit()
    assert dialog.result["experiences"][0]["review"]["status"] == "draft"
    assert dialog.result["revision"] > library["revision"]


def test_export_does_not_remove_working_library_relations(window, library, monkeypatch, tmp_path):
    other = copy.deepcopy(library["experiences"][0])
    other["id"] = "experience-002"
    library["experiences"].append(other)
    relation = {"type": "complements", "experience_id": "experience-002"}
    library["experiences"][0]["relations"] = [relation]
    path = tmp_path / "working.json"
    destination = tmp_path / "distribution.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    window.entries.item(0, 0).setCheckState(Qt.CheckState.Checked)
    def confirm(dialog):
        dialog.confirm.setChecked(True)
        dialog.check()
        return 1
    monkeypatch.setattr(ExportDialog, "exec", confirm)
    def save_dialog(*args):
        assert args[2] == f"{library['title']}.json"
        return str(destination), ""
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_dialog)
    monkeypatch.setattr(QMessageBox, "information", lambda *_: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: pytest.fail(a[-1]))
    window.export_selected()
    working = load_library(path)
    public = load_library(destination)
    assert working["experiences"][0]["relations"] == [relation]
    assert public["experiences"][0]["relations"] == []
    assert working["revision"] > public["revision"]


def test_contribution_ui_worker_saves_valid_draft(window, qt_app, extraction_response, monkeypatch):
    """真实 Qt 后台线程与文件流程；模型响应明确使用离线替身。"""
    import time
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: pytest.fail(a[-1]))
    window.alias.setText("线程测试")
    window.start_contribution()
    window.api_key.setText("not-a-real-key")
    window.material_text.setPlainText("合成输入：我会记录作业时间。")
    window.send_consent.setChecked(True)
    calls = []
    def fake_request(path, payload):
        calls.append(path)
        return {"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(extraction_response, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
    monkeypatch.setattr(window.client, "_request", fake_request)
    window.process_contribution()
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        qt_app.processEvents()
        if window.stack.isEnabled() and window.job is None:
            break
        QTest.qWait(10)
    assert window.stack.isEnabled()
    data = load_library(window.contribution.library_path)
    assert data["experiences"][0]["review"]["status"] == "draft"
    assert not window.material_text.toPlainText()
    assert calls == ["/chat/completions"]


def test_project_brand_and_about_page(window, qt_app):
    assert window.windowTitle().startswith("Gaokao-Retracer")
    assert window.nav.count() == window.stack.count() == 6
    assert window.nav.item(5).text() == "关于"
    window.nav.setCurrentRow(5)
    qt_app.processEvents()
    assert window.stack.currentIndex() == 5
    assert "广东" not in window.findChild(QLabel, "tagline").text()
    assert window.client.usage["calls"] == 0


def test_material_modes_only_show_relevant_controls(window, qt_app):
    window.nav.setCurrentRow(1)
    qt_app.processEvents()
    assert window.material_mode.currentData() == "chat"
    assert window.speaker_details.isHidden()
    assert window.contribution_speaker_hint() == "让助教根据内容判断"
    window.speaker_toggle.setChecked(True)
    assert not window.speaker_details.isHidden()
    window.material_mode.setCurrentIndex(1)
    assert window.materials_panel.isHidden()
    assert window.speaker_details.isHidden()
    assert "自述" in window.contribution_speaker_hint()
    window.input_kind.setCurrentIndex(1)
    assert window.material_mode.currentData() == "interview"
    assert window.materials_panel.isHidden()
    assert "本人" in window.contribution_speaker_hint()
    window.material_text.setPlainText("保留的回答")
    window.material_mode.setCurrentIndex(0)
    assert window.material_text.toPlainText() == "保留的回答"
    assert window.input_kind.currentData() == "text"


def test_click_entry_expands_inline_editor_and_saves(window, library, qt_app):
    path = window.workspace.root / "libraries" / "test.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    window.nav.setCurrentRow(2)
    qt_app.processEvents()

    assert window.entry_editor_container.isHidden()
    assert "KB" in window.library_list.item(0).text() or "B" in window.library_list.item(0).text()
    assert "占用存储空间" in window.library_list.item(0).toolTip()
    assert "占用空间" in window.library_note.text()

    # 点击经验条目，展开单条编辑器
    window.on_entry_clicked(0, 1)
    qt_app.processEvents()
    assert not window.entry_editor_container.isHidden()
    assert window.entry_editor_widget is not None

    editor = window.entry_editor_widget
    assert editor.title_edit.text() == library["experiences"][0]["title"]

    # 1. 在表单编辑器中修改字段
    editor.title_edit.setText("修改后的数学复习经验")
    editor.problem_edit.setPlainText("表单中修改的问题描述")

    # 2. 切换至 JSON 原文选项卡，验证自动同步
    editor.tabs.setCurrentIndex(1)
    qt_app.processEvents()
    json_text = editor.json_edit.toPlainText()
    assert "修改后的数学复习经验" in json_text
    assert "表单中修改的问题描述" in json_text

    # 3. 直接在 JSON 原文中手动修改
    modified_json = json_text.replace("表单中修改的问题描述", "直接在JSON改的问题描述")
    editor.json_edit.setPlainText(modified_json)

    # 4. 切换回表单编辑器，验证从 JSON 原文解析同步回表单
    editor.tabs.setCurrentIndex(0)
    qt_app.processEvents()
    assert editor.problem_edit.toPlainText() == "直接在JSON改的问题描述"

    # 5. 保存修改
    editor.save_edit()
    qt_app.processEvents()

    _, updated_lib = window.current_library()
    assert updated_lib["experiences"][0]["title"] == "修改后的数学复习经验"
    assert updated_lib["experiences"][0]["problem"] == "直接在JSON改的问题描述"
    assert updated_lib["experiences"][0]["revision"] == 2

    # 6. 测试收起
    window.hide_entry_editor()
    qt_app.processEvents()
    assert window.entry_editor_container.isHidden()


def test_experience_editor_dialog(window, library, qt_app):
    entry = copy.deepcopy(library["experiences"][0])
    dialog = ExperienceEditorDialog(entry, library, window)
    dialog.widget.title_edit.setText("弹窗独立编辑标题")
    dialog.widget.save_edit()
    assert dialog.result is not None
    assert dialog.result["title"] == "弹窗独立编辑标题"


def test_merge_libraries_dialog(window, library, qt_app):
    lib1_path = window.workspace.root / "libraries" / "lib1.json"
    save_library(lib1_path, library)
    window.add_library(lib1_path)

    lib2 = copy.deepcopy(library)
    lib2["library_id"] = "00000000-0000-0000-0000-000000000002"
    lib2["title"] = "第二个经验库"
    lib2["experiences"][0]["title"] = "第二条不同经验"
    lib2["experiences"][0]["problem"] = "第二条不同问题"
    lib2_path = window.workspace.root / "libraries" / "lib2.json"
    save_library(lib2_path, lib2)
    window.add_library(lib2_path)
    window.refresh_all()

    dialog = MergeLibrariesDialog(window.libraries, window.workspace.root / "libraries", window)
    assert dialog.table.rowCount() == 2
    dialog.title_edit.setText("全新合并经验库")
    dialog.execute_merge()
    assert dialog.result is not None
    merged_lib, title = dialog.result
    assert title == "全新合并经验库"
    assert len(merged_lib["experiences"]) == 2


def test_split_library_dialog(window, library, qt_app):
    lib = copy.deepcopy(library)
    entry2 = copy.deepcopy(lib["experiences"][0])
    entry2["id"] = "experience-002"
    entry2["title"] = "二轮专题复习经验"
    entry2["topic"] = "time-management"
    lib["experiences"].append(entry2)
    lib_path = window.workspace.root / "libraries" / "multi_exp.json"
    save_library(lib_path, lib)
    window.add_library(lib_path)
    window.refresh_all()

    dialog = SplitLibraryDialog(window.libraries, lib["library_id"], preselected_entry_ids={"experience-002"}, parent=window)
    assert dialog.entries_table.rowCount() == 2
    assert dialog.entries_table.item(1, 0).checkState() == Qt.CheckState.Checked

    dialog.title_edit.setText("分离出的专题库")
    dialog.execute_split()
    assert dialog.result is not None
    new_lib, updated_source, remove_from_source, source_key = dialog.result
    assert new_lib["title"] == "分离出的专题库"
    assert len(new_lib["experiences"]) == 1
    assert new_lib["experiences"][0]["id"] == "experience-002"
    assert not remove_from_source


def test_consult_jump_to_library_entry(window, library, qt_app):
    lib_path = window.workspace.root / "libraries" / "test_jump_lib.json"
    save_library(lib_path, library)
    window.add_library(lib_path)
    window.refresh_all()

    # Start at consult page
    window.nav.setCurrentRow(0)
    qt_app.processEvents()
    assert window.stack.currentIndex() == 0

    # Trigger jump to library entry
    window.jump_to_library_entry(library["library_id"], "experience-001")
    qt_app.processEvents()

    # Verify navigation switched to library page
    assert window.nav.currentRow() == 2
    assert window.stack.currentIndex() == 2

    # Verify entry is selected and editor is displayed
    assert window.entries.currentRow() == 0
    assert not window.entry_editor_container.isHidden()
    assert window.entry_editor_widget is not None
    assert window.entry_editor_widget.entry["id"] == "experience-001"


