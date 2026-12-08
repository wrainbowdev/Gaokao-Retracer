"""模块化 UI (v2) 视觉规范与通用可复用组件库。

严格沿用 Distillr / Gaokao-Retracer 原有配色方案：
- 背景色: #f4f5f9 (主界面表面), #eef0f7 (次级面板/来源区), #ffffff (卡片与侧边栏)
- 品牌主色: #303d72 (深靛蓝标题/品牌), #3b4d89 (主操作按钮), #2e3e76 (主按钮悬停)
- 品牌点缀色: #f3d877 (暖金徽标)
- 选中与高亮: #e9edf8 (柔和蓝底), #6578b6 (焦点边框), #46588d (徽章文字)
- 正文与辅助色: #303650 (正文), #656d82 / #73798d (副标题与说明), #dce1ed / #e0e4ef (边框)
- 警示色: #98505b (危险/删除操作)
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextDocumentFragment,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..theme import STYLE as BASE_STYLE
from ..theme import EmptyHint, MessageInput, nav_icon

PALETTE = {
    "surface": "#f4f5f9",
    "panel": "#eef0f7",
    "card": "#ffffff",
    "brand_dark": "#303d72",
    "primary": "#3b4d89",
    "primary_hover": "#2e3e76",
    "gold": "#f3d877",
    "badge_bg": "#e9edf8",
    "badge_fg": "#46588d",
    "focus": "#6578b6",
    "text": "#303650",
    "subtitle": "#656d82",
    "muted": "#73798d",
    "border": "#e0e4ef",
    "input_border": "#dce1ed",
    "danger": "#98505b",
    "danger_bg": "#fdf2f4",
    "danger_border": "#ecccd1",
}

STYLE_V2 = (
    BASE_STYLE
    + """
/* 模块化 UI v2 扩展样式（严格保持原有配色体系） */
QLabel#brandMark {
    background: #cfead9;
    color: #303d72;
    border-radius: 10px;
    font-family: 'Segoe UI';
    font-size: 16px;
    font-weight: 700;
}
QFrame#moduleCard {
    background: #ffffff;
    border: 1px solid #e0e4ef;
    border-radius: 12px;
}
QFrame#subCard {
    background: #f8f9fc;
    border: 1px solid #e4e8f2;
    border-radius: 10px;
}
QFrame#headerBanner {
    background: #ffffff;
    border: 1px solid #e0e4ef;
    border-radius: 12px;
}
QFrame#toolbarFrame {
    background: #ffffff;
    border: 1px solid #e0e4ef;
    border-radius: 10px;
}
QFrame#sideStatusCard {
    background: #f4f5fa;
    border: 1px solid #e2e5ef;
    border-radius: 10px;
}
QFrame#statCard {
    background: #ffffff;
    border: 1px solid #e0e4ef;
    border-radius: 10px;
}
QLabel#statValue {
    color: #303d72;
    font-size: 20px;
    font-weight: 700;
}
QLabel#statLabel {
    color: #656d82;
    font-size: 12px;
}
QLabel#statusPill {
    background: #e9edf8;
    color: #3b4d89;
    border: 1px solid #d5def2;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}
QLabel#statusPillMuted {
    background: #eef0f7;
    color: #656d82;
    border: 1px solid #dfe3ef;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
}
QLabel#statusPillGold {
    background: #fcf4d9;
    color: #303d72;
    border: 1px solid #f3d877;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}
QLabel#stepBadge {
    background: #3b4d89;
    color: #ffffff;
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QPushButton#segmentBtn {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 14px;
    min-width: 112px;
    color: #5c6786;
    font-weight: 500;
}
QPushButton#segmentBtn:hover {
    background: #edf0fa;
    color: #303d72;
}
QPushButton#segmentBtn:checked {
    background: #3b4d89;
    border: 1px solid #3b4d89;
    color: #ffffff;
    font-weight: 600;
}
QFrame#segmentBar {
    background: #eef0f7;
    border: 1px solid #dfe4f0;
    border-radius: 9px;
}
QPushButton#danger {
    color: #98505b;
    border-color: #e6ced2;
    background: #fffafb;
}
QPushButton#danger:hover {
    background: #faeef0;
    border-color: #d6adb4;
}
QPushButton#chipBtn {
    background: #f2f4fa;
    border: 1px solid #e1e5f0;
    color: #46588d;
    padding: 5px 10px;
    border-radius: 6px;
    font-size: 12px;
}
QPushButton#chipBtn:hover {
    background: #e5eaf8;
    border-color: #bec9e5;
}
QPushButton#collapseBtn {
    background: #f2f4fa;
    border: 1px solid #dce1ed;
    color: #303d72;
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#collapseBtn:hover {
    background: #e5eaf8;
}
"""
)


def make_button(
    text: str,
    action=None,
    *,
    primary: bool = False,
    quiet: bool = False,
    danger: bool = False,
    chip: bool = False,
    tooltip: str = "",
) -> QPushButton:
    btn = QPushButton(text)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        btn.setObjectName("primary")
    elif quiet:
        btn.setObjectName("quiet")
    elif danger:
        btn.setObjectName("danger")
    elif chip:
        btn.setObjectName("chipBtn")
    if tooltip:
        btn.setToolTip(tooltip)
    if action is not None:
        btn.clicked.connect(action)
    return btn


def make_caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("subtitle")
    return label


def make_section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionTitle")
    return label


class StatusPill(QLabel):
    """圆角状态胶囊标签，支持 default / muted / gold 三种同色系变体。"""

    def __init__(self, text: str = "", variant: str = "default", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.set_variant(variant)

    def set_variant(self, variant: str):
        name = {
            "default": "statusPill",
            "muted": "statusPillMuted",
            "gold": "statusPillGold",
        }.get(variant, "statusPill")
        self.setObjectName(name)
        self.style().unpolish(self)
        self.style().polish(self)


class StatCard(QFrame):
    """轻量指标展示卡（用于经验库与侧边栏状态统计）。"""

    def __init__(self, label_text: str, value_text: str = "0", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("statCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        self.value_label = QLabel(value_text)
        self.value_label.setObjectName("statValue")
        self.title_label = QLabel(label_text)
        self.title_label.setObjectName("statLabel")
        layout.addWidget(self.value_label)
        layout.addWidget(self.title_label)

    def set_value(self, value: str | int):
        self.value_label.setText(str(value))


class CardFrame(QFrame):
    """通用模块化卡片容器，带可选标题栏与右侧工具区。"""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        step_badge: str = "",
        margins: tuple[int, int, int, int] = (16, 14, 16, 14),
        spacing: int = 10,
        sub_card: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("subCard" if sub_card else "moduleCard")
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(*margins)
        self.main_layout.setSpacing(spacing)

        self.header_layout = QHBoxLayout()
        self.header_layout.setSpacing(8)
        has_header = False

        if step_badge:
            badge = QLabel(step_badge)
            badge.setObjectName("stepBadge")
            self.header_layout.addWidget(badge)
            has_header = True

        if title:
            self.title_label = make_section_title(title)
            self.header_layout.addWidget(self.title_label)
            has_header = True

        if subtitle:
            self.subtitle_label = make_caption(subtitle)
            self.header_layout.addWidget(self.subtitle_label, 1)
            has_header = True
        else:
            self.header_layout.addStretch(1)

        if has_header:
            self.main_layout.addLayout(self.header_layout)

    def add_header_widget(self, widget: QWidget):
        self.header_layout.addWidget(widget)


class CollapsibleSectionCard(QFrame):
    """可折叠的模块化步骤卡片，避免复杂表单长期霸占主工作区空间。"""

    toggled = Signal(bool)

    def __init__(
        self,
        title: str,
        step_badge: str = "",
        summary_text: str = "",
        expanded: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("moduleCard")
        self._expanded = expanded

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        if step_badge:
            self.badge = QLabel(step_badge)
            self.badge.setObjectName("stepBadge")
            top.addWidget(self.badge)

        self.title_label = make_section_title(title)
        top.addWidget(self.title_label)

        self.summary_pill = StatusPill(summary_text, variant="muted")
        self.summary_pill.setVisible(bool(summary_text))
        top.addWidget(self.summary_pill)
        top.addStretch(1)

        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(6)
        top.addLayout(self.header_actions)

        self.toggle_btn = QPushButton()
        self.toggle_btn.setObjectName("collapseBtn")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle)
        top.addWidget(self.toggle_btn)

        outer.addLayout(top)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 0, 0)
        self.body_layout.setSpacing(8)
        outer.addWidget(self.body)

        self.set_expanded(expanded)

    def set_summary(self, text: str, variant: str = "default"):
        self.summary_pill.setText(text)
        self.summary_pill.set_variant(variant)
        self.summary_pill.setVisible(bool(text))

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        self.body.setVisible(self._expanded)
        self.toggle_btn.setText("收起配置 ▲" if self._expanded else "展开配置 ▼")
        self.toggled.emit(self._expanded)

    def toggle(self):
        self.set_expanded(not self._expanded)


class SegmentedBar(QFrame):
    """分段模式切换栏（比传统下拉框更直观，一眼看清可用模式）。"""

    currentIndexChanged = Signal(int)
    currentDataChanged = Signal(object)

    def __init__(self, items: list[tuple[str, object]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("segmentBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 3, 4, 3)
        layout.setSpacing(4)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        self._data: list[object] = []

        for idx, (label, data) in enumerate(items):
            btn = QPushButton(label)
            btn.setObjectName("segmentBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            self._group.addButton(btn, idx)
            self._buttons.append(btn)
            self._data.append(data)
            layout.addWidget(btn)

        self._group.idClicked.connect(self._on_clicked)

    def _on_clicked(self, index: int):
        self.currentIndexChanged.emit(index)
        if 0 <= index < len(self._data):
            self.currentDataChanged.emit(self._data[index])

    def currentIndex(self) -> int:
        return max(0, self._group.checkedId())

    def currentData(self) -> object:
        idx = self.currentIndex()
        return self._data[idx] if 0 <= idx < len(self._data) else None

    def setCurrentIndex(self, index: int):
        if 0 <= index < len(self._buttons):
            was_blocked = self.signalsBlocked()
            self._buttons[index].setChecked(True)
            if not was_blocked:
                self._on_clicked(index)

    def findData(self, data: object) -> int:
        for i, item_data in enumerate(self._data):
            if item_data == data:
                return i
        return -1


class ShortcutMessageInput(MessageInput):
    """支持 Ctrl+Enter / Cmd+Enter 快捷发送的多行消息输入框。"""

    submitted = Signal()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class PageHeaderBar(QWidget):
    """统一页面头部模块：主标题 + 副标题 + 右侧快捷操作槽 + 帮助按钮。"""

    def __init__(
        self,
        title: str,
        description: str,
        help_text: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(3)
        heading = QLabel(title)
        heading.setObjectName("heading")
        left.addWidget(heading)
        left.addWidget(make_caption(description))
        layout.addLayout(left, 1)

        self.right_layout = QHBoxLayout()
        self.right_layout.setSpacing(8)
        layout.addLayout(self.right_layout)

        if help_text:
            help_btn = QPushButton("?")
            help_btn.setFixedSize(28, 28)
            help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            help_btn.setStyleSheet("border-radius:14px;padding:0;font-weight:700;")
            help_btn.setToolTip("查看本页使用指南")
            help_btn.clicked.connect(
                lambda: QMessageBox.information(self, f"{title} · 使用指南", help_text)
            )
            layout.addWidget(help_btn)

    def add_action_widget(self, widget: QWidget):
        self.right_layout.addWidget(widget)


class ConsultationBrowser(QTextBrowser):
    """支持双击锚点跳转到对应经验库条目的富文本对话视图。"""

    jump_requested = Signal(str, str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("conversation")
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)

    def mouseDoubleClickEvent(self, event):
        pos = event.pos()
        anchor = self.anchorAt(pos)
        if not anchor:
            cursor = self.cursorForPosition(pos)
            fmt = cursor.charFormat()
            if fmt.isAnchor() and fmt.anchorHref().startswith("distillr-jump:"):
                anchor = fmt.anchorHref()
            else:
                block_text = cursor.block().text()
                match = re.search(
                    r"distillr-jump://([a-zA-Z0-9\-_]+)/([a-zA-Z0-9\-_]+)", block_text
                )
                if match:
                    anchor = f"distillr-jump://{match.group(1)}/{match.group(2)}"
        if anchor and anchor.startswith("distillr-jump://"):
            target = anchor[len("distillr-jump://") :]
            if "/" in target:
                lib_id, exp_id = target.split("/", 1)
                self.jump_requested.emit(lib_id, exp_id)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)


def show_source_details(view: QTextBrowser, url: QUrl):
    if url.scheme() == "distillr-source":
        detail = QUrl.fromPercentEncoding(bytes(url.toEncoded()).split(b":", 1)[1])
        QMessageBox.information(view, "经验库引用", detail)


def render_welcome(view: QTextBrowser, title: str, description: str, tips: list[str] | None = None):
    tips_html = ""
    if tips:
        items = "".join(
            f'<li style="margin-bottom:6px;color:#46588d;">{t}</li>' for t in tips
        )
        tips_html = (
            '<div style="background:#f4f5fa;border:1px solid #e0e4ef;border-radius:8px;'
            'padding:12px 16px;margin-top:16px;">'
            '<p style="color:#303d72;font-weight:600;margin:0 0 6px 0;font-size:13px;">快速上手流程</p>'
            f'<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.6;">{items}</ul>'
            "</div>"
        )
    view.setHtml(
        f'<div style="margin-top:20px;">'
        f'<p style="color:#303d72;font-size:24px;font-weight:700;line-height:1.4;margin-bottom:8px;">{title}</p>'
        f'<p style="color:#656d82;font-size:14px;line-height:1.75;">{description}</p>'
        f"{tips_html}</div>"
    )


def append_transcript(view: QTextBrowser, role: str, text: str):
    """与原版完全兼容的对话渲染器，保持色彩与引用锚点行为一致。"""
    color = "#3b4d89" if role == "assistant" else "#68718a"
    name = "助教" if role == "assistant" else "你"
    background = "#ffffff" if role == "assistant" else "#f0f3fa"
    if role == "assistant":
        document = QTextDocument()
        document.setDefaultFont(view.font())
        features = (
            QTextDocument.MarkdownFeature.MarkdownDialectGitHub
            | QTextDocument.MarkdownFeature.MarkdownNoHTML
        )
        document.setMarkdown(text, features)
        cursor = QTextCursor(document)
        images = []
        block = document.begin()
        while block.isValid():
            block_cursor = QTextCursor(block)
            block_format = block.blockFormat()
            block_format.setLineHeight(
                145, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
            )
            block_format.setBottomMargin(8)
            block_cursor.setBlockFormat(block_format)
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    images.append((fragment.position(), fragment.length()))
                iterator += 1
            block = block.next()
        for position, length in reversed(images):
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText("[图片未显示]")
        source_blocks = []
        block = document.begin()
        while block.isValid():
            if block.text().startswith("经验库引用：") and "distillr-jump:" not in block.text():
                source_blocks.append((block.position(), block.length() - 1, block.text()))
            elif block.text().startswith("综合建议："):
                source_blocks.append((block.position(), block.length() - 1, block.text()))
            block = block.next()
        for position, length, detail in reversed(source_blocks):
            cursor = QTextCursor(document)
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            style = QTextCharFormat()
            style.setForeground(QColor("#52689b"))
            style.setBackground(QColor("#edf2fb"))
            if detail.startswith("经验库引用："):
                style.setAnchor(True)
                style.setAnchorHref(
                    "distillr-source:"
                    + bytes(QUrl.toPercentEncoding(detail)).decode("ascii")
                )
                cursor.insertText("经验库引用 · 查看来源详情", style)
            else:
                cursor.mergeCharFormat(style)

        block = document.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid():
                    fmt = fragment.charFormat()
                    if fmt.isAnchor() and fmt.anchorHref().startswith("distillr-jump:"):
                        fmt.setForeground(QColor("#2d5ba3"))
                        fmt.setFontUnderline(True)
                        fmt.setFontWeight(QFont.Weight.DemiBold)
                        fmt.setToolTip("双击可跳转进经验库查看条目详情")
                        c = QTextCursor(document)
                        c.setPosition(fragment.position())
                        c.setPosition(
                            fragment.position() + fragment.length(),
                            QTextCursor.MoveMode.KeepAnchor,
                        )
                        c.setCharFormat(fmt)
                iterator += 1
            block = block.next()
        view.append(
            f'<p style="color:{color};font-size:12px;font-weight:600;margin-top:20px;margin-bottom:6px;">{name}</p>'
        )
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertBlock(QTextBlockFormat())
        cursor.insertFragment(QTextDocumentFragment(document))
        cursor.insertBlock(QTextBlockFormat())
        view.setTextCursor(cursor)
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        return
    safe = html.escape(text).replace("\n", "<br>")
    view.append(
        f'<p style="color:{color};font-size:12px;font-weight:600;margin-top:20px;margin-bottom:6px;">{name}</p>'
        f'<table width="100%" cellspacing="0" cellpadding="12" bgcolor="{background}"><tr><td>'
        f'<p style="color:#303650;white-space:pre-wrap;line-height:1.65;">{safe}</p>'
        '</td></tr></table><p style="font-size:4px;"> </p>'
    )
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
