"""针对模块化 UI (v2) 的自动化验证测试套件。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from distillr.library import add_contributor, new_library, save_library
from distillr.ui_v2 import (
    PALETTE,
    STYLE_V2,
    CollapsibleSectionCard,
    MainWindowV2,
    SegmentedBar,
    StatusPill,
)
from distillr.workspace import Workspace


def _ensure_app():
    return QApplication.instance() or QApplication([])


def _make_sample_library(tmp_path: Path) -> Path:
    data = new_library("测试模块化经验库")
    person = add_contributor(data, "林学长", 2025, ["数学", "物理"])
    data["experiences"].extend(
        [
            {
                "id": "experience-001",
                "revision": 1,
                "contributor_id": person["id"],
                "topic": "study-method",
                "subjects": ["数学"],
                "title": "圆锥曲线分步化简法",
                "problem": "解析几何联立方程容易算错",
                "context": {
                    "stage": "高三一轮",
                    "baseline": "100分",
                    "goal": "125分",
                    "constraints": ["时间紧"],
                },
                "steps": ["先写判别式与韦达定理模板", "分式通分单独列行核对"],
                "rationale": "降低单步心算负荷",
                "observed_outcome": "大题计算失误减少",
                "limitations": ["需配合定时训练"],
                "evidence": [
                    {
                        "source_id": "src-1",
                        "source_type": "interview",
                        "basis": "first-person",
                        "summary": "林学长访谈记录",
                    }
                ],
                "open_questions": [],
                "relations": [],
                "review": {"status": "reviewed", "reviewed_at": "2026-01-01T00:00:00Z"},
            },
            {
                "id": "experience-002",
                "revision": 1,
                "contributor_id": person["id"],
                "topic": "time-management",
                "subjects": ["英语"],
                "title": "晚自习碎片时间词汇复盘",
                "problem": "大块时间不够背单词",
                "context": {
                    "stage": "高二",
                    "baseline": "95分",
                    "goal": "115分",
                    "constraints": ["晚自习作业多"],
                },
                "steps": ["课间5分钟快筛生词", "睡前10分钟只看标记词"],
                "rationale": "高频短时刺激记忆",
                "observed_outcome": "阅读障碍减少",
                "limitations": ["需坚持两周以上"],
                "evidence": [
                    {
                        "source_id": "src-2",
                        "source_type": "text",
                        "basis": "first-person",
                        "summary": "林学长文字分享",
                    }
                ],
                "open_questions": ["具体每天筛多少词？"],
                "relations": [],
                "review": {"status": "draft", "reviewed_at": None},
            },
        ]
    )
    path = tmp_path / "sample-library.json"
    save_library(path, data)
    return path


def test_v2_palette_and_modular_widgets():
    _ensure_app()
    # 验证配色严格继承原有色板
    for color in ("#f4f5f9", "#ffffff", "#303d72", "#3b4d89", "#f3d877", "#e9edf8", "#eef0f7", "#98505b"):
        assert color in STYLE_V2
    assert PALETTE["brand_dark"] == "#303d72"
    assert PALETTE["primary"] == "#3b4d89"
    assert PALETTE["gold"] == "#f3d877"

    seg = SegmentedBar([("综合", "syn"), ("比较", "cmp")])
    assert seg.currentIndex() == 0
    assert seg.currentData() == "syn"
    seg.setCurrentIndex(1)
    assert seg.currentIndex() == 1
    assert seg.currentData() == "cmp"
    assert seg.findData("cmp") == 1

    card = CollapsibleSectionCard("测试折叠卡", step_badge="STEP 1", summary_text="初始摘要", expanded=True)
    assert card._expanded is True
    card.toggle()
    assert card._expanded is False
    card.set_summary("更新摘要", variant="gold")
    assert card.summary_pill.text() == "更新摘要"


def test_main_window_v2_pages_and_library_filtering(tmp_path: Path):
    _ensure_app()
    ws = Workspace(tmp_path / "ws")
    win = MainWindowV2(ws)
    assert win.stack.count() == 6

    # 导入测试经验库并验证侧边栏胶囊与各页面联动
    lib_path = _make_sample_library(tmp_path)
    win.add_library(lib_path)
    win.refresh_all()

    assert "1 库 / 2 条" in win.side_lib_pill.text()
    assert win.entries.rowCount() == 2
    assert "已选 1 位贡献者 · 1 条已审核经验" in win.consult_page.source_summary_pill.text()

    # 测试经验库页面的多维筛选器（关键词 + 主题 + 状态）
    lib_page = win.library_page
    lib_page.search_input.setText("圆锥曲线")
    assert not win.entries.isRowHidden(0)
    assert win.entries.isRowHidden(1)
    assert "筛选显示 1 / 2 条" in lib_page.entry_count_pill.text()

    lib_page.search_input.clear()
    lib_page.status_filter.setCurrentIndex(lib_page.status_filter.findData("draft"))
    assert win.entries.isRowHidden(0)
    assert not win.entries.isRowHidden(1)

    lib_page.status_filter.setCurrentIndex(0)
    lib_page.topic_filter.setCurrentIndex(lib_page.topic_filter.findData("study-method"))
    assert not win.entries.isRowHidden(0)
    assert win.entries.isRowHidden(1)

    # 测试从咨询页双击引用跳转时自动清空筛选并定位条目
    lib_id = next(iter(win.libraries.keys()))
    win.jump_to_library_entry(lib_id, "experience-002")
    assert win.nav.currentRow() == 2
    assert not win.entries.isRowHidden(1)
    assert not win.entry_editor_container.isHidden()
    assert win.library_page.entry_editor_widget is not None

    # 测试咨询页来源抽屉折叠与筛选
    win.consult_page.source_filter.setText("不存在的化名")
    assert win.consult_sources.item(0).isHidden()
    win.consult_page.source_filter.clear()
    assert not win.consult_sources.item(0).isHidden()

    win.close()
    win.deleteLater()
    app = _ensure_app()
    from PySide6.QtCore import QEvent
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
