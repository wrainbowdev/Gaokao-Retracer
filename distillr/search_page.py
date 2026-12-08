"""不依赖模型的经验库检索页面。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget, QMessageBox,
                               QStyledItemDelegate, QStyleOptionViewItem, QStyle)

from .errors import UserError
from .library import TOPICS
from .privacy import redact
from .search import search_libraries


def result_text(result: dict) -> str:
    entry = result["entry"]
    context = entry["context"]
    lines = [entry["title"],
             f"经验库：{result['library_title']} · v{result['library_revision']}",
             f"贡献者：{result['contributor']['alias']}",
             f"条目：{entry['id']} · v{entry['revision']} · {TOPICS[entry['topic']]} · "
             f"{'已审核' if entry['review']['status'] == 'reviewed' else '草稿'}",
             f"学科：{'、'.join(entry['subjects']) or '未标注'}", "",
             f"解决的问题\n{entry['problem']}"]
    for label, value in (("阶段", context["stage"]), ("起点", context["baseline"]),
                         ("目标", context["goal"])):
        if value:
            lines.append(f"{label}：{value}")
    for label, values in (("约束", context["constraints"]), ("做法", entry["steps"]),
                          ("适用边界", entry["limitations"]),
                          ("待确认", entry["open_questions"])):
        if values:
            lines.append(f"\n{label}\n" + "\n".join(f"{index}. {item}" for index, item in enumerate(values, 1)))
    for label, value in (("原理", entry["rationale"]), ("观察到的效果", entry["observed_outcome"])):
        if value:
            lines.append(f"\n{label}\n{value}")
    if entry["evidence"]:
        lines.append("\n来源证据")
        lines.extend(f"{evidence['source_id']} · {evidence['source_type']} · {evidence['basis']}\n"
                     f"{evidence['summary']}" for evidence in entry["evidence"])
    if result["matched_fields"]:
        lines.append("\n命中字段：" + "、".join(result["matched_fields"]))
    return redact("\n".join(lines))


class SearchResultDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        # Windows 原生焦点框会横穿长标题；保留整行选中背景即可。
        clean = QStyleOptionViewItem(option)
        clean.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, clean, index)


class SearchPage(QWidget):
    def __init__(self, load_libraries, open_entry, parent=None):
        super().__init__(parent)
        self.load_libraries = load_libraries
        self.open_entry = open_entry
        self.results = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 25, 28, 20)
        layout.setSpacing(12)
        heading = QLabel("经验检索")
        heading.setObjectName("heading")
        header = QHBoxLayout()
        header.addWidget(heading, 1)
        help_button = QPushButton("?")
        help_button.setFixedSize(28, 28)
        help_button.setStyleSheet("color:#3b4d89;background:#ffffff;border:1px solid #dce1ed;border-radius:14px;font-weight:600;padding:0;")
        help_button.setToolTip("使用提示")
        help_button.clicked.connect(lambda: QMessageBox.information(
            self, "经验检索 · 使用提示",
            "输入关键词后按 Enter 或点击搜索。可按经验库、学科、主题和审核状态筛选；"
            "留空关键词可浏览全部符合条件的经验。每次搜索重新读取已加载的本地文件，"
            "不需要 API key，也不会调用模型。双击结果可在经验库中打开原条目。"))
        header.addWidget(help_button)
        layout.addLayout(header)
        intro = QLabel("在已加载的经验库中离线查找。默认只看已审核条目；空关键词可按条件浏览。")
        intro.setObjectName("subtitle")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        search_row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("输入问题、方法、学科或来源关键词")
        self.query.returnPressed.connect(self.run_search)
        search_row.addWidget(self.query, 1)
        go = QPushButton("搜索 / 刷新")
        go.setObjectName("primary")
        go.clicked.connect(self.run_search)
        search_row.addWidget(go)
        layout.addLayout(search_row)
        filters = QHBoxLayout()
        self.library_filter = QComboBox()
        self.library_filter.addItem("全部经验库", None)
        self.subject_filter = QComboBox()
        self.subject_filter.addItem("全部学科", None)
        for name in ("语文", "数学", "英语", "物理", "化学", "生物", "历史", "政治", "地理"):
            self.subject_filter.addItem(name, name)
        self.topic_filter = QComboBox()
        self.topic_filter.addItem("全部主题", None)
        for key, name in TOPICS.items():
            self.topic_filter.addItem(name, key)
        self.status_filter = QComboBox()
        self.status_filter.addItem("已审核", "reviewed")
        self.status_filter.addItem("草稿", "draft")
        self.status_filter.addItem("全部状态", "all")
        for control in (self.library_filter, self.subject_filter, self.topic_filter, self.status_filter):
            filters.addWidget(control)
            control.currentIndexChanged.connect(self.run_search)
        layout.addLayout(filters)
        self.summary = QLabel("输入关键词或选择筛选条件后搜索。")
        self.summary.setObjectName("subtitle")
        layout.addWidget(self.summary)
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 5)
        self.table.setItemDelegate(SearchResultDelegate(self.table))
        self.table.setHorizontalHeaderLabels(["经验", "经验库", "学科", "主题", "状态"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.table.itemDoubleClicked.connect(lambda _item: self.open_selected())
        split.addWidget(self.table)
        self.detail = QTextBrowser()
        self.detail.setObjectName("conversation")
        self.detail.setPlainText("选择一条结果，查看做法、适用边界与来源摘要。")
        split.addWidget(self.detail)
        split.setSizes([360, 300])
        layout.addWidget(split, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        copy_button = QPushButton("复制脱敏详情")
        copy_button.clicked.connect(self.copy_selected)
        actions.addWidget(copy_button)
        open_button = QPushButton("在经验库中打开")
        open_button.clicked.connect(self.open_selected)
        actions.addWidget(open_button)
        layout.addLayout(actions)

    def set_libraries(self, libraries: dict):
        selected = self.library_filter.currentData()
        self.library_filter.blockSignals(True)
        self.library_filter.clear()
        self.library_filter.addItem("全部经验库", None)
        for key, (_path, data) in libraries.items():
            self.library_filter.addItem(redact(data["title"]), key)
        self.library_filter.setCurrentIndex(max(0, self.library_filter.findData(selected)))
        self.library_filter.blockSignals(False)
        self.clear_results("点击“搜索 / 刷新”读取当前经验库。")

    def clear_results(self, message: str):
        self.results = []
        self.table.setRowCount(0)
        self.detail.setPlainText("选择一条结果，查看做法、适用边界与来源摘要。")
        self.summary.setText(message)

    def run_search(self, _=None):
        self.clear_results("正在检索…")
        try:
            libraries = self.load_libraries()
            results, total = search_libraries(
                libraries, self.query.text(), library_id=self.library_filter.currentData(),
                subject=self.subject_filter.currentData(), topic=self.topic_filter.currentData(),
                status=self.status_filter.currentData())
        except (UserError, OSError) as exc:
            self.summary.setText(f"无法读取经验库：{exc}")
            return
        self.results = results
        self.table.setRowCount(len(results))
        for row, result in enumerate(results):
            entry = result["entry"]
            values = (entry["title"], result["library_title"], "、".join(entry["subjects"]),
                      TOPICS[entry["topic"]], "已审核" if entry["review"]["status"] == "reviewed" else "草稿")
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(redact(value)))
        self.summary.setText(f"找到 {total} 条；显示前 {len(results)} 条。双击结果可在经验库中打开。" if total
                             else "没有匹配结果。可调整关键词或筛选条件。")
        if results:
            self.table.selectRow(0)

    def selected_result(self):
        row = self.table.currentRow()
        return self.results[row] if 0 <= row < len(self.results) else None

    def show_selected(self):
        result = self.selected_result()
        self.detail.setPlainText(result_text(result) if result else "选择一条结果，查看详情。")

    def copy_selected(self):
        result = self.selected_result()
        if result:
            QApplication.clipboard().setText(result_text(result))

    def open_selected(self):
        result = self.selected_result()
        if result:
            self.open_entry(result["library_id"], result["entry"]["id"])
