"""模块化 UI (v2) · 主窗口容器与全局协调器 (MainWindowV2)。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..api import ModelClient, ModelConfig
from ..diagnostics import Diagnostics
from ..errors import UserError
from ..library import (
    atomic_json,
    format_size,
    load_library,
    load_library_snapshot,
    read_json,
    save_library,
)
from ..media import prepare_images
from ..privacy import redact
from ..search_page import SearchPage
from ..workspace import CredentialStore, Workspace
from .consult_page import ConsultPage
from .contribute_page import ContributePage
from .library_page import LibraryPage
from .settings_about_page import AboutPage, SettingsPage
from .style import STYLE_V2, StatusPill, make_caption, nav_icon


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
            self.failure.emit("操作未完成，请检查文件或设置后重试。")


class MainWindowV2(QMainWindow):
    """重新设计的模块化主窗口：
    - 左侧导航栏（含品牌标识、页面导航与实时状态概览卡）
    - 右侧由独立页面模块组成的 QStackedWidget（ConsultPage / ContributePage / LibraryPage / SettingsPage / AboutPage）
    - 保持与原 MainWindow 100% 兼容的属性与业务方法接口
    """

    def __init__(self, workspace: Workspace):
        super().__init__()
        self.workspace = workspace
        self.diagnostics = Diagnostics(workspace.root)
        self.setWindowTitle("Gaokao-Retracer · 学习经验助教")
        self.resize(1380, 880)
        self.setMinimumSize(1080, 720)

        self.libraries: dict[str, tuple[Path, dict]] = {}
        self.contribution = None
        self.consult_session = None
        self.job: Job | None = None
        self._current_fingerprint: str = ""

        self.client = ModelClient(ModelConfig())
        self.client.diagnostics = self.diagnostics
        self.setStyleSheet(STYLE_V2)

        self._build_shell()
        self._bind_compat_aliases()

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.load_preferences()
        self.refresh_all()
        self.statusBar().showMessage("准备就绪")

    def _build_shell(self):
        central = QWidget()
        central.setObjectName("surface")
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        # 左侧边栏
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(212)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 26, 16, 20)
        side.setSpacing(8)

        identity = QHBoxLayout()
        identity.setSpacing(10)
        mark = QLabel("GKR")
        mark.setObjectName("brandMark")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(48, 42)
        identity.addWidget(mark)
        brand = QLabel("Gaokao-\nRetracer")
        brand.setObjectName("brand")
        identity.addWidget(brand)
        identity.addStretch()
        side.addLayout(identity)
        side.addSpacing(18)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        for index, title in enumerate(
            ["学习咨询", "贡献经验", "经验库", "经验检索", "模型与设置", "关于"]
        ):
            icon_kind = [0, 1, 2, 5, 3, 4][index]
            self.nav.addItem(QListWidgetItem(nav_icon(icon_kind), title))
        side.addWidget(self.nav, 1)

        # 侧边栏底部实时工作区状态卡
        status_card = QFrame()
        status_card.setObjectName("sideStatusCard")
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(10, 10, 10, 10)
        sc_layout.setSpacing(6)
        sc_title = QLabel("工作区状态")
        sc_title.setObjectName("sectionTitle")
        sc_title.setStyleSheet("font-size:12px;")
        sc_layout.addWidget(sc_title)

        self.side_lib_pill = StatusPill("经验库：0 个", variant="muted")
        self.side_model_pill = StatusPill("模型：未配置密钥", variant="muted")
        sc_layout.addWidget(self.side_lib_pill)
        sc_layout.addWidget(self.side_model_pill)
        side.addWidget(status_card)

        footer = QLabel(f"v{__version__}")
        footer.setObjectName("tagline")
        side.addWidget(footer)

        row.addWidget(sidebar)

        # 右侧模块化页面栈
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.consult_page = ConsultPage(self)
        self.contribute_page = ContributePage(self)
        self.library_page = LibraryPage(self)
        self.search_page = SearchPage(
            lambda: [load_library(path) for path, _data in self.libraries.values()],
            self.open_search_result, self)
        self.settings_page = SettingsPage(self)
        self.about_page = AboutPage(self)

        self.consult_page.jump_to_entry_requested.connect(self.jump_to_library_entry)

        self.stack.addWidget(self.consult_page)
        self.stack.addWidget(self.contribute_page)
        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.search_page)
        self.stack.addWidget(self.settings_page)
        self.stack.addWidget(self.about_page)

        QApplication.instance().installEventFilter(self)

    def _bind_compat_aliases(self):
        """将各页面模块的核心控件与方法映射到主窗口属性上，保持与旧版 MainWindow 100% 兼容。"""
        # 咨询页控件与方法
        self.consult_mode = self.consult_page.consult_mode
        self.consult_log = self.consult_page.consult_log
        self.consult_sources = self.consult_page.consult_sources
        self.source_hint = self.consult_page.source_hint
        self.question = self.consult_page.question
        self.new_consult = self.consult_page.new_consult
        self.resume_consult = self.consult_page.resume_consult
        self.export_consult = self.consult_page.export_consult
        self.send_consult = self.consult_page.send_consult
        self.prefill_question = self.consult_page.prefill_question
        self.selected_sources = self.consult_page.selected_sources

        # 贡献页控件与方法
        self.target_library = self.contribute_page.target_library
        self.target_person = self.contribute_page.target_person
        self.alias = self.contribute_page.alias
        self.year = self.contribute_page.year
        self.subjects = self.contribute_page.subjects
        self.library_title = self.contribute_page.library_title
        self.speaker = self.contribute_page.speaker
        self.input_kind = self.contribute_page.input_kind
        self.material_mode = self.contribute_page.material_mode
        self.speaker_toggle = self.contribute_page.speaker_toggle
        self.speaker_details = self.contribute_page.speaker_details
        self.interview_status = self.contribute_page.interview_status
        self.topic_panel = self.contribute_page.topic_panel
        self.topic_checks = self.contribute_page.topic_checks
        self.materials = self.contribute_page.materials
        self.materials_hint = self.contribute_page.materials_hint
        self.material_count = self.contribute_page.material_count
        self.materials_panel = self.contribute_page.materials_panel
        self.contribution_log = self.contribute_page.contribution_log
        self.material_text = self.contribute_page.material_text
        self.send_consent = self.contribute_page.send_consent
        self.start_contribution = self.contribute_page.start_contribution
        self.resume_contribution = self.contribute_page.resume_contribution
        self.process_contribution = self.contribute_page.process_contribution
        self.pause_contribution = self.contribute_page.pause_contribution
        self.skip_interview = self.contribute_page.skip_interview
        self.finish_interview = self.contribute_page.finish_interview
        self.import_media = self.contribute_page.import_media
        self.import_text = self.contribute_page.import_text
        self.refresh_people = self.contribute_page.refresh_people
        self.refresh_materials = self.contribute_page.refresh_materials
        self.contribution_speaker_hint = self.contribute_page.contribution_speaker_hint
        self.rename_contribution = self.contribute_page.rename_contribution
        self.batch_images = self.contribute_page.batch_images
        self.preview_image = self.contribute_page.preview_image
        self.select_next_materials = self.contribute_page.select_next_materials

        # 经验库页控件与方法
        self.library_list = self.library_page.library_list
        self.library_hint = self.library_page.library_hint
        self.library_note = self.library_page.library_note
        self.entries = self.library_page.entries
        self.entries_hint = self.library_page.entries_hint
        self.entry_splitter = self.library_page.entry_splitter
        self.entry_editor_container = self.library_page.entry_editor_container
        self.show_entries = self.library_page.show_entries
        self.show_entry_editor = self.library_page.show_entry_editor
        self.hide_entry_editor = self.library_page.hide_entry_editor
        self.on_entry_clicked = self.library_page.on_entry_clicked
        self.on_entry_double_clicked = self.library_page.on_entry_double_clicked
        self.selected_entries = self.library_page.selected_entries
        self.edit_library = self.library_page.edit_library
        self.edit_selected_entry = self.library_page.edit_selected_entry
        self.check_privacy = self.library_page.check_privacy
        self.redact_library = self.library_page.redact_library
        self.delete_selected = self.library_page.delete_selected
        self.export_selected = self.library_page.export_selected
        self.merge_libraries_dialog = self.library_page.merge_libraries_dialog
        self.split_library_dialog = self.library_page.split_library_dialog

        # 设置与关于页控件与方法
        self.api_key = self.settings_page.api_key
        self.api_address = self.settings_page.api_address
        self.api_model = self.settings_page.api_model
        self.api_limit = self.settings_page.api_limit
        self.api_thinking = self.settings_page.api_thinking
        self.api_effort = self.settings_page.api_effort
        self.remember_key = self.settings_page.remember_key
        self.connection_note = self.settings_page.connection_note
        self.apply_settings = self.settings_page.apply_settings
        self.check_connection = self.settings_page.check_connection
        self.forget_key = self.settings_page.forget_key
        self.read_key_file = self.settings_page.read_key_file
        self.log_view = self.about_page.log_view
        self.export_logs = self.about_page.export_logs

    @property
    def entry_editor_widget(self):
        return self.library_page.entry_editor_widget

    def update_sidebar_badges(self):
        lib_count = len(self.libraries)
        total_exp = sum(len(d["experiences"]) for _, d in self.libraries.values())
        self.side_lib_pill.setText(f"已加载：{lib_count} 库 / {total_exp} 条")
        self.side_lib_pill.set_variant("default" if lib_count > 0 else "muted")

        has_key = bool(self.api_key.text().strip())
        model_name = self.api_model.text().strip() or "未设模型"
        if has_key:
            self.side_model_pill.setText(f"模型：{model_name}")
            self.side_model_pill.set_variant("default")
        else:
            self.side_model_pill.setText("模型：未填 API Key")
            self.side_model_pill.set_variant("muted")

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
                QMessageBox.warning(
                    self, "保存未完成", "请检查文件权限；本地工作资料仍然保留。"
                )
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

        job.success.connect(finished, Qt.ConnectionType.QueuedConnection)
        job.failure.connect(failed, Qt.ConnectionType.QueuedConnection)
        job.finished.connect(cleanup, Qt.ConnectionType.QueuedConnection)
        job.start()

    def show_usage(self):
        usage = self.client.usage
        self.statusBar().showMessage(
            f"本次启动：{usage['calls']} 次模型生成 · 输入 {usage['prompt_tokens']} / 输出 {usage['completion_tokens']} tokens"
        )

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
        self.api_thinking.setChecked(
            prefs.get("thinking", True) if "reasoning_effort" in prefs else True
        )
        self.api_effort.setCurrentText(prefs.get("reasoning_effort", "high"))
        self.api_key.setText(CredentialStore.get())
        failures = 0
        for path in prefs.get("library_paths", []):
            try:
                self.add_library(Path(path))
            except UserError:
                failures += 1
        if failures:
            QTimer.singleShot(
                0,
                lambda: QMessageBox.information(
                    self,
                    "部分库未加载",
                    f"{failures} 个经验库无法加载，请在经验库页面重新选择或修复。",
                ),
            )
        self.update_sidebar_badges()

    def preferences(self) -> dict:
        return {
            "base_url": self.api_address.text().strip(),
            "model": self.api_model.text().strip(),
            "max_tokens": self.api_limit.value(),
            "thinking": self.api_thinking.isChecked(),
            "reasoning_effort": self.api_effort.currentText(),
            "library_paths": [str(p) for p, _ in self.libraries.values()],
        }

    def sync_client(self):
        key = self.api_key.text().strip()
        if not key:
            raise UserError("请先到“模型与设置”输入 API key。")
        self.client.config = ModelConfig(
            key,
            self.api_address.text().strip(),
            self.api_model.text().strip(),
            self.api_limit.value(),
            self.api_thinking.isChecked(),
            reasoning_effort=self.api_effort.currentText(),
        )
        self.workspace.save_preferences(self.preferences())
        self.update_sidebar_badges()

    def open_search_result(self, library_id: str, entry_id: str):
        def open_current():
            path = self.libraries[library_id][0]
            data = load_library(path)
            if data["library_id"] != library_id:
                raise UserError("经验库文件已被替换，请重新加载并搜索。")
            self.libraries[library_id] = (path, data)
            self.refresh_all()
            self.jump_to_library_entry(library_id, entry_id)
        self.guarded(open_current)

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

        # 清空筛选器以确保目标条目可见
        self.library_page.search_input.clear()
        self.library_page.topic_filter.setCurrentIndex(0)
        self.library_page.status_filter.setCurrentIndex(0)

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

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Type.DragEnter,
            QEvent.Type.DragMove,
            QEvent.Type.Drop,
        ):
            if isinstance(watched, QWidget) and (
                watched is self.library_page or self.library_page.isAncestorOf(watched)
            ):
                urls = event.mimeData().urls()
                valid = bool(urls) and all(
                    url.isLocalFile()
                    and Path(url.toLocalFile()).suffix.lower() == ".json"
                    and Path(url.toLocalFile()).is_file()
                    for url in urls
                )
                if valid:
                    event.setDropAction(Qt.DropAction.CopyAction)
                    event.accept()
                    if event.type() == QEvent.Type.Drop:
                        self.drop_libraries([Path(url.toLocalFile()) for url in urls])
                else:
                    event.ignore()
                return True
        return super().eventFilter(watched, event)

    def drop_libraries(self, paths: list[Path]):
        failures = []
        imported = 0
        for path in paths:
            try:
                data = load_library(path)
                if data["library_id"] in self.libraries:
                    raise UserError(
                        "此库已加载，请先移除当前加载再导入；源文件未移动。"
                    )
                destination = self.workspace.move_library(path)
                self.add_library(destination)
                imported += 1
            except (UserError, OSError) as exc:
                reason = (
                    str(exc)
                    if isinstance(exc, UserError)
                    else "文件操作失败，请检查文件权限。"
                )
                failures.append(f"{path.name}：{reason}")
        self.refresh_all()
        self.guarded(lambda: self.workspace.save_preferences(self.preferences()))
        self.statusBar().showMessage(
            f"已添加 {imported} 个经验库，保存在 {self.workspace.root / 'libraries'}"
        )
        if failures:
            QMessageBox.warning(self, "部分文件未添加", "\n\n".join(failures))

    def add_library(self, path: Path, *, replace: bool = False):
        path = path.resolve()
        data = load_library(path)
        key = data["library_id"]
        if key in self.libraries and not replace:
            oldpath, old = self.libraries[key]
            if oldpath != path:
                raise UserError(
                    f"此库已加载（当前版本 {old['revision']}，所选版本 {data['revision']}）。请先移除当前加载，再选择要使用的版本；不会重复计数。"
                )
        self.libraries[key] = (path, data)

    def import_library(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择经验库 JSON（不是会话进度）",
            str(self.workspace.root / "libraries"),
            "经验库 (*.json)",
        )
        if path:
            self.guarded(lambda: self._import_library(Path(path)))

    def _import_library(self, path: Path):
        self.add_library(path)
        self.refresh_all()
        self.workspace.save_preferences(self.preferences())

    def current_library(self) -> tuple[Path, dict]:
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

        old_source_states = {
            tuple(self.consult_sources.item(i).data(Qt.ItemDataRole.UserRole)): self.consult_sources.item(i).checkState()
            for i in range(self.consult_sources.count())
        }
        self.consult_sources.blockSignals(True)
        self.consult_sources.clear()

        selected_row = 0
        for index, (key, (path, data)) in enumerate(self.libraries.items()):
            size_str = format_size(path)
            item = QListWidgetItem(
                f"{data['title']}\nv{data['revision']} · {len(data['experiences'])} 条经验 · {size_str}"
            )
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(f"{path}\n占用存储空间：{size_str}")
            self.library_list.addItem(item)
            if key == previous_key:
                selected_row = index
            self.target_library.addItem(data["title"], key)
            for person in data["contributors"]:
                count = sum(
                    e["review"]["status"] == "reviewed"
                    and e["contributor_id"] == person["id"]
                    for e in data["experiences"]
                )
                source = QListWidgetItem(
                    f"{person['alias']} · {count} 条已审核\n{person['graduation_year'] or '年份未知'} · {data['title']}"
                )
                source.setData(Qt.ItemDataRole.UserRole, (key, person["id"]))
                source.setData(Qt.ItemDataRole.UserRole + 1, count)
                source.setFlags(source.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                source.setCheckState(
                    old_source_states.get((key, person["id"]), Qt.CheckState.Checked)
                )
                self.consult_sources.addItem(source)

        self.consult_sources.blockSignals(False)
        self.consult_page.filter_sources(self.consult_page.source_filter.text())
        self.consult_page.update_source_summary()

        self.target_library.setCurrentIndex(
            max(0, self.target_library.findData(target_key))
        )
        self.target_library.blockSignals(False)
        self.refresh_people()
        self.target_person.setCurrentIndex(
            max(0, self.target_person.findData(person_id))
        )

        self.library_list.blockSignals(False)
        if self.library_list.count():
            self.library_list.setCurrentRow(selected_row)
        else:
            self.entries.setRowCount(0)
            self.library_note.setText("尚未加载经验库。可先在“贡献经验”创建。")
            self.library_page.lib_stats_pill.setText("尚未加载经验库")
            self.library_page.lib_stats_pill.set_variant("muted")
            self.library_page.apply_entry_filters()
            self.hide_entry_editor()

        self.search_page.set_libraries(self.libraries)
        self.update_sidebar_badges()

    def save_revision(self, path: Path, before: dict, after: dict, expected: str):
        backup = (
            self.workspace.root
            / "backups"
            / f"{before['library_id']}-v{before['revision']}.json"
        )
        if not backup.exists():
            atomic_json(backup, before)
        save_library(path, after, expected=expected, check_conflict=True)
        self.libraries[after["library_id"]] = (path, after)
        self.refresh_all()

    def open_workspace(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workspace.root)))

    def closeEvent(self, event):
        if self.job and self.job.isRunning():
            QMessageBox.information(
                self, "正在完成请求", "当前操作仍在进行，请等待完成后退出。"
            )
            event.ignore()
            return
        if self.contribution:
            state = self.contribution.state
            state["unsent_text"] = redact(self.material_text.toPlainText())
            state["speaker_hint"] = self.contribute_page.contribution_speaker_hint()
            state["material_mode"] = self.material_mode.currentData()
            state["speaker_selection"] = self.speaker.currentText()
            state["input_kind"] = self.input_kind.currentData()
            state["interview_topics"] = [
                t for t, c in self.topic_checks.items() if c.isChecked()
            ]
            try:
                self.workspace.save_session(state)
            except UserError as exc:
                QMessageBox.warning(self, "进度未保存", str(exc))
                event.ignore()
                return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        event.accept()


def load_system_fonts():
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
        font_path = fonts / name
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Gaokao-Retracer 学习经验助教 (UI v2)")
    parser.add_argument("--data-dir", type=Path, help="指定私有工作目录")
    parser.add_argument("--smoke-test", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--smoke-pdf", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--smoke-credentials", action="store_true", help=argparse.SUPPRESS
    )
    parser.add_argument("--connection-test-key-file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--connection-test-report", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--connection-test-url", default="https://api.deepseek.com", help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--connection-test-model", default="deepseek-flash", help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    if args.connection_test_key_file:
        if not args.connection_test_report:
            parser.error("连接自检需要指定报告路径")
        report = {
            "version": __version__,
            "generation_requests": 0,
            "frozen": bool(getattr(sys, "frozen", False)),
        }
        try:
            key = args.connection_test_key_file.read_text(encoding="utf-8-sig").strip()
            client = ModelClient(
                ModelConfig(
                    key,
                    base_url=args.connection_test_url,
                    model=args.connection_test_model,
                    timeout=20,
                )
            )
            models = client.list_models()
            report.update(
                success=True,
                configured_model_available=any(
                    m.get("id") == client.config.model for m in models
                ),
            )
        except UserError as exc:
            report.update(
                success=False,
                message=str(exc),
                network_error=client.last_network_error,
            )
        except OSError:
            report.update(success=False, message="无法读取指定的本地密钥文件。")
        atomic_json(args.connection_test_report, report)
        return 0 if report["success"] else 1
    if (args.smoke_pdf or args.smoke_credentials) and not args.smoke_test:
        parser.error("额外的本地检查仅能与 --smoke-test 一起使用")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    load_system_fonts()
    app.setApplicationName("Gaokao-Retracer")
    app.setOrganizationName("Gaokao-Retracer")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    window = MainWindowV2(Workspace(args.data_dir))
    window.show()
    if args.smoke_test:

        def finish():
            args.smoke_test.parent.mkdir(parents=True, exist_ok=True)
            report = {
                "startup": True,
                "version": __version__,
                "ui_edition": "v2-modular",
                "platform": app.platformName(),
                "screenshot_saved": window.grab().save(str(args.smoke_test)),
            }
            try:
                pages = []
                for index in range(window.stack.count()):
                    window.nav.setCurrentRow(index)
                    app.processEvents()
                    target = args.smoke_test.with_name(
                        f"{args.smoke_test.stem}-page-{index}.png"
                    )
                    pages.append(window.grab().save(str(target)))
                report["pages_rendered"] = sum(pages)
                if args.smoke_credentials:
                    report["credentials"] = CredentialStore.probe()
                    if not report["credentials"]["success"]:
                        raise UserError("本机原生凭据后端检查未通过。")
                if args.smoke_pdf:
                    pieces = prepare_images(
                        args.smoke_pdf,
                        args.smoke_test.parent / (args.smoke_test.stem + "-pdf"),
                    )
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
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
