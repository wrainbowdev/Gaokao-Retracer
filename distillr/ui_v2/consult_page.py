"""模块化 UI (v2) · 学习咨询页面模块 (ConsultPage)。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..consult_export import ConsultExportDialog
from ..errors import UserError
from ..library import load_library
from ..privacy import redact
from ..workflows import consult
from .style import (
    ConsultationBrowser,
    EmptyHint,
    PageHeaderBar,
    SegmentedBar,
    ShortcutMessageInput,
    StatusPill,
    append_transcript,
    make_button,
    make_caption,
    make_section_title,
    render_welcome,
    show_source_details,
)


class ConsultPage(QWidget):
    """模块化学习咨询工作台：包含顶部模式控制栏、可折叠可搜索来源抽屉、场景快填与对话区。"""

    jump_to_entry_requested = Signal(str, str)

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__(parent)
        self.host = host
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(10)

        # 1. 页面头部栏
        header = PageHeaderBar(
            "学习咨询",
            "结合学长学姐已审核的真实经验，为你梳理可落地的学习方法。",
            help_text=(
                "1. 先在右侧“参考的经验”勾选学长来源（未加载时点击“加载经验库”）。\n"
                "2. 选择“综合所选来源”或“比较所选贡献者”。\n"
                "3. 下方支持一键插入年级与常见困境，按 Ctrl+Enter 快速发送。\n"
                "4. 回答中的蓝色引用链接支持双击直接跳回经验库查看详情。"
            ),
        )
        layout.addWidget(header)

        # 2. 顶部工具与模式控制卡
        toolbar = QFrame()
        toolbar.setObjectName("toolbarFrame")
        top = QHBoxLayout(toolbar)
        top.setContentsMargins(12, 8, 12, 8)
        top.setSpacing(8)

        self.consult_mode = SegmentedBar(
            [("综合所选来源", "synthesize"), ("比较所选贡献者", "compare")]
        )
        top.addWidget(self.consult_mode)

        self.source_summary_pill = StatusPill("已选 0 位贡献者 · 0 条已审核经验", variant="default")
        top.addWidget(self.source_summary_pill)
        top.addStretch(1)

        top.addWidget(make_button("新咨询", self.new_consult, tooltip="开启一轮新的咨询对话"))
        top.addWidget(make_button("恢复进度", self.resume_consult, tooltip="加载之前保存的咨询会话"))
        top.addWidget(make_button("选择导出", self.export_consult, tooltip="将对话导出为 Markdown 或 PDF"))

        self.toggle_drawer_btn = QPushButton("收起参考栏 ▸")
        self.toggle_drawer_btn.setObjectName("collapseBtn")
        self.toggle_drawer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_drawer_btn.clicked.connect(self.toggle_source_drawer)
        top.addWidget(self.toggle_drawer_btn)
        layout.addWidget(toolbar)

        # 3. 中部主分栏：对话视图 + 可折叠/可搜索参考来源面板
        self.split = QSplitter()
        self.split.setHandleWidth(12)
        self.split.setChildrenCollapsible(False)

        self.consult_log = ConsultationBrowser()
        self.consult_log.jump_requested.connect(self.jump_to_entry_requested.emit)
        self.consult_log.anchorClicked.connect(self.handle_consult_anchor)
        self._show_welcome()
        self.split.addWidget(self.consult_log)

        self.source_panel = QFrame()
        self.source_panel.setObjectName("sourcePanel")
        self.source_panel.setMinimumWidth(240)
        self.source_panel.setMaximumWidth(290)
        sources_layout = QVBoxLayout(self.source_panel)
        sources_layout.setContentsMargins(14, 14, 14, 14)
        sources_layout.setSpacing(8)

        src_head = QHBoxLayout()
        src_head.addWidget(make_section_title("参考的经验"))
        src_head.addStretch(1)
        src_head.addWidget(make_caption("仅用已审核"))
        sources_layout.addLayout(src_head)

        self.source_filter = QLineEdit()
        self.source_filter.setPlaceholderText("筛选学长化名或经验库…")
        self.source_filter.setClearButtonEnabled(True)
        self.source_filter.textChanged.connect(self.filter_sources)
        sources_layout.addWidget(self.source_filter)

        self.consult_sources = QListWidget()
        self.consult_sources.setObjectName("sourceList")
        self.consult_sources.itemChanged.connect(self.update_source_summary)
        self.source_hint = EmptyHint(
            self.consult_sources,
            "还没有经验来源\n\n点击下方“加载经验库”，\n或在经验库页面拖入 JSON。",
        )
        sources_layout.addWidget(self.consult_sources, 1)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(6)
        sel_row.addWidget(make_button("全选", lambda: self._set_visible_sources_checked(True)))
        sel_row.addWidget(make_button("取消全选", lambda: self._set_visible_sources_checked(False)))
        sources_layout.addLayout(sel_row)

        sources_layout.addWidget(make_button("加载经验库…", self.host.import_library, primary=False))
        self.split.addWidget(self.source_panel)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 0)
        self.split.setSizes([740, 260])
        layout.addWidget(self.split, 1)

        # 4. 底部模块化输入台（含快捷年级/问题标签 + Ctrl+Enter 发送）
        composer = QFrame()
        composer.setObjectName("composer")
        editor = QVBoxLayout(composer)
        editor.setContentsMargins(14, 10, 14, 10)
        editor.setSpacing(6)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        quick_row.addWidget(make_caption("快捷补充："))
        for tag in ("【高一】", "【高二】", "【高三】"):
            quick_row.addWidget(
                make_button(tag, lambda _=False, v=tag: self.insert_inline_tag(v), chip=True)
            )
        quick_row.addSpacing(6)
        for text in ("数学怎么提升？", "作业太多怎么办？", "怎么安排复习？"):
            btn = make_button(text, lambda _=False, v=text: self.prefill_question(v), chip=True)
            btn.setObjectName("suggestion")
            quick_row.addWidget(btn)
        quick_row.addStretch(1)
        editor.addLayout(quick_row)

        self.question = ShortcutMessageInput()
        self.question.setPlaceholderText(
            "说说你遇到的具体困难（可补充目前年级、薄弱科目、平时做法和目标）…  [Ctrl+Enter 发送]"
        )
        self.question.setFixedHeight(68)
        self.question.submitted.connect(self.send_consult)
        editor.addWidget(self.question)

        actions = QHBoxLayout()
        actions.addWidget(make_caption("助教会先确认关键背景，再结合已审核经验给出可操作建议"), 1)
        skip = make_button("先按已知信息直接给建议", lambda: self.send_consult(skip=True), quiet=True)
        actions.addWidget(skip)
        actions.addWidget(make_button("发送问题", self.send_consult, primary=True))
        editor.addLayout(actions)
        layout.addWidget(composer)

    def _show_welcome(self):
        render_welcome(
            self.consult_log,
            "把问题说具体，<br>方法才更适合你。",
            "从最困扰你的一件事开始。<br>我会先了解你的情况，再结合学长学姐的经验给出建议。<br><br>"
            "建议会标注资料来源；缺少经验依据时，也会明确说明。",
        )

    def toggle_source_drawer(self):
        visible = not self.source_panel.isVisible()
        self.source_panel.setVisible(visible)
        self.toggle_drawer_btn.setText("收起参考栏 ▸" if visible else "展开参考栏 ◂")

    def filter_sources(self, text: str):
        keyword = text.strip().lower()
        for i in range(self.consult_sources.count()):
            item = self.consult_sources.item(i)
            item.setHidden(bool(keyword) and keyword not in item.text().lower())

    def _set_visible_sources_checked(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.consult_sources.count()):
            item = self.consult_sources.item(i)
            if not item.isHidden() and (item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                item.setCheckState(state)
        self.update_source_summary()

    def update_source_summary(self, *_):
        selected_people = 0
        reviewed_entries = 0
        for i in range(self.consult_sources.count()):
            item = self.consult_sources.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selected_people += 1
                count = item.data(Qt.ItemDataRole.UserRole + 1) or 0
                reviewed_entries += int(count)
        variant = "default" if selected_people > 0 else "muted"
        self.source_summary_pill.setText(
            f"已选 {selected_people} 位贡献者 · {reviewed_entries} 条已审核经验"
        )
        self.source_summary_pill.set_variant(variant)

    def insert_inline_tag(self, tag: str):
        current = self.question.toPlainText()
        if not current.startswith(tag):
            self.question.setPlainText(f"{tag} {current}".strip() + " ")
        self.question.setFocus()
        cursor = self.question.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.question.setTextCursor(cursor)

    def prefill_question(self, text: str):
        existing = self.question.toPlainText().strip()
        self.question.setPlainText((existing + "\n" if existing else "") + text)
        self.question.setFocus()
        cursor = self.question.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.question.setTextCursor(cursor)

    def handle_consult_anchor(self, url: QUrl):
        raw = url.toString()
        if raw.startswith("distillr-jump://"):
            target = raw[len("distillr-jump://") :]
            if "/" in target:
                _, exp_id = target.split("/", 1)
                self.host.statusBar().showMessage(
                    f"提示：双击该链接可直接跳转至经验库查看 [{exp_id}] 详情", 4000
                )
        elif url.scheme() == "distillr-source":
            show_source_details(self.consult_log, url)

    def export_consult(self):
        history = (
            self.host.consult_session.get("history", [])
            if self.host.consult_session
            else []
        )
        if not history:
            QMessageBox.information(
                self, "暂无可导出内容", "请先完成一轮学习咨询，再选择导出问题和回答。"
            )
            return
        ConsultExportDialog(history, self.host).exec()

    def new_consult(self):
        self.host.consult_session = self.host.workspace.new_session(
            "consult", sources=[], compare=False
        )
        self.consult_log.clear()
        append_transcript(
            self.consult_log,
            "assistant",
            "你想解决什么学习问题？可以先说最困扰你的一个。资料和咨询进度保存在本机。",
        )
        self.question.clear()
        self.host.update_sidebar_badges()

    def resume_consult(self):
        path, _ = QFileDialog.getOpenFileName(
            self.host,
            "选择咨询进度",
            str(self.host.workspace.root / "sessions"),
            "会话 (*.json)",
        )
        if not path:
            return

        def restore():
            session = self.host.workspace.load_session(Path(path))
            if session["mode"] != "consult":
                raise UserError("这不是咨询进度，请在贡献经验页恢复访谈。")
            self.host.consult_session = session
            self.consult_log.clear()
            for item in session["history"]:
                append_transcript(self.consult_log, item["role"], item["text"])
            selected = {tuple(key) for key in session.get("sources", [])}
            for index in range(self.consult_sources.count()):
                item = self.consult_sources.item(index)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if tuple(item.data(Qt.ItemDataRole.UserRole)) in selected
                    else Qt.CheckState.Unchecked
                )
            self.consult_mode.setCurrentIndex(1 if session.get("compare") else 0)
            self.question.setPlainText(session.get("pending_message", ""))
            self.update_source_summary()
            self.host.update_sidebar_badges()

        self.host.guarded(restore)

    def selected_sources(self) -> set[tuple[str, str]]:
        return {
            tuple(self.consult_sources.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.consult_sources.count())
            if self.consult_sources.item(i).checkState() == Qt.CheckState.Checked
        }

    def send_consult(self, checked: bool = False, *, skip: bool = False):
        def start():
            self.host.sync_client()
            message = self.question.toPlainText().strip()
            if skip:
                message = (
                    (message + "\n" if message else "")
                    + "请先按目前已知信息给临时建议，明确必要假设，我暂时跳过其他问题。"
                )
            if not message:
                raise UserError("请输入问题或补充信息。")
            if not self.host.consult_session:
                self.new_consult()
            selected = self.selected_sources()
            compare = self.consult_mode.currentIndex() == 1
            if compare and len(selected) < 2:
                raise UserError("比较模式请至少选择两位贡献者。")
            libraries = [load_library(path) for path, _ in self.host.libraries.values()]
            session = self.host.consult_session
            session["sources"] = [list(p) for p in sorted(selected)]
            session["compare"] = compare
            session["pending_message"] = redact(message)
            self.host.workspace.save_session(session)
            append_transcript(self.consult_log, "user", redact(message))
            self.question.clear()

            def done(result):
                answer, metadata = result
                session["history"].extend(
                    [
                        {"role": "user", "text": redact(message)},
                        {
                            "role": "assistant",
                            "text": answer,
                            "sources": metadata["sources"],
                            "action": metadata["action"],
                        },
                    ]
                )
                session["last_sources"] = metadata["sources"]
                session.pop("pending_message", None)
                self.host.workspace.save_session(session)
                append_transcript(self.consult_log, "assistant", answer)
                self.host.update_sidebar_badges()

            self.host.run_job(
                lambda: consult(
                    self.host.client,
                    libraries,
                    session["history"],
                    message,
                    contributors=selected,
                    compare=compare,
                ),
                done,
            )

        self.host.guarded(start)
