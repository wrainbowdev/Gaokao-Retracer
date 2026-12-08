"""离线检索使用合成数据，验证排序、筛选、来源和界面联动。"""

import copy

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from distillr.app import MainWindow
from distillr.library import save_library
from distillr.search import search_libraries
from distillr.search_page import result_text
from distillr.workspace import CredentialStore, Workspace


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(CredentialStore, "get", lambda: "")
    win = MainWindow(Workspace(tmp_path / "private"))
    win.show()
    app.processEvents()
    yield win
    win.close()
    win.deleteLater()
    app.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_search_ranking_filters_and_sources(library):
    second = copy.deepcopy(library["experiences"][0])
    second.update(id="experience-002", title="物理复习", topic="study-planning",
                  subjects=["物理"], review={"status": "draft", "reviewed_at": None})
    second["evidence"][0]["summary"] = "利用受力分析复盘错题"
    library["experiences"].append(second)
    results, total = search_libraries([library], "数学失分")
    assert total == 1
    assert results[0]["entry"]["id"] == "experience-001"
    assert "标题" in results[0]["matched_fields"] or "问题" in results[0]["matched_fields"]
    results, total = search_libraries([library], "受力分析", status="all")
    assert total == 1 and results[0]["entry"]["id"] == "experience-002"
    assert "来源摘要" in results[0]["matched_fields"]
    assert search_libraries([library], "", subject="物理", status="draft")[1] == 1
    assert search_libraries([library], "", topic="mindset")[1] == 0
    assert search_libraries([library, library], "")[1] == 1


def test_search_detail_redacts_sensitive_values(library):
    library["experiences"][0]["steps"] = ["联系13812345678后复盘"]
    result = search_libraries([library], "复盘")[0][0]
    detail = result_text(result)
    assert "13812345678" not in detail
    assert "来源证据" in detail


def test_search_page_reads_current_file_and_opens_entry(window, library, tmp_path):
    path = tmp_path / "search.json"
    save_library(path, library)
    window.add_library(path)
    window.refresh_all()
    page = window.search_page
    assert window.nav.item(3).text() == "经验检索"
    assert page.status_filter.currentData() == "reviewed"
    page.query.setText("数学失分")
    page.run_search()
    assert page.table.rowCount() == 1
    assert "来源证据" in page.detail.toPlainText()
    window.nav.setCurrentRow(3)
    page.open_selected()
    assert window.nav.currentRow() == 2
    library["experiences"].clear()
    save_library(path, library)
    page.run_search()
    assert page.table.rowCount() == 0
    assert "没有匹配结果" in page.summary.text()
