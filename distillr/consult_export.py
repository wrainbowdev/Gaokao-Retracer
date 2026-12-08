"""咨询消息选择与本地文档导出。"""

from pathlib import Path
import re

from PySide6.QtCore import QIODevice, QMarginsF, QSaveFile, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .errors import UserError
from .privacy import redact


def consultation_markdown(messages):
    parts = ["# 学习咨询"]
    for message in messages:
        role = "助教回答" if message["role"] == "assistant" else "我的问题"
        text = redact(message["text"])
        if message["role"] == "user":
            # 问题原文作为普通文字显示，避免被解释成标题、链接或 HTML。
            text = re.sub(r"([\\`*_{}\[\]<>()#+.!|~>\-])", r"\\\1", text)
            text = text.replace("\n", "  \n")
        parts.append(f"## {role}\n\n{text}")
    return "\n\n---\n\n".join(parts) + "\n"


def export_consultation(path: Path, messages):
    markdown = consultation_markdown(messages)
    output = QSaveFile(str(path))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise UserError("无法写入导出文件，请检查保存位置和文件权限。")
    try:
        if path.suffix.lower() == ".pdf":
            document = QTextDocument()
            document.setMarkdown(markdown, QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                                 QTextDocument.MarkdownFeature.MarkdownNoHTML)
            # 不读取回答中的远程或本地图片。
            images = []
            block = document.begin()
            while block.isValid():
                iterator = block.begin()
                while not iterator.atEnd():
                    fragment = iterator.fragment()
                    if fragment.isValid() and fragment.charFormat().isImageFormat():
                        images.append((fragment.position(), fragment.length()))
                    iterator += 1
                block = block.next()
            cursor = QTextCursor(document)
            for position, length in reversed(images):
                cursor.setPosition(position)
                cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText("[图片未显示]")
            font = document.defaultFont()
            font.setPointSize(11)
            document.setDefaultFont(font)
            writer = QPdfWriter(output)
            writer.setTitle("学习咨询")
            writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            writer.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
            document.print_(writer)
            del writer
        else:
            data = markdown.encode("utf-8")
            if output.write(data) != len(data):
                raise UserError("导出文件写入不完整，请检查磁盘空间后重试。")
        if not output.commit():
            raise UserError("导出文件保存失败，请检查磁盘空间和文件权限。")
    except Exception:
        output.cancelWriting()
        raise


class ConsultExportDialog(QDialog):
    def __init__(self, messages, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择导出学习咨询")
        self.resize(760, 620)
        self.messages = [dict(item) for item in messages
                         if item.get("role") in {"user", "assistant"} and item.get("text")]
        self.checks = []
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("勾选要导出的问题和助教回答，按对话顺序保存。"))
        layout.addWidget(QLabel("导出文件会遮盖联系方式、API 密钥和本地路径，请在分享前检查内容。"))
        actions = QHBoxLayout()
        for title, checked in (("全选", True), ("取消全选", False)):
            control = QPushButton(title)
            control.clicked.connect(lambda unused=False, value=checked: self.select_all(value))
            actions.addWidget(control)
        self.count_label = QLabel()
        actions.addWidget(self.count_label, 1)
        layout.addLayout(actions)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        rows = QVBoxLayout(body)
        for index, message in enumerate(self.messages, 1):
            check = QCheckBox(f"{index}. {'助教回答' if message['role'] == 'assistant' else '我的问题'}")
            check.toggled.connect(self.update_count)
            self.checks.append(check)
            rows.addWidget(check)
            text = QLabel(message["text"])
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            text.setContentsMargins(24, 0, 8, 16)
            rows.addWidget(text)
        rows.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        footer = QHBoxLayout()
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        footer.addStretch()
        self.export_button = QPushButton("导出所选")
        self.export_button.setObjectName("primary")
        self.export_button.clicked.connect(self.save_selected)
        footer.addWidget(self.export_button)
        layout.addLayout(footer)
        self.update_count()

    def select_all(self, checked):
        for check in self.checks:
            check.setChecked(checked)

    def update_count(self):
        count = sum(check.isChecked() for check in self.checks)
        self.count_label.setText(f"已选择 {count} / {len(self.checks)} 条")
        self.export_button.setEnabled(count > 0)

    def save_selected(self):
        selected = [message for message, check in zip(self.messages, self.checks) if check.isChecked()]
        if not selected:
            return
        name, selected_filter = QFileDialog.getSaveFileName(
            self, "导出学习咨询", "学习咨询.md", "Markdown (*.md);;PDF (*.pdf)")
        if not name:
            return
        path = Path(name)
        suffix = ".pdf" if selected_filter == "PDF (*.pdf)" else ".md"
        if path.suffix.lower() != suffix:
            path = path.with_suffix(suffix) if path.suffix.lower() in {".md", ".pdf"} else Path(str(path) + suffix)
            if path.exists() and QMessageBox.question(
                    self, "覆盖文件", "该文件已存在，是否覆盖？") != QMessageBox.StandardButton.Yes:
                return
        try:
            export_consultation(path, selected)
        except (OSError, UserError):
            QMessageBox.warning(self, "导出失败", "无法保存导出文件，请检查文件权限和磁盘空间后重试。")
            return
        QMessageBox.information(self, "已导出", f"已导出 {len(selected)} 条消息。\n{path}")
