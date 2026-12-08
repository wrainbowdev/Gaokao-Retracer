"""模块化 UI (v2) · 经验库管理、检索过滤与审核导出页面模块 (LibraryPage)。"""

from __future__ import annotations

import copy
from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QLabel,
    QListWidget,
    QMessageBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dialogs import (
    ExperienceEditorDialog,
    ExperienceEditorWidget,
    ExportDialog,
    JsonEditor,
    MergeLibrariesDialog,
    SplitLibraryDialog,
)
from ..errors import UserError
from ..interview import MAIN_SUBJECTS, compute_coverage
from ..library import (
    TOPICS,
    fingerprint,
    format_size,
    library_filename,
    load_library,
    load_library_snapshot,
    remove_entries,
    save_library,
    touch,
)
from ..privacy import describe_finding, redact, redact_object, scan
from .style import (
    EmptyHint,
    PageHeaderBar,
    StatusPill,
    make_button,
    make_caption,
    make_section_title,
)


class LibraryPage(QWidget):
    """模块化经验库工作台：
    - 顶部库级操作与统计概览栏
    - 左侧已加载经验库列表（支持 JSON 拖拽导入）
    - 右侧多维即时筛选栏（关键词/主题/审核状态）+ 经验表 + 内嵌双向编辑器
    - 底部条目审核、脱敏检查与安全导出操作栏
    """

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
            "经验库",
            "每一条经验都有出处。支持按主题、状态与关键词即时筛选，核对内容与隐私后再导出分享。",
            help_text=(
                "1. 可直接将经验库 .json 文件拖入本页任意位置导入。\n"
                "2. 右上方提供关键词搜索、主题过滤和草稿/已审核状态筛选。\n"
                "3. 单击表格行可在下方展开可视化/JSON 双向编辑器；双击可独立弹窗编辑。\n"
                "4. 勾选条目后可进行隐私检查、分离经验库或审核导出。"
            ),
        )
        layout.addWidget(header)

        # 2. 顶部库级操作与统计胶囊栏
        top_bar = QFrame()
        top_bar.setObjectName("toolbarFrame")
        actions = QHBoxLayout(top_bar)
        actions.setContentsMargins(12, 8, 12, 8)
        actions.setSpacing(8)

        actions.addWidget(make_button("加载经验库…", self.host.import_library, primary=True))
        actions.addWidget(make_button("合并经验库", self.merge_libraries_dialog))
        actions.addWidget(make_button("分离经验库", self.split_library_dialog))
        actions.addWidget(make_button("重新加载", self.host.reload_library))
        actions.addWidget(make_button("移除当前加载", self.host.unload_library))

        self.lib_stats_pill = StatusPill("尚未加载经验库", variant="muted")
        actions.addWidget(self.lib_stats_pill)
        actions.addStretch(1)
        actions.addWidget(make_button("打开工作目录", self.host.open_workspace))
        layout.addWidget(top_bar)

        # 3. 中部主分栏：左侧库列表 + 右侧（搜索过滤栏 + 条目表 + 内联编辑器）
        split = QSplitter()
        split.setHandleWidth(12)
        split.setChildrenCollapsible(False)

        left_card = QFrame()
        left_card.setObjectName("sourcePanel")
        left_card.setMinimumWidth(225)
        left_card.setMaximumWidth(295)
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(8)
        left_layout.addWidget(make_section_title("已加载的经验库"))
        left_layout.addWidget(make_caption("支持直接拖入 .json 文件添加"))

        self.library_list = QListWidget()
        self.library_list.setObjectName("sourceList")
        self.library_hint = EmptyHint(
            self.library_list,
            "还没有加载经验库\n\n拖入经验库 JSON 文件或点击上方加载，\n也可前往“贡献经验”新建。",
        )
        self.library_list.currentRowChanged.connect(self.show_entries)
        left_layout.addWidget(self.library_list, 1)
        split.addWidget(left_card)

        right = QWidget()
        entries_layout = QVBoxLayout(right)
        entries_layout.setContentsMargins(0, 0, 0, 0)
        entries_layout.setSpacing(8)

        # 右侧顶部：当前库信息 + 即时搜索过滤栏
        filter_frame = QFrame()
        filter_frame.setObjectName("toolbarFrame")
        filter_outer = QVBoxLayout(filter_frame)
        filter_outer.setContentsMargins(12, 8, 12, 8)
        filter_outer.setSpacing(6)

        info_row = QHBoxLayout()
        self.library_note = make_caption("尚未加载经验库。可先在“贡献经验”创建。")
        info_row.addWidget(self.library_note, 1)
        self.entry_count_pill = StatusPill("0 条经验", variant="muted")
        info_row.addWidget(self.entry_count_pill)
        filter_outer.addLayout(info_row)
        self.coverage_bar = QFrame()
        coverage_row = QHBoxLayout(self.coverage_bar)
        coverage_row.setContentsMargins(0, 0, 0, 0)
        self.coverage_label = QLabel("覆盖度体检：尚未选择经验库")
        self.coverage_label.setWordWrap(True)
        coverage_row.addWidget(self.coverage_label, 1)
        self.fill_gap_btn = make_button("去补齐缺口…", self.jump_to_fill_gaps)
        coverage_row.addWidget(self.fill_gap_btn)
        self.fill_gap_btn.setEnabled(False)
        filter_outer.addWidget(self.coverage_bar)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索经验标题、解决的问题、学科、贡献者或 ID…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.apply_entry_filters)
        filter_row.addWidget(self.search_input, 1)

        self.topic_filter = QComboBox()
        self.topic_filter.addItem("全部主题", "")
        for key, label in TOPICS.items():
            self.topic_filter.addItem(label, key)
        self.topic_filter.currentIndexChanged.connect(self.apply_entry_filters)
        filter_row.addWidget(self.topic_filter)

        self.status_filter = QComboBox()
        self.status_filter.addItem("全部状态", "")
        self.status_filter.addItem("已审核", "reviewed")
        self.status_filter.addItem("草稿", "draft")
        self.status_filter.currentIndexChanged.connect(self.apply_entry_filters)
        filter_row.addWidget(self.status_filter)

        filter_row.addWidget(
            make_button("全选", lambda: self._set_visible_entries_checked(True))
        )
        filter_row.addWidget(
            make_button("取消全选", lambda: self._set_visible_entries_checked(False))
        )
        filter_outer.addLayout(filter_row)
        entries_layout.addWidget(filter_frame)

        # 右侧中部：垂直分栏（条目表格 + 内嵌双向编辑器）
        self.entry_splitter = QSplitter(Qt.Orientation.Vertical)
        self.entry_splitter.setHandleWidth(8)

        self.entries = QTableWidget(0, 5)
        self.entries.setHorizontalHeaderLabels(["选择", "经验", "贡献者", "主题", "状态"])
        self.entries.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.entries.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.entries.setShowGrid(False)
        self.entries.setAlternatingRowColors(True)
        self.entries.verticalHeader().setDefaultSectionSize(46)
        self.entries_hint = EmptyHint(
            self.entries,
            "这里会显示提炼后的经验\n\n单击条目可展开可视化编辑器；双击可独立窗口编辑；勾选条目可导出或分离。",
        )
        self.entries.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.entries.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.entries.verticalHeader().setVisible(False)
        self.entries.setColumnWidth(0, 55)
        self.entries.setColumnWidth(2, 105)
        self.entries.setColumnWidth(3, 100)
        self.entries.setColumnWidth(4, 88)
        self.entries.cellClicked.connect(self.on_entry_clicked)
        self.entries.cellDoubleClicked.connect(self.on_entry_double_clicked)
        self.entry_splitter.addWidget(self.entries)

        self.entry_editor_container = QWidget()
        self.entry_editor_layout = QVBoxLayout(self.entry_editor_container)
        self.entry_editor_layout.setContentsMargins(0, 6, 0, 0)
        self.entry_editor_widget = None
        self.entry_editor_container.hide()
        self.entry_splitter.addWidget(self.entry_editor_container)
        self.entry_splitter.setCollapsible(0, False)
        self.entry_splitter.setCollapsible(1, True)

        entries_layout.addWidget(self.entry_splitter, 1)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)

        # 4. 底部条目操作与安全导出栏
        bottom_bar = QFrame()
        bottom_bar.setObjectName("toolbarFrame")
        controls = QHBoxLayout(bottom_bar)
        controls.setContentsMargins(12, 8, 12, 8)
        controls.setSpacing(8)

        controls.addWidget(make_button("弹窗编辑当前条目", self.edit_selected_entry))
        controls.addWidget(make_button("修改完整库 JSON", self.edit_library))
        controls.addWidget(make_button("检查隐私线索", self.check_privacy))
        controls.addWidget(make_button("本地遮盖联系方式", self.redact_library))
        controls.addWidget(make_button("删除所选", self.delete_selected, danger=True))
        controls.addStretch(1)
        controls.addWidget(
            make_button("审核并导出所选…", self.export_selected, primary=True)
        )
        layout.addWidget(bottom_bar)

        for target in [self, *self.findChildren(QWidget)]:
            target.setAcceptDrops(True)

    def _set_visible_entries_checked(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.entries.rowCount()):
            if not self.entries.isRowHidden(row):
                item = self.entries.item(row, 0)
                if item:
                    item.setCheckState(state)

    def apply_entry_filters(self, *_):
        keyword = self.search_input.text().strip().lower()
        topic_key = self.topic_filter.currentData() or ""
        status_key = self.status_filter.currentData() or ""

        visible_count = 0
        total_count = self.entries.rowCount()
        for row in range(total_count):
            check_item = self.entries.item(row, 0)
            if not check_item:
                continue
            row_topic = check_item.data(Qt.ItemDataRole.UserRole + 1) or ""
            row_status = check_item.data(Qt.ItemDataRole.UserRole + 2) or ""
            searchable = (check_item.data(Qt.ItemDataRole.UserRole + 3) or "").lower()

            match_topic = (not topic_key) or (row_topic == topic_key)
            match_status = (not status_key) or (row_status == status_key)
            match_keyword = (not keyword) or (keyword in searchable)

            show = match_topic and match_status and match_keyword
            self.entries.setRowHidden(row, not show)
            if show:
                visible_count += 1

        if total_count == 0:
            self.entry_count_pill.setText("0 条经验")
            self.entry_count_pill.set_variant("muted")
        elif visible_count == total_count:
            self.entry_count_pill.setText(f"共 {total_count} 条经验")
            self.entry_count_pill.set_variant("default")
        else:
            self.entry_count_pill.setText(f"筛选显示 {visible_count} / {total_count} 条")
            self.entry_count_pill.set_variant("gold")

    def show_entries(self, _=None):
        self.hide_entry_editor()
        item = self.library_list.currentItem()
        if not item:
            self.entries.setRowCount(0)
            self.coverage_label.setText("覆盖度体检：尚未选择经验库")
            self.fill_gap_btn.setEnabled(False)
            self.apply_entry_filters()
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in self.host.libraries:
            return
        path, data = self.host.libraries[key]
        self.update_coverage_bar(data)
        size_str = format_size(path)
        reviewed_count = sum(
            1 for e in data["experiences"] if e["review"]["status"] == "reviewed"
        )
        draft_count = len(data["experiences"]) - reviewed_count
        self.library_note.setText(
            f"{data['title']} · v{data['revision']} · 占用空间：{size_str}  ({path})"
        )
        self.lib_stats_pill.setText(
            f"当前库：{len(data['experiences'])} 条（已审核 {reviewed_count} / 草稿 {draft_count}）"
        )
        self.lib_stats_pill.set_variant("default")

        people = {c["id"]: c for c in data["contributors"]}
        self.entries.setRowCount(len(data["experiences"]))
        for row, entry in enumerate(data["experiences"]):
            alias = people.get(entry["contributor_id"], {}).get("alias", "未知")
            topic_label = TOPICS.get(entry["topic"], entry["topic"])
            status_code = entry["review"]["status"]
            status_label = "已审核" if status_code == "reviewed" else "草稿"

            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Unchecked)
            check.setData(Qt.ItemDataRole.UserRole, entry["id"])
            check.setData(Qt.ItemDataRole.UserRole + 1, entry["topic"])
            check.setData(Qt.ItemDataRole.UserRole + 2, status_code)
            searchable_blob = " ".join(
                [
                    entry["id"],
                    entry.get("title", ""),
                    entry.get("problem", ""),
                    alias,
                    topic_label,
                    " ".join(entry.get("subjects", [])),
                ]
            )
            check.setData(Qt.ItemDataRole.UserRole + 3, searchable_blob)
            self.entries.setItem(row, 0, check)

            for col, text in enumerate(
                [entry["title"], alias, topic_label, status_label], 1
            ):
                cell = QTableWidgetItem(redact(text))
                cell.setToolTip(
                    entry["id"] + "\n" + "\n".join(entry.get("open_questions", []))
                )
                self.entries.setItem(row, col, cell)

        self.apply_entry_filters()

    def update_coverage_bar(self, data):
        topics = {e.get("topic") for e in data["experiences"]}
        counts = Counter(s for e in data["experiences"] for s in e.get("subjects", []))
        subjects = "、".join(f"{s}({n})" for s, n in counts.most_common()) or "暂无"
        declared = {s for person in data["contributors"] for s in person.get("subjects", [])}
        target = set(MAIN_SUBJECTS) | declared if declared else set()
        missing = [s for s in sorted(target) if not counts[s]]
        missing += [TOPICS[t] for t in TOPICS if t not in topics]
        self.coverage_label.setText(
            f"覆盖度体检：主题 {len(topics & TOPICS.keys())}/{len(TOPICS)} · 学科 {subjects} · 尚缺：{'、'.join(missing) or '暂无'}"
        )
        self.fill_gap_btn.setEnabled(bool(data["contributors"] and missing))

    def jump_to_fill_gaps(self):
        item = self.library_list.currentItem()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in self.host.libraries:
            return
        data = self.host.libraries[key][1]
        page = self.host.contribute_page
        self.host.nav.setCurrentRow(1)
        page.target_library.setCurrentIndex(page.target_library.findData(key))
        if data["contributors"]:
            current = self.host.contribution
            current_id = (current.state["contributor_id"] if current and
                          current.library_path == self.host.libraries[key][0] else None)
            person_id = current_id or data["contributors"][0]["id"]
            page.target_person.setCurrentIndex(page.target_person.findData(person_id))
            cov = compute_coverage(data, person_id)
            for topic, check in page.topic_checks.items():
                check.setChecked(topic in cov["missing_topics"] or
                                 (topic == "study-method" and bool(cov["missing_subjects"])))
            page.topic_panel.show()
            if not current_id:
                page.start_contribution()

    def on_entry_clicked(self, row: int, col: int):
        entry_item = self.entries.item(row, 0)
        if not entry_item:
            return
        entry_id = entry_item.data(Qt.ItemDataRole.UserRole)
        self.show_entry_editor(entry_id)

    def on_entry_double_clicked(self, row: int, col: int):
        entry_item = self.entries.item(row, 0)
        if not entry_item:
            return
        entry_id = entry_item.data(Qt.ItemDataRole.UserRole)
        self.pop_out_entry_editor(entry_id)

    def show_entry_editor(self, entry_id: str):
        item = self.library_list.currentItem()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in self.host.libraries:
            return
        path = self.host.libraries[key][0]
        data, expected = load_library_snapshot(path)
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
            on_save=lambda updated: self.save_single_entry(updated, (path, data, expected)),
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
        self.entry_editor_container.hide()
        total_h = sum(self.entry_splitter.sizes()) or 600
        self.entry_splitter.setSizes([total_h, 0])

    def pop_out_entry_editor(self, entry_id: str):
        path, _ = self.host.current_library()
        data, expected = load_library_snapshot(path)
        entry = next((e for e in data["experiences"] if e["id"] == entry_id), None)
        if not entry:
            return
        dialog = ExperienceEditorDialog(entry, data, self.host)
        if dialog.exec() and dialog.result:
            self.save_single_entry(dialog.result, (path, data, expected))

    def edit_selected_entry(self):
        def edit():
            row = self.entries.currentRow()
            if row < 0:
                raise UserError("请在列表中选择要编辑的经验。")
            entry_id = self.entries.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.pop_out_entry_editor(entry_id)

        self.host.guarded(edit)

    def save_single_entry(self, updated_entry: dict, snapshot=None):
        def save():
            if snapshot is not None:
                path, _, expected = snapshot
                before, current = load_library_snapshot(path)
                if current != expected:
                    raise UserError("编辑期间经验库已被其他操作修改，请重新打开编辑器。本次未覆盖原文件。")
            else:
                raise UserError("缺少编辑时的经验库快照，请重新打开编辑器。")
            updated_entry_copy = copy.deepcopy(updated_entry)
            after = copy.deepcopy(before)
            found = False
            for i, e in enumerate(after["experiences"]):
                if e["id"] == updated_entry["id"]:
                    updated_entry_copy["revision"] = e["revision"] + 1
                    after["experiences"][i] = updated_entry_copy
                    found = True
                    break
            if not found:
                raise UserError("未在当前经验库中找到要修改的经验。")
            touch(after)
            self.host.save_revision(path, before, after, expected)
            self.host.statusBar().showMessage(
                f"已保存经验修改：{updated_entry.get('title', '')}"
            )
            self.show_entry_editor(updated_entry["id"])

        self.host.guarded(save)

    def merge_libraries_dialog(self):
        def do_merge():
            dialog = MergeLibrariesDialog(
                self.host.libraries, self.host.workspace.root / "libraries", self.host
            )
            if not dialog.exec() or not dialog.result:
                return
            merged_data, title = dialog.result
            new_path = (
                self.host.workspace.root
                / "libraries"
                / library_filename(title, merged_data["library_id"])
            )
            save_library(new_path, merged_data)
            self.host.add_library(new_path)
            self.host.refresh_all()
            self.host.workspace.save_preferences(self.host.preferences())
            for r in range(self.library_list.count()):
                if (
                    self.library_list.item(r).data(Qt.ItemDataRole.UserRole)
                    == merged_data["library_id"]
                ):
                    self.library_list.setCurrentRow(r)
                    break
            QMessageBox.information(
                self.host,
                "合并成功",
                f"已成功合并生成新经验库：{title}\n\n"
                f"包含 {len(merged_data['experiences'])} 条经验与 {len(merged_data['contributors'])} 位贡献者。\n"
                f"保存位置：{new_path}",
            )

        self.host.guarded(do_merge)

    def split_library_dialog(self):
        def do_split():
            if not self.host.libraries:
                raise UserError("当前尚未加载任何经验库，无法进行分离。")
            item = self.library_list.currentItem()
            curr_id = item.data(Qt.ItemDataRole.UserRole) if item else None
            preselected = self.selected_entries()
            snapshots = {}
            fresh_libraries = {}
            for key, (path, _) in self.host.libraries.items():
                data, expected = load_library_snapshot(path)
                fresh_libraries[key] = (path, data)
                snapshots[key] = (path, copy.deepcopy(data), expected)
            dialog = SplitLibraryDialog(
                fresh_libraries,
                curr_id,
                preselected_entry_ids=preselected,
                parent=self.host,
            )
            if not dialog.exec() or not dialog.result:
                return
            new_lib, updated_source, remove_from_source, source_key = dialog.result
            source_path, before_source, expected = snapshots[source_key]
            if fingerprint(source_path) != expected:
                raise UserError("分离期间源经验库已被其他操作修改，请重新分离。本次未覆盖原文件。")
            new_title = new_lib["title"]
            new_path = (
                self.host.workspace.root
                / "libraries"
                / library_filename(new_title, new_lib["library_id"])
            )
            save_library(new_path, new_lib)

            if remove_from_source and source_key in self.host.libraries:
                touch(updated_source)
                self.host.save_revision(
                    source_path, before_source, updated_source, expected
                )

            self.host.add_library(new_path)
            self.host.refresh_all()
            self.host.workspace.save_preferences(self.host.preferences())
            for r in range(self.library_list.count()):
                if (
                    self.library_list.item(r).data(Qt.ItemDataRole.UserRole)
                    == new_lib["library_id"]
                ):
                    self.library_list.setCurrentRow(r)
                    break
            QMessageBox.information(
                self.host,
                "分离成功",
                f"已成功分离生成新经验库：{new_title}\n\n"
                f"包含 {len(new_lib['experiences'])} 条经验与 {len(new_lib['contributors'])} 位贡献者。\n"
                f"{'已同步从源库中移除被分离条目。' if remove_from_source else '源库保持不变。'}\n"
                f"保存位置：{new_path}",
            )

        self.host.guarded(do_split)

    def selected_entries(self) -> set[str]:
        return {
            self.entries.item(row, 0).data(Qt.ItemDataRole.UserRole)
            for row in range(self.entries.rowCount())
            if self.entries.item(row, 0).checkState() == Qt.CheckState.Checked
        }

    def edit_library(self):
        def edit():
            path, before = self.host.current_library()
            expected = self.host._current_fingerprint
            dialog = JsonEditor(before, self.host)
            if dialog.exec():
                self.host.save_revision(path, before, dialog.result, expected)

        self.host.guarded(edit)

    def check_privacy(self):
        def check():
            _, data = self.host.current_library()
            findings = scan(data)
            message = (
                "\n".join(describe_finding(data, f) for f in findings[:35])
                if findings
                else "未发现规则能够识别的隐私线索。"
            )
            QMessageBox.information(
                self.host,
                "隐私检查",
                message
                + "\n\n仍需人工检查真实姓名、原文残留及组合身份线索；不能保证绝无个人信息。",
            )

        self.host.guarded(check)

    def redact_library(self):
        def apply():
            path, before = self.host.current_library()
            expected = self.host._current_fingerprint
            after = redact_object(before)
            if after == before:
                QMessageBox.information(
                    self.host, "无需修改", "未发现可自动遮盖的直接联系方式或密钥。"
                )
                return
            if (
                QMessageBox.question(
                    self.host,
                    "应用本地遮盖",
                    "将遮盖规则发现的直接联系方式、密钥和路径。仍需人工检查姓名及背景；修改后相关经验回到草稿。继续？",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            for original, entry in zip(before["experiences"], after["experiences"]):
                if (
                    original != entry
                    or before["contributors"] != after["contributors"]
                ):
                    entry["revision"] += 1
                    entry["review"] = {"status": "draft", "reviewed_at": None}
            touch(after)
            self.host.save_revision(path, before, after, expected)

        self.host.guarded(apply)

    def delete_selected(self):
        def delete():
            path, before = self.host.current_library()
            expected = self.host._current_fingerprint
            selected = self.selected_entries()
            if not selected:
                raise UserError("请勾选要删除的经验。")
            if (
                QMessageBox.question(
                    self.host,
                    "删除选定经验",
                    f"删除 {len(selected)} 条经验及库内引用。私有历史、原始资料和备份仍保留，不会进入新分发包；彻底清理可交给本地 agent。继续？",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            after = remove_entries(before, selected)
            self.host.save_revision(path, before, after, expected)
            QMessageBox.information(
                self.host,
                "已从当前库删除",
                "当前库和后续检索不再使用被删条目。私有会话、原始资料与备份未删除；已发出的旧文件也不会自动撤回。",
            )

        self.host.guarded(delete)

    def export_selected(self):
        def export():
            path, before = self.host.current_library()
            expected = self.host._current_fingerprint
            selected = self.selected_entries()
            if not selected:
                raise UserError("请先勾选本批要审核导出的经验。")
            dialog = ExportDialog(before, selected, self.host)
            if not dialog.exec():
                return
            name, _ = QFileDialog.getSaveFileName(
                self.host,
                "另存净化后的分发库",
                library_filename(before["title"]),
                "经验库 (*.json)",
            )
            if not name:
                return
            destination = Path(name).resolve()
            if destination in {p.resolve() for p, _ in self.host.libraries.values()}:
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
            updated["revision"] = result["revision"]
            touch(updated)
            self.host.save_revision(path, before, updated, expected)
            QMessageBox.information(
                self.host,
                "已导出",
                f"已导出 {len(result['experiences'])} 条经验。\n{destination}\n\n原始资料、访谈、日志和备份未进入分发文件。",
            )

        self.host.guarded(export)
