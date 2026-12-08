from __future__ import annotations

import argparse
import copy
import html
import json
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import (QFont, QFontDatabase, QDesktopServices, QTextCharFormat, QTextBlockFormat,
                           QTextCursor, QTextDocument, QTextDocumentFragment, QColor)
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QSplitter, QInputDialog, QGridLayout, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from .api import ModelClient, ModelConfig
from . import __version__
from .dialogs import (BatchImageDialog, ExperienceEditorDialog, ExperienceEditorWidget,
                      ExportDialog, ImageDialog, JsonEditor, MergeLibrariesDialog,
                      SplitLibraryDialog)
from .errors import UserError
from .library import (TOPICS, add_contributor, atomic_json, fingerprint, format_size,
                      library_filename, load_library, load_library_snapshot, merge_libraries,
                      new_library, read_json, remove_entries, save_library, split_library, touch,
                      validate_experience)
from .media import prepare_images
from .privacy import describe_finding, redact, redact_object, scan
from .workflows import ContributionSession, consult
from .workspace import CredentialStore, Workspace
from .diagnostics import Diagnostics
from .interview import select_questions

from .theme import STYLE, EmptyHint, MessageInput, nav_icon
from .consult_export import ConsultExportDialog


class Job(QThread):
    success = Signal(object)
    failure = Signal(str)

    def __init__(self, action, parent=None):
        super().__init__(parent)
        self.action = action

    def run(self):
        try:
            self.success.emit(self.action())
        except UserError as exc:
            self.failure.emit(str(exc))
        except Exception:
            # 禁止把第三方异常正文、请求体和密钥打印到用户界面或日志。
            self.failure.emit("操作未完成，请检查文件或设置后重试。")


def button(text, action, primary=False):
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(action)
    return widget


def caption(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("subtitle")
    return label


def page(title, description):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(28, 25, 28, 20)
    layout.setSpacing(12)
    heading = QLabel(title)
    heading.setObjectName("heading")
    title_row = QHBoxLayout()
    title_row.addWidget(heading, 1)
    if title != "关于":
        help_button = QPushButton("?")
        help_button.setFixedSize(28, 28)
        help_button.setStyleSheet("border-radius:14px;padding:0;font-weight:600;")
        help_button.setToolTip("使用提示")
        hints = {
            "学习咨询": "先加载经验库并选择来源，再输入问题。助教可能先询问你的情况。可比较多人经验，或按已知信息直接给建议。",
            "贡献经验": "填写化名和经验库名称，开始整理。选择聊天、本人分享或回答提问。聊天支持每批20张；可全选、裁切和遮挡。助教会补问关键缺口及未覆盖主题，可跳过或结束访谈，随后审核草稿。",
            "经验库": "可将经验库 JSON 文件拖入此页面，文件会移至工作目录的 libraries 文件夹。加载后勾选条目，支持全选与取消全选。可以修改内容、检查隐私，再审核导出；原始资料不随经验库分发。",
            "模型与设置": "填写 API key、服务地址与模型名称，应用设置或检查连接。输出上限控制单轮长度。已有本地工作目录继续沿用。"}
        help_button.clicked.connect(lambda: QMessageBox.information(widget, title + " · 使用提示", hints[title]))
        title_row.addWidget(help_button)
    layout.addLayout(title_row)
    layout.addWidget(caption(description))
    return widget, layout


def section(text):
    label = QLabel(text)
    label.setObjectName("sectionTitle")
    return label


def welcome(view, title, description):
    view.setHtml(f'<div style="margin-top:32px;">'
                 f'<p style="color:#303d72;font-size:25px;font-weight:600;line-height:1.4;">{title}</p>'
                 f'<p style="color:#68718a;font-size:14px;line-height:1.8;">{description}</p></div>')


class ConsultationBrowser(QTextBrowser):
    jump_requested = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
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
                match = re.search(r"distillr-jump://([a-zA-Z0-9\-_]+)/([a-zA-Z0-9\-_]+)", block_text)
                if match:
                    anchor = f"distillr-jump://{match.group(1)}/{match.group(2)}"
        if anchor and anchor.startswith("distillr-jump://"):
            target = anchor[len("distillr-jump://"):]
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


def transcript(view: QTextBrowser, role: str, text: str):
    color = "#3b4d89" if role == "assistant" else "#68718a"
    name = "助教" if role == "assistant" else "你"
    background = "#ffffff" if role == "assistant" else "#f0f3fa"
    if role == "assistant":
        document = QTextDocument()
        document.setDefaultFont(view.font())
        features = (QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                    QTextDocument.MarkdownFeature.MarkdownNoHTML)
        document.setMarkdown(text, features)
        # 不加载模型提供的图片（包括本地文件和远程资源）。
        cursor = QTextCursor(document)
        images = []
        block = document.begin()
        while block.isValid():
            block_cursor = QTextCursor(block)
            block_format = block.blockFormat()
            block_format.setLineHeight(145, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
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
            # 兼容旧版仅带“经验库引用：”且未带超链接的纯文本块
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
                style.setAnchorHref("distillr-source:" + bytes(QUrl.toPercentEncoding(detail)).decode("ascii"))
                cursor.insertText("经验库引用 · 查看来源详情", style)
            else:
                cursor.mergeCharFormat(style)

        # 为带有 distillr-jump:// 跳转链接的锚点设置高亮与双击提示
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
                        c.setPosition(fragment.position() + fragment.length(), QTextCursor.MoveMode.KeepAnchor)
                        c.setCharFormat(fmt)
                iterator += 1
            block = block.next()
        view.append(f'<p style="color:{color};font-size:12px;font-weight:600;margin-top:22px;margin-bottom:8px;">{name}</p>')
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertBlock(QTextBlockFormat())
        cursor.insertFragment(QTextDocumentFragment(document))
        cursor.insertBlock(QTextBlockFormat())
        view.setTextCursor(cursor)
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        return
    safe = html.escape(text).replace("\n", "<br>")
    view.append(f'<p style="color:{color};font-size:12px;font-weight:600;margin-top:22px;margin-bottom:8px;">{name}</p>'
                f'<table width="100%" cellspacing="0" cellpadding="12" bgcolor="{background}"><tr><td>'
                f'<p style="color:#303650;white-space:pre-wrap;line-height:1.65;">{safe}</p>'
                '</td></tr></table><p style="font-size:4px;"> </p>')
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())


class MainWindow(QMainWindow):
    def __init__(self, workspace: Workspace):
        super().__init__()
        self.workspace = workspace
        self.diagnostics = Diagnostics(workspace.root)
        self.setWindowTitle("Gaokao-Retracer · 学习经验助教")
        self.resize(1280, 860)
        self.setMinimumSize(1080, 720)
        self.libraries: dict[str, tuple[Path, dict]] = {}
        self.contribution = None
        self.consult_session = None
        self.job = None
        self.client = ModelClient(ModelConfig())
        self.client.diagnostics = self.diagnostics
        self.setStyleSheet(STYLE)
        central = QWidget()
        central.setObjectName("surface")
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(196)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 30, 16, 22)
        identity = QHBoxLayout()
        identity.setSpacing(10)
        mark = QLabel("G")
        mark.setObjectName("brandMark")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(40, 42)
        identity.addWidget(mark)
        brand = QLabel("Gaokao-\nRetracer")
        brand.setObjectName("brand")
        identity.addWidget(brand)
        identity.addStretch()
        side.addLayout(identity)
        tagline = QLabel("把经历变成可用的方法")
        tagline.setObjectName("tagline")
        side.addWidget(tagline)
        side.addSpacing(30)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        for index, title in enumerate(["学习咨询", "贡献经验", "经验库", "模型与设置", "关于"]):
            self.nav.addItem(QListWidgetItem(nav_icon(index), title))
        side.addWidget(self.nav)
        footer = QLabel(f"高中学习经验\n\nv{__version__}")
        footer.setObjectName("tagline")
        side.addWidget(footer)
        row.addWidget(sidebar)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.build_consult()
        self.build_contribute()
        self.build_libraries()
        self.build_settings()
        self.build_about()
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.load_preferences()
        self.refresh_all()
        self.statusBar().showMessage("准备就绪")

    def guarded(self, action):
        try:
            return action()
        except UserError as exc:
            self.diagnostics.event("operation_failure", code="operation_failed")
            QMessageBox.warning(self, "尚未完成", str(exc))
        except OSError:
            QMessageBox.warning(self, "文件操作失败", "请检查文件权限和磁盘空间。")

    def run_job(self, action, success):
        if self.job and self.job.isRunning():
            return
        self.stack.setEnabled(False)
        self.statusBar().showMessage("正在处理…")
        job = Job(action, self)
        self.job = job

        def finished(result):
            self.stack.setEnabled(True)
            try:
                success(result)
            except UserError as exc:
                QMessageBox.warning(self, "结果尚未应用", str(exc))
            except OSError:
                QMessageBox.warning(self, "保存未完成", "请检查文件权限；本地工作资料仍然保留。")
            self.show_usage()

        def failed(message):
            self.diagnostics.event("operation_failure", code="operation_failed")
            self.stack.setEnabled(True)
            QMessageBox.warning(self, "操作未完成", message)
            self.show_usage()
        def cleanup():
            if self.job is job:
                self.job = None
            job.deleteLater()
        # 普通 Python 闭包没有 QObject 接收者上下文，必须显式排队到主线程。
        job.success.connect(finished, Qt.ConnectionType.QueuedConnection)
        job.failure.connect(failed, Qt.ConnectionType.QueuedConnection)
        job.finished.connect(cleanup, Qt.ConnectionType.QueuedConnection)
        job.start()

    def show_usage(self):
        usage = self.client.usage
        self.statusBar().showMessage(f"本次启动：{usage['calls']} 次模型生成 · 输入 {usage['prompt_tokens']} / 输出 {usage['completion_tokens']} tokens")

    def load_preferences(self):
        try:
            prefs = self.workspace.preferences()
        except UserError:
            prefs = {}
        self.api_address.setText(prefs.get("base_url", "https://api.deepseek.com"))
        self.api_model.setText(prefs.get("model", "deepseek-flash"))
        limit = prefs.get("max_tokens", 16384)
        if ("reasoning_effort" not in prefs and limit == 2400) or limit == 8192:
            limit = 16384
        self.api_limit.setValue(limit)
        self.api_thinking.setChecked(prefs.get("thinking", True) if "reasoning_effort" in prefs else True)
        self.api_effort.setCurrentText(prefs.get("reasoning_effort", "high"))
        self.api_key.setText(CredentialStore.get())
        failures = 0
        for path in prefs.get("library_paths", []):
            try:
                self.add_library(Path(path))
            except UserError:
                failures += 1
        if failures:
            QTimer.singleShot(0, lambda: QMessageBox.information(self, "部分库未加载", f"{failures} 个经验库无法加载，请在经验库页面重新选择或修复。"))

    def preferences(self):
        return {"base_url": self.api_address.text().strip(), "model": self.api_model.text().strip(),
                "max_tokens": self.api_limit.value(), "thinking": self.api_thinking.isChecked(), "reasoning_effort": self.api_effort.currentText(),
                "library_paths": [str(p) for p, _ in self.libraries.values()]}

    def sync_client(self):
        key = self.api_key.text().strip()
        if not key:
            raise UserError("请先到“模型与设置”输入 API key。")
        self.client.config = ModelConfig(key, self.api_address.text().strip(),
            self.api_model.text().strip(), self.api_limit.value(), self.api_thinking.isChecked(), reasoning_effort=self.api_effort.currentText())
        self.workspace.save_preferences(self.preferences())

    def build_about(self):
        widget, layout = page("关于", "Gaokao-Retracer，让走过的学习经历成为后来者的参考。")
        content = QTextBrowser()
        content.setObjectName("conversation")
        content.setHtml(f"""
            <h2 style="color:#303d72;">Gaokao-Retracer</h2>
            <p>高中学习经验助教 · 版本 {__version__}</p>
            <p style="line-height:1.8;">从聊天记录、文字与访谈中整理经验，
            保留贡献者化名与来源，再结合你的具体情况提供学习建议。</p>
            <h3>如何使用</h3>
            <p>在“模型与设置”连接模型服务；在“贡献经验”导入资料或进行访谈；
            在“经验库”审核、整理与导出；在“学习咨询”选择来源并提出问题。</p>
            <h3>经验的适用范围</h3>
            <p>适用于学习方法、复习规划、时间安排、学习心态、选科与志愿经验，
            不提供具体题目解答。个人经验需要结合自己的情况调整。</p>
            <p>志愿填报内容来自贡献者的个人经历，院校、专业及当年招生信息请自行查询比对。</p>
            <h3>资料与模型服务</h3>
            <p>经验库和进度保存在本机。处理资料时，选定的文字与图片会发送到你配置的模型服务。
            分享经验库前请核对内容、来源及个人信息；分发文件包含整理后的经验，不包含原始聊天和访谈。</p>
            <p>项目更名前的本地工作目录与 Windows 凭据继续沿用，已有资料可直接使用。</p>
        """)
        layout.addWidget(content, 1)
        layout.addWidget(section("诊断日志"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(150)
        self.log_view.setPlainText(self.diagnostics.text())
        layout.addWidget(self.log_view)
        log_actions = QHBoxLayout()
        log_actions.addWidget(button("刷新日志", lambda: self.log_view.setPlainText(self.diagnostics.text())))
        log_actions.addWidget(button("导出日志", self.export_logs))
        log_actions.addWidget(caption("记录调用用量、处理状态和校验原因，不包含聊天正文、图片或密钥。"), 1)
        layout.addLayout(log_actions)
        self.stack.addWidget(widget)

    def selection_buttons(self, view, table=False):
        row = QHBoxLayout()
        row.setSpacing(5)
        def apply(checked):
            state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            if table:
                for i in range(self.entries.rowCount()):
                    self.entries.item(i, 0).setCheckState(state)
            else:
                for i in range(view.count()):
                    item = view.item(i)
                    if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                        item.setCheckState(state)
        row.addWidget(button("全选", lambda: apply(True)))
        row.addWidget(button("取消全选", lambda: apply(False)))
        return row

    def export_logs(self):
        name, _ = QFileDialog.getSaveFileName(self, "导出诊断日志", "Gaokao-Retracer-诊断日志.jsonl", "日志 (*.jsonl)")
        if name:
            self.guarded(lambda: self.diagnostics.export(name))

    def load_contributor_profile(self):
        key, person_id = self.target_library.currentData(), self.target_person.currentData()
        if key in self.libraries and person_id:
            data = self.libraries[key][1]
            person = next(c for c in data["contributors"] if c["id"] == person_id)
            self.alias.setText(person["alias"])
            self.library_title.setText(data["title"])
            self.year.setValue(person.get("graduation_year") or 0)
            self.subjects.setText("，".join(person.get("subjects", [])))

    def rename_contribution(self):
        def rename():
            key = self.target_library.currentData()
            if key in self.libraries:
                path = self.libraries[key][0]
                person_id = self.target_person.currentData()
            elif self.contribution:
                path = self.contribution.library_path
                person_id = self.contribution.state["contributor_id"]
            else:
                self.statusBar().showMessage("名称将在开始整理时保存")
                return
            before, expected = load_library_snapshot(path)
            after = copy.deepcopy(before)
            title, alias = self.library_title.text().strip(), self.alias.text().strip()
            if title:
                after["title"] = title
            if person_id and alias:
                person = next(c for c in after["contributors"] if c["id"] == person_id)
                if person["alias"] != alias:
                    person["alias"] = alias
                    for entry in after["experiences"]:
                        if entry["contributor_id"] == person_id:
                            entry["revision"] += 1
                            entry["review"] = {"status": "draft", "reviewed_at": None}
            if after != before:
                touch(after)
                self.save_revision(path, before, after, expected)
            self.statusBar().showMessage("经验库与贡献者名称已保存")
        self.guarded(rename)

    def update_interview_status(self):
        if not self.contribution:
            return
        control = self.contribution.state.get("interview_control", {})
        covered = control.get("covered", [])
        selected = [t for t,c in self.topic_checks.items() if c.isChecked()]
        pending = self.contribution.state.get("pending_material")
        if pending:
            self.interview_status.setText(f"资料尚待整理 · 下次回答将结合原来 {len(pending['images'])} 个图片片段重读")
            return
        prefix = "已收尾" if control.get("finished") else "访谈进行中"
        self.interview_status.setText(f"{prefix} · 已覆盖 {len(set(covered) & set(selected))}/{len(selected)} 类经验")

    def skip_interview(self):
        def skip():
            if not self.contribution:
                raise UserError("请先开始整理。")
            state = self.contribution.state
            if state.get("pending_material"):
                raise UserError("这批图片仍待确认或整理。请回答资料相关问题，或结束访谈保存进度；不会跳转到通用主题。")
            state["interview_topics"] = [t for t,c in self.topic_checks.items() if c.isChecked()]
            questions = select_questions(state, load_library(self.contribution.library_path), [], "跳过")
            reply = "已跳过本轮问题。\n" + ("\n".join(questions) if questions else "本次访谈已收尾，可以查看草稿。")
            state["history"].extend([{"role": "user", "text": "跳过本轮问题"}, {"role": "assistant", "text": reply}])
            state["pending_questions"] = questions
            state["input_kind"] = "interview" if questions else "text"
            state["material_mode"] = "interview" if questions else self.material_mode.currentData()
            self.workspace.save_session(state)
            transcript(self.contribution_log, "assistant", reply)
            self.input_kind.setCurrentIndex(1 if questions else 0)
            self.update_interview_status()
        self.guarded(skip)

    def finish_interview(self):
        def finish():
            if not self.contribution:
                raise UserError("请先开始整理。")
            self._save_contribution_progress()
            state = self.contribution.state
            state.setdefault("interview_control", {}).update(finished=True, reason="manual")
            state["pending_questions"] = []
            self.workspace.save_session(state)
            self.diagnostics.event("interview_finished", code="manual")
            self.update_interview_status()
            transcript(self.contribution_log, "assistant", "访谈已结束，草稿与尚未发送的文字已保存。可到经验库检查、审核导出，或稍后补充新经历。")
            self.nav.setCurrentRow(2)
        self.guarded(finish)

    def select_next_materials(self):
        if not self.contribution:
            return
        if self.contribution.state.get("pending_material"):
            QMessageBox.information(self, "先完成当前资料", "当前这批图片仍待整理，请先回答资料相关问题。")
            return
        done = {p for source in self.contribution.state.get("sources", []) for p in source.get("images", [])}
        selected = 0
        first = None
        for i in range(self.materials.count()):
            item = self.materials.item(i)
            choose = item.data(Qt.ItemDataRole.UserRole) not in done and selected < 20
            item.setCheckState(Qt.CheckState.Checked if choose else Qt.CheckState.Unchecked)
            if choose:
                selected += 1
                if first is None:
                    first = item
        if first:
            self.materials.setCurrentItem(first)
            self.materials.scrollToItem(first)
        self.send_consent.setChecked(False)
        self.statusBar().showMessage(f"已选择下一批 {selected} 个未处理片段" if selected else "导入的片段均已处理")

    def update_material_count(self, *_):
        count = sum(self.materials.item(i).checkState() == Qt.CheckState.Checked for i in range(self.materials.count()))
        self.material_count.setText(f"已选 {count} 个片段 / 每批最多 20 个")

    def batch_images(self):
        def process():
            if not self.contribution:
                raise UserError("请先开始整理并导入图片。")
            paths = [Path(self.materials.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.materials.count())
                     if self.materials.item(i).checkState() == Qt.CheckState.Checked]
            if not paths:
                raise UserError("请先勾选需要统一处理的片段。")
            dialog = BatchImageDialog(paths, self.workspace.root / "materials", self)
            if dialog.exec():
                replacements = dict(zip(map(str, paths), map(str, dialog.result)))
                state = self.contribution.state
                state["materials"] = [replacements.get(p, p) for p in state.get("materials", [])]
                self.workspace.save_session(state)
                self.refresh_materials()
                for i in range(self.materials.count()):
                    item = self.materials.item(i)
                    if item.data(Qt.ItemDataRole.UserRole) in replacements.values():
                        item.setCheckState(Qt.CheckState.Checked)
                self.send_consent.setChecked(False)
                self.statusBar().showMessage("批量处理完成，请预览新片段")
        self.guarded(process)

    def build_settings(self):
        widget, page_layout = page("模型与设置", "配置模型服务与本地工作目录。")
        body = QWidget()
        body.setObjectName("surface")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        card = QFrame()
        card.setObjectName("card")
        form = QFormLayout(card)
        form.setContentsMargins(24, 24, 24, 24)
        form.setSpacing(18)
        form.addRow(section("模型连接"))
        form.addRow(caption("填写服务地址、模型名称与 API key。"))
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("输入 API key")
        keyrow = QHBoxLayout()
        keyrow.addWidget(self.api_key)
        keyrow.addWidget(button("从本地文件读取", self.read_key_file))
        form.addRow("API key", keyrow)
        self.api_address = QLineEdit("https://api.deepseek.com")
        form.addRow("服务地址", self.api_address)
        self.api_model = QLineEdit("deepseek-flash")
        form.addRow("模型名称", self.api_model)
        self.api_limit = QSpinBox()
        self.api_limit.setRange(256, 64000)
        self.api_limit.setSingleStep(512)
        self.api_limit.setValue(16384)
        form.addRow("单次输出上限", self.api_limit)
        form.addRow(section("使用与存储"))
        self.api_thinking = QCheckBox("启用思考模式（DeepSeek）")
        self.api_effort = QComboBox()
        self.api_effort.addItems(["low", "high", "max"])
        self.api_effort.setCurrentText("high")
        self.api_thinking.toggled.connect(self.api_effort.setEnabled)
        form.addRow("", self.api_thinking)
        form.addRow("思考强度", self.api_effort)
        form.addRow(caption("思考过程也计入输出上限；复杂资料若被截断，可提高上限或减少本批片段。"))
        self.remember_key = QCheckBox("将密钥保存到 Windows 凭据存储")
        form.addRow("", self.remember_key)
        actions = QHBoxLayout()
        actions.addWidget(button("应用设置", self.apply_settings, True))
        actions.addWidget(button("检查连接与图片能力", self.check_connection))
        forget = button("移除已保存的密钥", lambda: self.guarded(self.forget_key))
        forget.setObjectName("quiet")
        actions.addWidget(forget)
        form.addRow("", actions)
        layout.addWidget(card)
        self.connection_note = caption("检查服务连接及模型的图片支持情况。")
        layout.addWidget(self.connection_note)
        layout.addStretch()
        layout.addWidget(caption("私有工作目录：" + str(self.workspace.root)))
        layout.addWidget(button("打开私有工作目录", self.open_workspace))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        page_layout.addWidget(scroll, 1)
        self.stack.addWidget(widget)

    def read_key_file(self):
        filename, _ = QFileDialog.getOpenFileName(self, "选择仅含 API key 的文本文件", "", "文本文件 (*.txt);;所有文件 (*)")
        if not filename:
            return
        def read():
            if Path(filename).stat().st_size > 4096:
                raise UserError("密钥文件过大；请选择只包含密钥的短文本文件。")
            key = Path(filename).read_text(encoding="utf-8-sig").strip()
            if not key or any(c.isspace() for c in key):
                raise UserError("密钥文件应只包含一行 API key。")
            self.api_key.setText(key)
            self.statusBar().showMessage("已读取 API key")
        self.guarded(read)

    def apply_settings(self):
        def save():
            self.sync_client()
            if self.remember_key.isChecked():
                CredentialStore.set(self.api_key.text().strip())
            self.statusBar().showMessage("设置已应用")
        self.guarded(save)

    def forget_key(self):
        CredentialStore.delete()
        self.remember_key.setChecked(False)
        self.api_key.clear()
        self.client.config.api_key = ""
        self.statusBar().showMessage("已移除保存的密钥")

    def check_connection(self):
        def start():
            self.sync_client()
            def ready(models):
                current = next((m for m in models if m.get("id") == self.client.config.model), None)
                if not current:
                    raise UserError("连接成功，但未找到所选模型；请检查模型名称。")
                modalities = current.get("input_modalities")
                vision = "支持图片" if modalities and "image" in modalities else "未声明图片能力，发送图片前需自行确认"
                self.connection_note.setText("连接成功 · " + vision + "")
            self.run_job(self.client.list_models, ready)
        self.guarded(start)

    def build_consult(self):
        widget, layout = page("学习咨询", "聊聊你遇到的困难，一起找到适合当下的学习方法。")
        top = QHBoxLayout()
        self.consult_mode = QComboBox()
        self.consult_mode.addItems(["综合所选来源", "比较所选贡献者"])
        top.addWidget(self.consult_mode)
        top.addStretch()
        top.addWidget(button("选择导出", self.export_consult))
        top.addWidget(button("恢复咨询", self.resume_consult))
        top.addWidget(button("新咨询", self.new_consult))
        layout.addLayout(top)
        split = QSplitter()
        split.setHandleWidth(16)
        self.consult_log = ConsultationBrowser()
        self.consult_log.setObjectName("conversation")
        self.consult_log.setOpenLinks(False)
        self.consult_log.setOpenExternalLinks(False)
        self.consult_log.jump_requested.connect(self.jump_to_library_entry)
        self.consult_log.anchorClicked.connect(lambda url: self.handle_consult_anchor(url))
        welcome(self.consult_log, "把问题说具体，<br>方法才更适合你。",
                "从最困扰你的一件事开始。<br>我会先了解你的情况，再结合学长学姐的经验给出建议。<br><br>"
                "建议会标注资料来源；缺少经验依据时，也会明确说明。")
        split.addWidget(self.consult_log)
        source_panel = QFrame()
        source_panel.setObjectName("sourcePanel")
        source_panel.setMinimumWidth(220)
        source_panel.setMaximumWidth(260)
        sources = QVBoxLayout(source_panel)
        sources.setContentsMargins(16, 18, 16, 16)
        sources.setSpacing(12)
        sources.addWidget(section("参考的经验"))
        sources.addWidget(caption("只使用已审核的条目"))
        self.consult_sources = QListWidget()
        self.consult_sources.setObjectName("sourceList")
        self.source_hint = EmptyHint(self.consult_sources, "还没有经验来源\n\n在经验库页面加载的库会自动显示在这里；\n也可在此加载经验库 JSON。")
        sources.addWidget(self.consult_sources)
        sources.addLayout(self.selection_buttons(self.consult_sources))
        sources.addWidget(button("加载经验库", self.import_library))
        sources.addWidget(caption("经验库页面已加载的库会自动显示。\n勾选来源后使用已审核条目。"))
        split.addWidget(source_panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([700, 240])
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)
        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        suggestions.addWidget(caption("可以从这里开始"))
        for text in ("数学怎么提升？", "作业太多怎么办？", "怎么安排复习？"):
            shortcut = button(text, lambda checked=False, value=text: self.prefill_question(value))
            shortcut.setObjectName("suggestion")
            suggestions.addWidget(shortcut)
        suggestions.addStretch()
        layout.addLayout(suggestions)
        composer = QFrame()
        composer.setObjectName("composer")
        editor = QVBoxLayout(composer)
        editor.setContentsMargins(14, 10, 12, 10)
        editor.setSpacing(6)
        self.question = MessageInput()
        self.question.setPlaceholderText("说说你的问题，也可以补充年级、目前情况和想达到的目标…")
        self.question.setFixedHeight(65)
        editor.addWidget(self.question)
        actions = QHBoxLayout()
        actions.addWidget(caption("先交流情况，再给出建议"), 1)
        skip = button("先按已知信息给建议", lambda: self.send_consult(skip=True))
        skip.setObjectName("quiet")
        actions.addWidget(skip)
        actions.addWidget(button("发送问题", self.send_consult, True))
        editor.addLayout(actions)
        layout.addWidget(composer)
        self.stack.addWidget(widget)

    def export_consult(self):
        history = self.consult_session.get("history", []) if self.consult_session else []
        if not history:
            QMessageBox.information(self, "暂无可导出内容", "请先完成一轮学习咨询，再选择导出问题和回答。")
            return
        ConsultExportDialog(history, self).exec()

    def handle_consult_anchor(self, url: QUrl):
        raw = url.toString()
        if raw.startswith("distillr-jump://"):
            target = raw[len("distillr-jump://"):]
            if "/" in target:
                lib_id, exp_id = target.split("/", 1)
                self.statusBar().showMessage(f"提示：双击条目即可直接跳转至经验库查看 [{exp_id}] 详情", 4000)
        elif url.scheme() == "distillr-source":
            show_source_details(self.consult_log, url)

    def jump_to_library_entry(self, library_id: str, entry_id: str):
        if library_id not in self.libraries:
            for p in (self.workspace.root / "libraries").glob("*.json"):
                try:
                    data = read_json(p)
                    if data.get("library_id") == library_id:
                        self.add_library(p)
                        self.refresh_all()
                        break
                except Exception:
                    continue

        self.nav.setCurrentRow(2)

        target_row = -1
        for row in range(self.library_list.count()):
            item = self.library_list.item(row)
            if item and item.data(Qt.ItemDataRole.UserRole) == library_id:
                target_row = row
                break
        if target_row >= 0:
            self.library_list.setCurrentRow(target_row)

        target_entry_row = -1
        for row in range(self.entries.rowCount()):
            item = self.entries.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == entry_id:
                target_entry_row = row
                break
        if target_entry_row >= 0:
            self.entries.selectRow(target_entry_row)
            cell = self.entries.item(target_entry_row, 1)
            if cell:
                self.entries.scrollToItem(cell)
            self.show_entry_editor(entry_id)
            self.statusBar().showMessage(f"已跳转至经验条目：{entry_id}")
        else:
            self.statusBar().showMessage(f"已切换至经验库，未找到对应条目：{entry_id}")

    def prefill_question(self, text):
        existing = self.question.toPlainText().strip()
        self.question.setPlainText((existing + "\n" if existing else "") + text)
        self.question.setFocus()
        cursor = self.question.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.question.setTextCursor(cursor)

    def new_consult(self):
        self.consult_session = self.workspace.new_session("consult", sources=[], compare=False)
        self.consult_log.clear()
        transcript(self.consult_log, "assistant", "你想解决什么学习问题？可以先说最困扰你的一个。资料和咨询进度保存在本机。")
        self.question.clear()

    def resume_consult(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择咨询进度", str(self.workspace.root / "sessions"), "会话 (*.json)")
        if not path:
            return
        def restore():
            session = self.workspace.load_session(Path(path))
            if session["mode"] != "consult":
                raise UserError("这不是咨询进度，请在贡献经验页恢复访谈。")
            self.consult_session = session
            self.consult_log.clear()
            for item in session["history"]:
                transcript(self.consult_log, item["role"], item["text"])
            selected = {tuple(key) for key in session.get("sources", [])}
            for index in range(self.consult_sources.count()):
                item = self.consult_sources.item(index)
                item.setCheckState(Qt.CheckState.Checked if tuple(item.data(Qt.ItemDataRole.UserRole)) in selected else Qt.CheckState.Unchecked)
            self.consult_mode.setCurrentIndex(1 if session.get("compare") else 0)
            self.question.setPlainText(session.get("pending_message", ""))
        self.guarded(restore)

    def selected_sources(self):
        return {tuple(self.consult_sources.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(self.consult_sources.count())
                if self.consult_sources.item(i).checkState() == Qt.CheckState.Checked}

    def send_consult(self, checked=False, *, skip=False):
        def start():
            self.sync_client()
            message = self.question.toPlainText().strip()
            if skip:
                message = (message + "\n" if message else "") + "请先按目前已知信息给临时建议，明确必要假设，我暂时跳过其他问题。"
            if not message:
                raise UserError("请输入问题或补充信息。")
            if not self.consult_session:
                self.new_consult()
            selected = self.selected_sources()
            compare = self.consult_mode.currentIndex() == 1
            if compare and len(selected) < 2:
                raise UserError("比较模式请至少选择两位贡献者。")
            # 每轮重新读取：外部 agent 删除或修订后立即生效。
            libraries = [load_library(path) for path, _ in self.libraries.values()]
            session = self.consult_session
            session["sources"] = [list(p) for p in sorted(selected)]
            session["compare"] = compare
            session["pending_message"] = redact(message)
            self.workspace.save_session(session)
            transcript(self.consult_log, "user", redact(message))
            self.question.clear()

            def done(result):
                answer, metadata = result
                session["history"].extend([{"role": "user", "text": redact(message)},
                    {"role": "assistant", "text": answer, "sources": metadata["sources"], "action": metadata["action"]}])
                session["last_sources"] = metadata["sources"]
                session.pop("pending_message", None)
                self.workspace.save_session(session)
                transcript(self.consult_log, "assistant", answer)
            self.run_job(lambda: consult(self.client, libraries, session["history"], message,
                                         contributors=selected, compare=compare), done)
        self.guarded(start)

    def build_contribute(self):
        widget, layout = page("贡献经验", "把走过的弯路与有效的方法，整理成下一位同学能用的经验。")
        profile = QFrame()
        profile.setObjectName("card")
        profile_layout = QVBoxLayout(profile)
        profile_layout.setContentsMargins(16, 12, 16, 12)
        profile_layout.setSpacing(8)
        setup = QHBoxLayout()
        self.target_library = QComboBox()
        self.target_library.setMinimumWidth(170)
        self.target_library.currentIndexChanged.connect(self.refresh_people)
        self.target_person = QComboBox()
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("贡献者化名")
        self.alias.setMaximumWidth(150)
        self.year = QSpinBox()
        self.year.setRange(0, 2200)
        self.year.setSpecialValueText("未知")
        self.year.setValue(0)
        self.year.setMinimumWidth(120)
        self.year.setMaximumWidth(145)
        self.year.setToolTip("高考年份，未知时保留 0")
        self.subjects = QLineEdit()
        self.subjects.setPlaceholderText("选科，逗号分隔")
        self.library_title = QLineEdit()
        self.library_title.setPlaceholderText("自定经验库名称")
        self.library_title.setMaximumWidth(220)
        self.target_person.currentIndexChanged.connect(self.load_contributor_profile)
        setup.addWidget(self.target_library)
        setup.addWidget(self.target_person)
        setup.addWidget(self.alias)
        setup.addStretch()
        setup.addWidget(button("开始整理", self.start_contribution, True))
        setup.addWidget(button("恢复进度", self.resume_contribution))
        profile_layout.addLayout(setup)
        background = QHBoxLayout()
        background.addWidget(QLabel("高考年份"))
        background.addWidget(self.year)
        background.addWidget(QLabel("选科"))
        background.addWidget(self.subjects, 1)
        background.addWidget(QLabel("库名"))
        background.addWidget(self.library_title)
        background.addWidget(button("保存名称", self.rename_contribution))
        profile_layout.addLayout(background)
        self.speaker = QComboBox()
        self.speaker.setEditable(True)
        self.speaker.addItems(["让助教根据内容判断", "右侧发言者", "左侧发言者", "文字中明确标注的贡献者"])
        self.input_kind = QComboBox()
        self.input_kind.addItem("补充资料", "text")
        self.input_kind.addItem("回答访谈", "interview")
        self.input_kind.hide()
        self.material_mode = QComboBox()
        self.material_mode.addItem("聊天记录 / 截图", "chat")
        self.material_mode.addItem("本人文字分享", "self")
        self.material_mode.addItem("回答助教提问", "interview")
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("提供什么内容"))
        mode_row.addWidget(self.material_mode)
        self.mode_note = caption("")
        mode_row.addWidget(self.mode_note, 1)
        self.speaker_toggle = QCheckBox("补充说话者线索")
        mode_row.addWidget(self.speaker_toggle)
        self.speaker_details = QFrame()
        speakerrow = QHBoxLayout(self.speaker_details)
        speakerrow.setContentsMargins(0, 0, 0, 0)
        speakerrow.addWidget(QLabel("聊天里哪位是经验提供者？"))
        speakerrow.addWidget(self.speaker, 1)
        self.speaker_details.hide()
        layout.addWidget(profile)
        layout.addLayout(mode_row)
        layout.addWidget(self.speaker_details)
        progress = QHBoxLayout()
        self.interview_status = caption("访谈覆盖六类经验，可随时跳过或收尾。")
        progress.addWidget(self.interview_status, 1)
        progress.addWidget(button("访谈范围", lambda: self.topic_panel.setVisible(not self.topic_panel.isVisible())))
        progress.addWidget(button("跳过本轮问题", self.skip_interview))
        progress.addWidget(button("结束访谈", self.finish_interview))
        layout.addLayout(progress)
        self.topic_panel = QFrame()
        topic_layout = QGridLayout(self.topic_panel)
        self.topic_checks = {}
        for i, (key, title) in enumerate(TOPICS.items()):
            check = QCheckBox(title)
            check.setChecked(True)
            self.topic_checks[key] = check
            topic_layout.addWidget(check, i//3, i%3)
        topic_layout.addWidget(button("全选", lambda: [c.setChecked(True) for c in self.topic_checks.values()]), 0, 3)
        topic_layout.addWidget(button("取消全选", lambda: [c.setChecked(False) for c in self.topic_checks.values()]), 1, 3)
        self.topic_panel.hide()
        layout.addWidget(self.topic_panel)
        split = QSplitter()
        split.setHandleWidth(16)
        split.setChildrenCollapsible(False)
        left = QFrame()
        left.setObjectName("sourcePanel")
        left.setMinimumWidth(220)
        left.setMaximumWidth(260)
        materials = QVBoxLayout(left)
        materials.setContentsMargins(14, 14, 14, 14)
        materials.addWidget(section("原始资料"))
        materials.addWidget(button("导入截图或 PDF", self.import_media))
        self.materials = QListWidget()
        self.materials.setObjectName("sourceList")
        self.materials_hint = EmptyHint(self.materials, "支持长截图和 PDF\n也可以在下方粘贴文字。")
        self.materials.itemDoubleClicked.connect(self.preview_image)
        materials.addWidget(self.materials)
        self.material_count = caption("已选 0 个片段 / 每批最多 20 个")
        materials.addWidget(self.material_count)
        self.materials.itemChanged.connect(self.update_material_count)
        materials.addLayout(self.selection_buttons(self.materials))
        materials.addWidget(button("选择下一批（最多20个）", self.select_next_materials))
        materials.addWidget(button("批量裁切 / 遮挡", self.batch_images))
        materials.addWidget(button("预览 / 遮挡当前片段", self.preview_image))
        materials.addWidget(caption("每批最多选 20 段，默认选首段。\n双击预览，检查后再发送。"))
        self.materials_panel = QScrollArea()
        self.materials_panel.setWidgetResizable(True)
        self.materials_panel.setFrameShape(QFrame.Shape.NoFrame)
        self.materials_panel.setMinimumWidth(220)
        self.materials_panel.setMaximumWidth(280)
        self.materials_panel.setWidget(left)
        split.addWidget(self.materials_panel)
        self.contribution_log = QTextBrowser()
        self.contribution_log.setOpenLinks(False)
        self.contribution_log.anchorClicked.connect(lambda url: show_source_details(self.contribution_log, url))
        self.contribution_log.setObjectName("conversation")
        self.contribution_log.setOpenExternalLinks(False)
        welcome(self.contribution_log, "从一段经历开始。", "先填写化名，点击“开始整理”。<br>选择聊天记录、本人文字分享，或回答助教提问。<br><br>助教会整理已有信息，再追问缺少的部分；进度可随时保存。")
        split.addWidget(self.contribution_log)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)
        composer = QFrame()
        composer.setObjectName("composer")
        editor = QVBoxLayout(composer)
        editor.setContentsMargins(14, 8, 12, 10)
        editor.setSpacing(6)
        self.material_text = MessageInput()
        self.material_text.setPlaceholderText("粘贴一段经历，或回答助教的问题。也可只选图片。每批最多 12000 字。")
        self.material_text.setFixedHeight(58)
        editor.addWidget(self.material_text)
        self.send_consent = QCheckBox("已检查本批资料，允许发送到所配置的模型服务")
        editor.addWidget(self.send_consent)
        actions = QHBoxLayout()
        actions.addWidget(button("导入文字文件", self.import_text))
        actions.addWidget(button("保存进度 / 暂停", self.pause_contribution))
        actions.addStretch()
        actions.addWidget(button("提炼 / 继续访谈", self.process_contribution, True))
        editor.addLayout(actions)
        layout.addWidget(composer)
        self.material_mode.currentIndexChanged.connect(self.update_material_mode)
        self.input_kind.currentIndexChanged.connect(self.follow_interview_mode)
        self.speaker_toggle.toggled.connect(lambda checked: self.speaker_details.setVisible(checked and self.material_mode.currentData() == "chat"))
        self.update_material_mode()
        self.stack.addWidget(widget)

    def update_material_mode(self):
        mode = self.material_mode.currentData()
        self.input_kind.blockSignals(True)
        self.input_kind.setCurrentIndex(1 if mode == "interview" else 0)
        self.input_kind.blockSignals(False)
        self.speaker_toggle.setVisible(mode == "chat")
        self.speaker_details.setVisible(mode == "chat" and self.speaker_toggle.isChecked())
        self.materials_panel.setVisible(mode == "chat")
        notes = {"chat": "助教先识别说话者，分不清时再向你确认。",
                 "self": "直接分享自己的做法、背景与效果。",
                 "interview": "直接回答右侧助教的问题，无需选择说话者。"}
        self.mode_note.setText(notes[mode])
        self.material_text.setPlaceholderText({"chat": "粘贴聊天文字，或从左侧导入截图 / PDF。",
            "self": "例如：我高三时数学计算经常丢分，后来尝试了……",
            "interview": "在这里回答助教刚才的问题。"}[mode])

    def follow_interview_mode(self):
        if self.input_kind.currentData() == "interview":
            self.material_mode.setCurrentIndex(2)
        elif self.material_mode.currentData() == "interview":
            self.material_mode.setCurrentIndex(0)

    def contribution_speaker_hint(self):
        if self.input_kind.currentData() == "interview":
            return "本轮是贡献者本人对助教问题的回答，无需判断聊天位置。"
        if self.material_mode.currentData() == "self":
            return "全文为贡献者本人的文字自述。"
        return self.speaker.currentText()

    def refresh_people(self):
        if not hasattr(self, "target_person"):
            return
        self.target_person.clear()
        self.target_person.addItem("新贡献者", None)
        key = self.target_library.currentData()
        if key in self.libraries:
            for person in self.libraries[key][1]["contributors"]:
                self.target_person.addItem(person["alias"], person["id"])

    def start_contribution(self):
        def start():
            key = self.target_library.currentData()
            if key in self.libraries:
                path = self.libraries[key][0]
                data, expected = load_library_snapshot(path)
            else:
                data = new_library(self.library_title.text().strip() or (self.alias.text().strip() or "学习") + "的经验库")
                path = self.workspace.root / "libraries" / library_filename(data["title"], data["library_id"])
                expected = None
            person_id = self.target_person.currentData()
            if person_id:
                person = next((c for c in data["contributors"] if c["id"] == person_id), None)
                if person is None:
                    raise UserError("贡献者已变化，请重新加载经验库。")
            else:
                alias = self.alias.text().strip()
                if not alias:
                    raise UserError("请先填写贡献者化名。")
                year = self.year.value() or None
                if year and year < 1900:
                    raise UserError("请填写四位高考年份，或设为未知。")
                subjects = [s.strip() for s in self.subjects.text().replace("，", ",").split(",") if s.strip()]
                person = add_contributor(data, alias, year, subjects)
                touch(data)
                save_library(path, data, expected=expected, check_conflict=True)
            state = self.workspace.new_session("contribute", filename_title=data["title"], library_path=str(path),
                contributor_id=person["id"], speaker_hint=self.contribution_speaker_hint(),
                pending_questions=[], materials=[], unsent_text="", sources=[],
                input_kind=self.input_kind.currentData(), material_mode=self.material_mode.currentData(),
                speaker_selection=self.speaker.currentText(),
                interview_topics=[t for t, c in self.topic_checks.items() if c.isChecked()])
            self.contribution = ContributionSession(self.workspace, state)
            self.library_title.setText(data["title"])
            self.libraries[data["library_id"]] = (path, data)
            self.materials.clear()
            self.material_text.clear()
            self.contribution_log.clear()
            transcript(self.contribution_log, "assistant", f"现在整理 {person['alias']} 的经验。你想先分享哪类经历？可以导入资料、讲一个具体例子，或让我逐步提问。进度会自动保存在本机。")
            self.refresh_all()
            self.target_library.setCurrentIndex(self.target_library.findData(data["library_id"]))
            self.target_person.setCurrentIndex(self.target_person.findData(person["id"]))
            self.update_interview_status()
        self.guarded(start)

    def resume_contribution(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择贡献者访谈进度", str(self.workspace.root / "sessions"), "会话 (*.json)")
        if not path:
            return
        def restore():
            state = self.workspace.load_session(Path(path))
            if state["mode"] != "contribute":
                raise UserError("这不是贡献者访谈进度。")
            library_path = Path(state["library_path"])
            self.add_library(library_path, replace=True)
            data = load_library(library_path)
            if state["contributor_id"] not in {c["id"] for c in data["contributors"]}:
                raise UserError("该贡献者已从经验库删除，不能继续此访谈。")
            self.contribution = ContributionSession(self.workspace, state)
            self.contribution.recover_pending_images(data)
            self.library_title.setText(data["title"])
            person = next(c for c in data["contributors"] if c["id"] == state["contributor_id"])
            self.alias.setText(person["alias"])
            for topic, check in self.topic_checks.items():
                check.setChecked(topic in state.get("interview_topics", list(TOPICS)))
            self.update_interview_status()
            self.contribution_log.clear()
            for item in state["history"]:
                transcript(self.contribution_log, item["role"], item["text"])
            transcript(self.contribution_log, "assistant", "已恢复保存的访谈，可继续回答未完成的问题，或补充新资料。")
            self.speaker.setCurrentText(state.get("speaker_selection", state.get("speaker_hint", "让助教根据内容判断")))
            self.material_mode.setCurrentIndex(max(0, self.material_mode.findData(state.get("material_mode", "chat"))))
            self.input_kind.setCurrentIndex(self.input_kind.findData(
                state.get("input_kind", "interview" if state.get("pending_questions") else "text")))
            self.material_text.setPlainText(state.get("unsent_text", ""))
            self.refresh_materials()
            self.refresh_all()
            self.target_library.setCurrentIndex(self.target_library.findData(data["library_id"]))
            self.target_person.setCurrentIndex(self.target_person.findData(state["contributor_id"]))
        self.guarded(restore)

    def refresh_materials(self):
        self.materials.clear()
        self.update_material_count()
        if not self.contribution:
            return
        state = self.contribution.state
        done = {path for source in state.get("sources", []) for path in source.get("images", [])}
        missing = 0
        for index, name in enumerate(state.get("materials", []), 1):
            if not Path(name).is_file():
                missing += 1
                continue
            item = QListWidgetItem(("✓ " if name in done else "") + f"片段 {index:03d}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            if name in done:
                item.setToolTip("本访谈已处理；重新选择发送会产生请求")
            self.materials.addItem(item)
        if self.materials.count():
            self.materials.setCurrentRow(0)
        if missing:
            transcript(self.contribution_log, "assistant", f"有 {missing} 个私有片段已移动或删除，可重新导入需要的资料。")

    def import_media(self):
        if not self.contribution:
            QMessageBox.information(self, "先建立访谈", "请先填写化名并开始整理，或恢复已有进度。")
            return
        path, _ = QFileDialog.getOpenFileName(self, "导入长截图或截图 PDF", "", "图片或 PDF (*.png *.jpg *.jpeg *.webp *.gif *.pdf)")
        if not path:
            return
        def done(paths):
            self.contribution.state.setdefault("materials", []).extend(str(p) for p in paths)
            self.workspace.save_session(self.contribution.state)
            self.refresh_materials()
            start = self.materials.count() - len(paths)
            self.materials.item(start).setCheckState(Qt.CheckState.Checked)
            self.materials.setCurrentRow(start)
            self.send_consent.setChecked(False)
            self.material_mode.setCurrentIndex(0)
            self.input_kind.setCurrentIndex(0)
            transcript(self.contribution_log, "assistant", f"本地生成 {len(paths)} 个片段，尚未发送。默认只勾选首段；请预览并遮挡后选择本批资料。")
        self.run_job(lambda: prepare_images(Path(path), self.workspace.root / "materials"), done)

    def preview_image(self, _=None):
        item = self.materials.currentItem()
        if item:
            dialog = ImageDialog(Path(item.data(Qt.ItemDataRole.UserRole)), self)
            dialog.exec()
            self.send_consent.setChecked(False)

    def import_text(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入文字或聊天文本", "", "文字 (*.txt *.md)")
        if not path:
            return
        def read():
            if Path(path).stat().st_size > 1024 * 1024:
                raise UserError("文字文件超过 1 MB，请拆分后导入。")
            try:
                content = Path(path).read_text(encoding="utf-8-sig")
            except UnicodeError:
                raise UserError("请将文字另存为 UTF-8 编码后导入。") from None
            self.material_text.setPlainText(redact(content))
            self.send_consent.setChecked(False)
            self.input_kind.setCurrentIndex(0)
        self.guarded(read)

    def _save_contribution_progress(self):
        if not self.contribution:
            raise UserError("当前没有需要保存的访谈。")
        state = self.contribution.state
        state["unsent_text"] = redact(self.material_text.toPlainText())
        state["speaker_hint"] = self.contribution_speaker_hint()
        state["material_mode"] = self.material_mode.currentData()
        state["speaker_selection"] = self.speaker.currentText()
        state["input_kind"] = self.input_kind.currentData()
        state["interview_topics"] = [t for t,c in self.topic_checks.items() if c.isChecked()]
        self.workspace.save_session(state)

    def pause_contribution(self):
        def save():
            self._save_contribution_progress()
            self.statusBar().showMessage("进度已保存，可关闭程序；下次通过“恢复进度”继续")
            path = self.workspace.session_path(self.contribution.state["id"])
            QMessageBox.information(self, "进度已保存", f"进度和未发送的文字已保存。可以继续整理或关闭程序；下次点击“恢复进度”并选择此文件：\n{path}")
        self.guarded(save)

    def process_contribution(self):
        def start():
            if not self.contribution:
                raise UserError("请先开始整理或恢复进度。")
            if not self.send_consent.isChecked():
                raise UserError("请先检查本批资料，并勾选允许发送到模型服务。")
            self.sync_client()
            text = self.material_text.toPlainText().strip()
            images = [Path(self.materials.item(i).data(Qt.ItemDataRole.UserRole))
                      for i in range(self.materials.count())
                      if self.material_mode.currentData() == "chat" and self.materials.item(i).checkState() == Qt.CheckState.Checked]
            if len(images) > 20:
                raise UserError("每批最多选择 20 个片段，请分批处理以控制消耗。")
            state = self.contribution.state
            state["speaker_hint"] = self.contribution_speaker_hint()
            state["material_mode"] = self.material_mode.currentData()
            state["speaker_selection"] = self.speaker.currentText()
            state["unsent_text"] = redact(text)
            state["input_kind"] = self.input_kind.currentData()
            state["interview_topics"] = [t for t,c in self.topic_checks.items() if c.isChecked()]
            self.workspace.save_session(state)
            session = self.contribution
            def done(result):
                reply, _ = result
                transcript(self.contribution_log, "user", redact(text) if text else f"[本批 {len(images)} 个图片片段]")
                transcript(self.contribution_log, "assistant", reply)
                self.material_text.clear()
                state["unsent_text"] = ""
                self.input_kind.setCurrentIndex(1 if state.get("pending_questions") else 0)
                state["input_kind"] = self.input_kind.currentData()
                self.workspace.save_session(state)
                self.refresh_materials()
                self.update_interview_status()
                self.send_consent.setChecked(False)
                self.add_library(session.library_path, replace=True)
                self.refresh_all()
            self.run_job(lambda: session.process(self.client, text=text, images=images), done)
        self.guarded(start)

    def build_libraries(self):
        widget, layout = page("经验库", "每一条经验都有出处。先核对内容与隐私，再把它分享出去。")
        self.library_page = widget
        layout.addWidget(caption("将经验库 JSON 文件拖入此页即可添加，原文件将移入工作目录的 libraries 文件夹保存。"))
        actions = QHBoxLayout()
        actions.addWidget(button("加载经验库", self.import_library, True))
        actions.addWidget(button("合并经验库", self.merge_libraries_dialog))
        actions.addWidget(button("分离经验库", self.split_library_dialog))
        actions.addWidget(button("重新加载当前库", self.reload_library))
        actions.addWidget(button("移除当前加载", self.unload_library))
        actions.addStretch()
        actions.addWidget(button("打开工作目录", self.open_workspace))
        layout.addLayout(actions)
        split = QSplitter()
        split.setHandleWidth(16)
        self.library_list = QListWidget()
        self.library_list.setMinimumWidth(220)
        self.library_list.setMaximumWidth(300)
        self.library_hint = EmptyHint(self.library_list, "还没有加载经验库\n\n拖入经验库 JSON 文件或点击加载，\n也可前往“贡献经验”创建。")
        self.library_list.currentRowChanged.connect(self.show_entries)
        split.addWidget(self.library_list)
        right = QWidget()
        entries_layout = QVBoxLayout(right)
        entries_layout.setContentsMargins(0, 0, 0, 0)
        self.library_note = caption("尚未加载经验库。可先在“贡献经验”创建。")
        entries_header = QHBoxLayout()
        entries_header.addWidget(self.library_note, 1)
        entries_header.addLayout(self.selection_buttons(self.entries if hasattr(self, "entries") else None, table=True))
        entries_layout.addLayout(entries_header)

        self.entry_splitter = QSplitter(Qt.Orientation.Vertical)
        self.entry_splitter.setHandleWidth(8)

        self.entries = QTableWidget(0, 5)
        self.entries.setHorizontalHeaderLabels(["选择", "经验", "贡献者", "主题", "状态"])
        self.entries.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.entries.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.entries.setShowGrid(False)
        self.entries.setAlternatingRowColors(True)
        self.entries.verticalHeader().setDefaultSectionSize(48)
        self.entries_hint = EmptyHint(self.entries, "这里会显示提炼后的经验\n\n点击单条经验可展开查看与手动修改；勾选条目可进行导出或分离。")
        self.entries.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.entries.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.entries.verticalHeader().setVisible(False)
        self.entries.setColumnWidth(0, 55)
        self.entries.setColumnWidth(2, 100)
        self.entries.setColumnWidth(3, 95)
        self.entries.setColumnWidth(4, 85)
        self.entries.cellClicked.connect(self.on_entry_clicked)
        self.entries.cellDoubleClicked.connect(self.on_entry_double_clicked)
        self.entry_splitter.addWidget(self.entries)

        self.entry_editor_container = QWidget()
        self.entry_editor_layout = QVBoxLayout(self.entry_editor_container)
        self.entry_editor_layout.setContentsMargins(0, 8, 0, 0)
        self.entry_editor_widget = None
        self.entry_editor_container.hide()
        self.entry_splitter.addWidget(self.entry_editor_container)
        self.entry_splitter.setCollapsible(0, False)
        self.entry_splitter.setCollapsible(1, True)

        entries_layout.addWidget(self.entry_splitter, 1)

        controls = QHBoxLayout()
        controls.addWidget(button("修改完整库 JSON", self.edit_library))
        controls.addWidget(button("编辑单条经验", self.edit_selected_entry))
        controls.addWidget(button("检查隐私", self.check_privacy))
        controls.addWidget(button("本地遮盖联系方式", self.redact_library))
        delete = button("删除所选", self.delete_selected)
        delete.setObjectName("danger")
        controls.addWidget(delete)
        controls.addStretch()
        controls.addWidget(button("审核并导出所选", self.export_selected, True))
        split.addWidget(right)
        split.setChildrenCollapsible(False)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)
        layout.addLayout(controls)
        for target in [widget, *widget.findChildren(QWidget)]:
            target.setAcceptDrops(True)
        QApplication.instance().installEventFilter(self)
        self.stack.addWidget(widget)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            if isinstance(watched, QWidget) and (watched is self.library_page or self.library_page.isAncestorOf(watched)):
                urls = event.mimeData().urls()
                valid = bool(urls) and all(
                    url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() == ".json"
                    and Path(url.toLocalFile()).is_file() for url in urls)
                if valid:
                    event.setDropAction(Qt.DropAction.CopyAction)
                    event.accept()
                    if event.type() == QEvent.Type.Drop:
                        self.drop_libraries([Path(url.toLocalFile()) for url in urls])
                else:
                    event.ignore()
                return True
        return super().eventFilter(watched, event)

    def drop_libraries(self, paths):
        failures = []
        imported = 0
        for path in paths:
            try:
                data = load_library(path)
                if data["library_id"] in self.libraries:
                    raise UserError("此库已加载，请先移除当前加载再导入；源文件未移动。")
                destination = self.workspace.move_library(path)
                self.add_library(destination)
                imported += 1
            except (UserError, OSError) as exc:
                reason = str(exc) if isinstance(exc, UserError) else "文件操作失败，请检查文件权限。"
                failures.append(f"{path.name}：{reason}")
        self.refresh_all()
        self.guarded(lambda: self.workspace.save_preferences(self.preferences()))
        self.statusBar().showMessage(f"已添加 {imported} 个经验库，保存在 {self.workspace.root / 'libraries'}")
        if failures:
            QMessageBox.warning(self, "部分文件未添加", "\n\n".join(failures))

    def add_library(self, path: Path, *, replace=False):
        path = path.resolve()
        data = load_library(path)
        key = data["library_id"]
        if key in self.libraries and not replace:
            oldpath, old = self.libraries[key]
            if oldpath != path:
                raise UserError(f"此库已加载（当前版本 {old['revision']}，所选版本 {data['revision']}）。请先移除当前加载，再选择要使用的版本；不会重复计数。")
        self.libraries[key] = (path, data)

    def import_library(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择经验库 JSON（不是会话进度）", str(self.workspace.root / "libraries"), "经验库 (*.json)")
        if path:
            self.guarded(lambda: self._import_library(Path(path)))

    def _import_library(self, path):
        self.add_library(path)
        self.refresh_all()
        self.workspace.save_preferences(self.preferences())

    def current_library(self):
        item = self.library_list.currentItem()
        if not item:
            raise UserError("请先选择经验库。")
        key = item.data(Qt.ItemDataRole.UserRole)
        path = self.libraries[key][0]
        data, self._current_fingerprint = load_library_snapshot(path)
        self.libraries[key] = (path, data)
        return path, data

    def reload_library(self):
        self.guarded(lambda: (self.current_library(), self.refresh_all()))

    def unload_library(self):
        item = self.library_list.currentItem()
        if item:
            self.libraries.pop(item.data(Qt.ItemDataRole.UserRole), None)
            self.refresh_all()
            self.workspace.save_preferences(self.preferences())

    def refresh_all(self):
        target_key = self.target_library.currentData()
        person_id = self.target_person.currentData()
        previous = self.library_list.currentItem()
        previous_key = previous.data(Qt.ItemDataRole.UserRole) if previous else None
        self.library_list.blockSignals(True)
        self.library_list.clear()
        self.target_library.blockSignals(True)
        self.target_library.clear()
        self.target_library.addItem("新建个人经验库", None)
        old_source_states = {tuple(self.consult_sources.item(i).data(Qt.ItemDataRole.UserRole)):
            self.consult_sources.item(i).checkState() for i in range(self.consult_sources.count())}
        self.consult_sources.clear()
        selected_row = 0
        for index, (key, (path, data)) in enumerate(self.libraries.items()):
            size_str = format_size(path)
            item = QListWidgetItem(f"{data['title']}\nv{data['revision']} · {len(data['experiences'])} 条经验 · {size_str}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(f"{path}\n占用存储空间：{size_str}")
            self.library_list.addItem(item)
            if key == previous_key:
                selected_row = index
            self.target_library.addItem(data["title"], key)
            for person in data["contributors"]:
                count = sum(e["review"]["status"] == "reviewed" and e["contributor_id"] == person["id"] for e in data["experiences"])
                source = QListWidgetItem(f"{person['alias']} · {count} 条已审核\n{person['graduation_year'] or '年份未知'} · {data['title']}")
                source.setData(Qt.ItemDataRole.UserRole, (key, person["id"]))
                source.setFlags(source.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                source.setCheckState(old_source_states.get((key, person["id"]), Qt.CheckState.Checked))
                self.consult_sources.addItem(source)
        self.target_library.setCurrentIndex(max(0, self.target_library.findData(target_key)))
        self.target_library.blockSignals(False)
        self.refresh_people()
        self.target_person.setCurrentIndex(max(0, self.target_person.findData(person_id)))
        self.library_list.blockSignals(False)
        if self.library_list.count():
            self.library_list.setCurrentRow(selected_row)
        else:
            self.entries.setRowCount(0)
            self.library_note.setText("经验内容")
            self.hide_entry_editor()

    def show_entries(self, _=None):
        self.hide_entry_editor()
        item = self.library_list.currentItem()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        path, data = self.libraries[key]
        size_str = format_size(path)
        self.library_note.setText(f"{data['title']} · v{data['revision']} · 占用空间：{size_str}\n{path}")
        people = {c["id"]: c for c in data["contributors"]}
        self.entries.setRowCount(len(data["experiences"]))
        for row, entry in enumerate(data["experiences"]):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Unchecked)
            check.setData(Qt.ItemDataRole.UserRole, entry["id"])
            self.entries.setItem(row, 0, check)
            for col, text in enumerate([entry["title"], people[entry["contributor_id"]]["alias"], TOPICS[entry["topic"]],
                    "已审核" if entry["review"]["status"] == "reviewed" else "草稿"], 1):
                cell = QTableWidgetItem(redact(text))
                cell.setToolTip(entry["id"] + "\n" + "\n".join(entry["open_questions"]))
                self.entries.setItem(row, col, cell)

    def on_entry_clicked(self, row, col):
        entry_item = self.entries.item(row, 0)
        if not entry_item:
            return
        entry_id = entry_item.data(Qt.ItemDataRole.UserRole)
        self.show_entry_editor(entry_id)

    def on_entry_double_clicked(self, row, col):
        entry_item = self.entries.item(row, 0)
        if not entry_item:
            return
        entry_id = entry_item.data(Qt.ItemDataRole.UserRole)
        self.pop_out_entry_editor(entry_id)

    def show_entry_editor(self, entry_id):
        item = self.library_list.currentItem()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in self.libraries:
            return
        path, data = self.libraries[key]
        entry = next((e for e in data["experiences"] if e["id"] == entry_id), None)
        if not entry:
            return

        if self.entry_editor_widget:
            self.entry_editor_layout.removeWidget(self.entry_editor_widget)
            self.entry_editor_widget.deleteLater()
            self.entry_editor_widget = None

        self.entry_editor_widget = ExperienceEditorWidget(
            entry,
            data,
            on_save=self.save_single_entry,
            on_close=self.hide_entry_editor,
            on_pop_out=lambda: self.pop_out_entry_editor(entry_id),
            parent=self.entry_editor_container,
        )
        self.entry_editor_layout.addWidget(self.entry_editor_widget)
        self.entry_editor_container.show()
        current_sizes = self.entry_splitter.sizes()
        total_h = sum(current_sizes) or 600
        if len(current_sizes) > 1 and current_sizes[1] == 0:
            self.entry_splitter.setSizes([int(total_h * 0.45), int(total_h * 0.55)])

    def hide_entry_editor(self):
        if hasattr(self, "entry_editor_container"):
            self.entry_editor_container.hide()
            if hasattr(self, "entry_splitter"):
                total_h = sum(self.entry_splitter.sizes()) or 600
                self.entry_splitter.setSizes([total_h, 0])

    def pop_out_entry_editor(self, entry_id):
        path, data = self.current_library()
        entry = next((e for e in data["experiences"] if e["id"] == entry_id), None)
        if not entry:
            return
        dialog = ExperienceEditorDialog(entry, data, self)
        if dialog.exec() and dialog.result:
            self.save_single_entry(dialog.result)

    def edit_selected_entry(self):
        def edit():
            row = self.entries.currentRow()
            if row < 0:
                raise UserError("请在列表中选择要编辑的经验。")
            entry_id = self.entries.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.pop_out_entry_editor(entry_id)
        self.guarded(edit)

    def save_single_entry(self, updated_entry):
        def save():
            path, before = self.current_library()
            expected = self._current_fingerprint
            after = copy.deepcopy(before)
            found = False
            for i, e in enumerate(after["experiences"]):
                if e["id"] == updated_entry["id"]:
                    updated_entry["revision"] = e["revision"] + 1
                    after["experiences"][i] = updated_entry
                    found = True
                    break
            if not found:
                raise UserError("未在当前经验库中找到要修改的经验。")
            touch(after)
            self.save_revision(path, before, after, expected)
            self.statusBar().showMessage(f"已保存经验修改：{updated_entry.get('title', '')}")
            self.show_entry_editor(updated_entry["id"])
        self.guarded(save)

    def merge_libraries_dialog(self):
        def do_merge():
            dialog = MergeLibrariesDialog(self.libraries, self.workspace.root / "libraries", self)
            if not dialog.exec() or not dialog.result:
                return
            merged_data, title = dialog.result
            new_path = self.workspace.root / "libraries" / library_filename(title, merged_data["library_id"])
            save_library(new_path, merged_data)
            self.add_library(new_path)
            self.refresh_all()
            self.workspace.save_preferences(self.preferences())
            for r in range(self.library_list.count()):
                if self.library_list.item(r).data(Qt.ItemDataRole.UserRole) == merged_data["library_id"]:
                    self.library_list.setCurrentRow(r)
                    break
            QMessageBox.information(
                self,
                "合并成功",
                f"已成功合并生成新经验库：{title}\n\n"
                f"包含 {len(merged_data['experiences'])} 条经验与 {len(merged_data['contributors'])} 位贡献者。\n"
                f"保存位置：{new_path}"
            )
        self.guarded(do_merge)

    def split_library_dialog(self):
        def do_split():
            if not self.libraries:
                raise UserError("当前尚未加载任何经验库，无法进行分离。")
            item = self.library_list.currentItem()
            curr_id = item.data(Qt.ItemDataRole.UserRole) if item else None
            preselected = self.selected_entries()
            dialog = SplitLibraryDialog(self.libraries, curr_id, preselected_entry_ids=preselected, parent=self)
            if not dialog.exec() or not dialog.result:
                return
            new_lib, updated_source, remove_from_source, source_key = dialog.result
            new_title = new_lib["title"]
            new_path = self.workspace.root / "libraries" / library_filename(new_title, new_lib["library_id"])
            save_library(new_path, new_lib)

            if remove_from_source and source_key in self.libraries:
                source_path, before_source = self.libraries[source_key]
                expected = fingerprint(source_path)
                touch(updated_source)
                self.save_revision(source_path, before_source, updated_source, expected)

            self.add_library(new_path)
            self.refresh_all()
            self.workspace.save_preferences(self.preferences())
            for r in range(self.library_list.count()):
                if self.library_list.item(r).data(Qt.ItemDataRole.UserRole) == new_lib["library_id"]:
                    self.library_list.setCurrentRow(r)
                    break
            QMessageBox.information(
                self,
                "分离成功",
                f"已成功分离生成新经验库：{new_title}\n\n"
                f"包含 {len(new_lib['experiences'])} 条经验与 {len(new_lib['contributors'])} 位贡献者。\n"
                f"{'已同步从源库中移除被分离条目。' if remove_from_source else '源库保持不变。'}\n"
                f"保存位置：{new_path}"
            )
        self.guarded(do_split)


    def selected_entries(self):
        return {self.entries.item(row, 0).data(Qt.ItemDataRole.UserRole) for row in range(self.entries.rowCount())
                if self.entries.item(row, 0).checkState() == Qt.CheckState.Checked}

    def save_revision(self, path: Path, before: dict, after: dict, expected: str):
        backup = self.workspace.root / "backups" / f"{before['library_id']}-v{before['revision']}.json"
        if not backup.exists():
            atomic_json(backup, before)
        save_library(path, after, expected=expected, check_conflict=True)
        self.libraries[after["library_id"]] = (path, after)
        self.refresh_all()

    def edit_library(self):
        def edit():
            path, before = self.current_library()
            expected = self._current_fingerprint
            dialog = JsonEditor(before, self)
            if dialog.exec():
                self.save_revision(path, before, dialog.result, expected)
        self.guarded(edit)

    def check_privacy(self):
        def check():
            _, data = self.current_library()
            findings = scan(data)
            message = "\n".join(describe_finding(data, f) for f in findings[:35]) if findings else "未发现规则能够识别的隐私线索。"
            QMessageBox.information(self, "隐私检查", message + "\n\n仍需人工检查真实姓名、原文残留及组合身份线索；不能保证绝无个人信息。")
        self.guarded(check)

    def redact_library(self):
        def apply():
            path, before = self.current_library()
            expected = self._current_fingerprint
            after = redact_object(before)
            if after == before:
                QMessageBox.information(self, "无需修改", "未发现可自动遮盖的直接联系方式或密钥。")
                return
            if QMessageBox.question(self, "应用本地遮盖", "将遮盖规则发现的直接联系方式、密钥和路径。仍需人工检查姓名及背景；修改后相关经验回到草稿。继续？") != QMessageBox.StandardButton.Yes:
                return
            for original, entry in zip(before["experiences"], after["experiences"]):
                if original != entry or before["contributors"] != after["contributors"]:
                    entry["revision"] += 1
                    entry["review"] = {"status": "draft", "reviewed_at": None}
            touch(after)
            self.save_revision(path, before, after, expected)
        self.guarded(apply)

    def delete_selected(self):
        def delete():
            path, before = self.current_library()
            expected = self._current_fingerprint
            selected = self.selected_entries()
            if not selected:
                raise UserError("请勾选要删除的经验。")
            if QMessageBox.question(self, "删除选定经验", f"删除 {len(selected)} 条经验及库内引用。私有历史、原始资料和备份仍保留，不会进入新分发包；彻底清理可交给本地 agent。继续？") != QMessageBox.StandardButton.Yes:
                return
            after = remove_entries(before, selected)
            self.save_revision(path, before, after, expected)
            QMessageBox.information(self, "已从当前库删除", "当前库和后续检索不再使用被删条目。私有会话、原始资料与备份未删除；已发出的旧文件也不会自动撤回。")
        self.guarded(delete)

    def export_selected(self):
        def export():
            path, before = self.current_library()
            expected = self._current_fingerprint
            selected = self.selected_entries()
            if not selected:
                raise UserError("请先勾选本批要审核导出的经验。")
            dialog = ExportDialog(before, selected, self)
            if not dialog.exec():
                return
            name, _ = QFileDialog.getSaveFileName(self, "另存净化后的分发库", library_filename(before["title"]), "经验库 (*.json)")
            if not name:
                return
            destination = Path(name).resolve()
            if destination in {p.resolve() for p, _ in self.libraries.values()}:
                raise UserError("分发包请另存新文件，不能覆盖当前加载的工作经验库。")
            if fingerprint(path) != expected:
                raise UserError("审核期间原库已改变，请重新加载并审核。")
            result = dialog.result
            save_library(destination, result)
            load_library(destination)
            reviewed = {e["id"]: e for e in result["experiences"]}
            updated = copy.deepcopy(before)
            for index, entry in enumerate(updated["experiences"]):
                if entry["id"] in reviewed:
                    approved = copy.deepcopy(reviewed[entry["id"]])
                    approved["relations"] = copy.deepcopy(entry["relations"])
                    updated["experiences"][index] = approved
            # 分发子集与完整工作库是两个不同快照，不能共用同一 revision。
            updated["revision"] = result["revision"]
            touch(updated)
            self.save_revision(path, before, updated, expected)
            QMessageBox.information(self, "已导出", f"已导出 {len(result['experiences'])} 条经验。\n{destination}\n\n原始资料、访谈、日志和备份未进入分发文件。")
        self.guarded(export)

    def open_workspace(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workspace.root)))

    def closeEvent(self, event):
        if self.job and self.job.isRunning():
            QMessageBox.information(self, "正在完成请求", "当前操作仍在进行，请等待完成后退出。")
            event.ignore()
            return
        if self.contribution:
            state = self.contribution.state
            self.contribution.state["unsent_text"] = redact(self.material_text.toPlainText())
            self.contribution.state["speaker_hint"] = self.contribution_speaker_hint()
            state["material_mode"] = self.material_mode.currentData()
            state["speaker_selection"] = self.speaker.currentText()
            self.contribution.state["input_kind"] = self.input_kind.currentData()
            state["interview_topics"] = [t for t,c in self.topic_checks.items() if c.isChecked()]
            try:
                self.workspace.save_session(self.contribution.state)
            except UserError as exc:
                QMessageBox.warning(self, "进度未保存", str(exc))
                event.ignore()
                return
        event.accept()


def load_system_fonts():
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
        font_path = fonts / name
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Gaokao-Retracer 学习经验助教")
    parser.add_argument("--data-dir", type=Path, help="指定私有工作目录")
    parser.add_argument("--smoke-test", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--smoke-pdf", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--smoke-credentials", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--connection-test-key-file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--connection-test-report", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--connection-test-url", default="https://api.deepseek.com", help=argparse.SUPPRESS)
    parser.add_argument("--connection-test-model", default="deepseek-flash", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.connection_test_key_file:
        if not args.connection_test_report:
            parser.error("连接自检需要指定报告路径")
        report = {"version": __version__, "generation_requests": 0, "frozen": bool(getattr(sys, "frozen", False))}
        try:
            key = args.connection_test_key_file.read_text(encoding="utf-8-sig").strip()
            client = ModelClient(ModelConfig(key, base_url=args.connection_test_url,
                                            model=args.connection_test_model, timeout=20))
            models = client.list_models()
            report.update(success=True, configured_model_available=any(m.get("id") == client.config.model for m in models))
        except UserError as exc:
            report.update(success=False, message=str(exc), network_error=client.last_network_error)
        except OSError:
            report.update(success=False, message="无法读取指定的本地密钥文件。")
        atomic_json(args.connection_test_report, report)
        return 0 if report["success"] else 1
    if (args.smoke_pdf or args.smoke_credentials) and not args.smoke_test:
        parser.error("额外的本地检查仅能与 --smoke-test 一起使用")
    app = QApplication(sys.argv[:1])
    # 无窗口测试平台有时不枚举系统字体；显式加载本机字体，不随软件分发微软字体。
    load_system_fonts()
    app.setApplicationName("Gaokao-Retracer")
    app.setOrganizationName("Gaokao-Retracer")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    window = MainWindow(Workspace(args.data_dir))
    window.show()
    if args.smoke_test:
        def finish():
            args.smoke_test.parent.mkdir(parents=True, exist_ok=True)
            report = {"startup": True, "version": __version__, "platform": app.platformName(),
                      "screenshot_saved": window.grab().save(str(args.smoke_test))}
            try:
                pages = []
                for index in range(window.stack.count()):
                    window.nav.setCurrentRow(index)
                    app.processEvents()
                    target = args.smoke_test.with_name(f"{args.smoke_test.stem}-page-{index}.png")
                    pages.append(window.grab().save(str(target)))
                report["pages_rendered"] = sum(pages)
                if args.smoke_credentials:
                    report["credentials"] = CredentialStore.probe()
                    if not report["credentials"]["success"]:
                        raise UserError("本机原生凭据后端检查未通过。")
                if args.smoke_pdf:
                    pieces = prepare_images(args.smoke_pdf,
                        args.smoke_test.parent / (args.smoke_test.stem + "-pdf"))
                    report["pdf_fragments"] = len(pieces)
                report["success"] = bool(report["screenshot_saved"]) and all(pages)
            except UserError as exc:
                report["success"] = False
                report["error"] = str(exc)
            atomic_json(args.smoke_test.with_suffix(".json"), report)
            window.close()
            if not report["success"]:
                app.exit(1)
        QTimer.singleShot(650, finish)
    code = app.exec()
    # 先释放窗口及其信号连接，再销毁 QApplication，避免解释器关闭时的跨对象释放。
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return code


from .ui_v2.main_window import MainWindowV2 as MainWindow, main  # noqa: E402, F811


if __name__ == "__main__":
    raise SystemExit(main())
