from __future__ import annotations

import copy
import json
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox,
    QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QGraphicsScene, QGraphicsView, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QRadioButton, QScrollArea, QSplitter, QStackedWidget,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .errors import UserError
from .library import (TOPICS, format_size, load_library, merge_libraries, now, parse_json,
                      split_library, validate, validate_experience)
from .privacy import describe_finding, scan


class MaskView(QGraphicsView):
    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.canvas = QGraphicsScene(self)
        self.setScene(self.canvas)
        self.pixmap_item = self.canvas.addPixmap(QPixmap(str(path)))
        self.setSceneRect(self.pixmap_item.boundingRect())
        self.setMinimumSize(550, 560)
        self.start = None
        self.rect_item = None
        self.rectangles = []

    def showEvent(self, event):
        super().showEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start = self.mapToScene(event.position().toPoint())
            self.rect_item = self.canvas.addRect(QRectF(self.start, self.start), QPen(Qt.PenStyle.NoPen), QColor("#111827"))
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.start is not None:
            rect = QRectF(self.start, self.mapToScene(event.position().toPoint())).normalized()
            self.rect_item.setRect(rect.intersected(self.sceneRect()))
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.start is not None:
            rect = self.rect_item.rect()
            if rect.width() >= 2 and rect.height() >= 2:
                self.rectangles.append((rect, self.rect_item))
            else:
                self.canvas.removeItem(self.rect_item)
            self.start = None
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
            self.scale(factor, factor)
        else:
            super().wheelEvent(event)

    def undo(self):
        if self.rectangles:
            _, item = self.rectangles.pop()
            self.canvas.removeItem(item)

    def save_mask(self):
        with Image.open(self.path) as image:
            image = image.convert("RGB")
            draw = ImageDraw.Draw(image)
            for rect, _ in self.rectangles:
                draw.rectangle((int(rect.left()), int(rect.top()), int(rect.right()), int(rect.bottom())), fill="black")
            image.save(self.path, format="PNG")


class ImageDialog(QDialog):
    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("发送前预览与遮挡")
        self.resize(780, 820)
        layout = QVBoxLayout(self)
        note = QLabel("拖动框选姓名、头像或其他身份信息；Ctrl＋滚轮缩放。\n只修改私有工作区中的片段，不修改你的原文件。")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.view = MaskView(path)
        layout.addWidget(self.view)
        actions = QHBoxLayout()
        undo = QPushButton("撤销本次遮挡")
        undo.clicked.connect(self.view.undo)
        actions.addWidget(undo)
        actions.addStretch()
        cancel = QPushButton("关闭，不保存")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        save = QPushButton("保存遮挡并关闭")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        actions.addWidget(save)
        layout.addLayout(actions)

    def save(self):
        self.view.save_mask()
        self.accept()


class BatchImageDialog(QDialog):
    def __init__(self, paths, output, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量裁切与遮挡")
        self.resize(820, 840)
        self.paths, self.output = paths, output
        layout = QVBoxLayout(self)
        note = QLabel(f"将处理 {len(paths)} 个已勾选片段。拖动框选要统一遮挡的区域；下方可裁去四周边缘。\n按各片段的相同比例应用，结果另存为副本。请检查头像和文字的位置是否一致。")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.view = MaskView(paths[0])
        layout.addWidget(self.view)
        form = QHBoxLayout()
        self.margins = []
        for title in ("左侧", "顶部", "右侧", "底部"):
            form.addWidget(QLabel(title))
            spin = QDoubleSpinBox()
            spin.setRange(0, 45)
            spin.setSuffix(" %")
            form.addWidget(spin)
            self.margins.append(spin)
        layout.addLayout(form)
        actions = QHBoxLayout()
        undo = QPushButton("撤销框选")
        undo.clicked.connect(self.view.undo)
        actions.addWidget(undo)
        actions.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        save = QPushButton("生成并替换本批片段")
        save.setObjectName("primary")
        save.clicked.connect(self.apply)
        actions.addWidget(save)
        layout.addLayout(actions)

    def apply(self):
        from .media import transform_images
        w, h = self.view.sceneRect().width(), self.view.sceneRect().height()
        rectangles = [(r.left()/w, r.top()/h, r.right()/w, r.bottom()/h) for r, _ in self.view.rectangles]
        crop = tuple(spin.value()/100 for spin in self.margins)
        try:
            if not rectangles and not any(crop):
                raise UserError("请先框选遮挡区域或设置裁切比例。")
            self.result = transform_images(self.paths, self.output, crop=crop, rectangles=rectangles)
            self.accept()
        except UserError as exc:
            QMessageBox.warning(self, "尚未处理", str(exc))


class JsonEditor(QDialog):
    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("修改经验库 JSON")
        self.resize(900, 720)
        layout = QVBoxLayout(self)
        note = QLabel("保存前会检查结构和引用。被修改条目会回到草稿状态；复杂删除、脱敏也可由本地 agent 按相同格式处理。")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.original = copy.deepcopy(data)
        self.result = None
        self.editor = QPlainTextEdit(json.dumps(data, ensure_ascii=False, indent=2))
        self.editor.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-size: 13px;")
        layout.addWidget(self.editor)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(self.validate_edit)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

    def validate_edit(self):
        from .library import touch
        try:
            data = parse_json(self.editor.toPlainText())
            validate(data)
            if data["library_id"] != self.original["library_id"] or data["created_at"] != self.original["created_at"]:
                raise UserError("修订时请保留原库 ID 和创建时间。")
            people = {c["id"]: c for c in self.original["contributors"]}
            changed_people = {c["id"] for c in data["contributors"] if people.get(c["id"]) != c}
            old = {e["id"]: e for e in self.original["experiences"]}
            for entry in data["experiences"]:
                previous = old.get(entry["id"])
                if previous != entry or entry["contributor_id"] in changed_people:
                    entry["revision"] = (previous["revision"] if previous else 0) + 1
                    entry["review"] = {"status": "draft", "reviewed_at": None}
            data["revision"] = self.original["revision"]
            touch(data)
            validate(data)
            self.result = data
            self.accept()
        except UserError as exc:
            QMessageBox.warning(self, "尚未保存", str(exc))


class ExportDialog(QDialog):
    def __init__(self, data: dict, selected: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("审核本批内容并导出")
        self.resize(880, 720)
        layout = QVBoxLayout(self)
        preview = copy.deepcopy(data)
        preview["experiences"] = [e for e in data["experiences"] if e["id"] in selected]
        people = {e["contributor_id"] for e in preview["experiences"]}
        preview["contributors"] = [c for c in data["contributors"] if c["id"] in people]
        self.preview = preview
        self.data = data
        self.selected = selected
        findings = scan(preview)
        unresolved = sum(len(e["open_questions"]) for e in preview["experiences"])
        note = QLabel(f"本批 {len(selected)} 条经验，{unresolved} 项待补充，检测到 {len(findings)} 处隐私线索。\n"
                      "请检查下面全部内容。关键归属/事实/隐私问题需先修订或取消选择。\n"
                      "只导出脱敏条目，不带原始聊天、访谈历史或私有备份。非关键未知可以保留。")
        note.setWordWrap(True)
        layout.addWidget(note)
        if findings:
            issues = QPlainTextEdit("\n".join(describe_finding(preview, f) for f in findings))
            issues.setReadOnly(True)
            issues.setMaximumHeight(100)
            layout.addWidget(issues)
        body = QPlainTextEdit(json.dumps(preview, ensure_ascii=False, indent=2))
        body.setReadOnly(True)
        layout.addWidget(body)
        self.private = QLineEdit()
        self.private.setPlaceholderText("另需排除的真实姓名、账号等，以逗号分隔（仅用于本次检查）")
        layout.addWidget(self.private)
        self.confirm = QCheckBox("我已核对本批选中内容，确认提炼忠实，并检查了身份信息与原文残留")
        layout.addWidget(self.confirm)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Save).setText("检查并导出")
        actions.accepted.connect(self.check)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

    def check(self):
        from .privacy import export_library
        try:
            self.result = export_library(self.data, self.selected,
                confirmed=self.confirm.isChecked(), private_values=self.private_values())
            self.accept()
        except UserError as exc:
            QMessageBox.warning(self, "尚未导出", str(exc))

    def private_values(self):
        return [s.strip() for s in self.private.text().replace("，", ",").split(",") if s.strip()]


class ExperienceEditorWidget(QWidget):
    def __init__(self, entry: dict, library_data: dict, on_save=None, on_close=None, on_pop_out=None, is_dialog=False, parent=None):
        super().__init__(parent)
        self.entry = copy.deepcopy(entry)
        self.original_entry = copy.deepcopy(entry)
        self.library_data = library_data
        self.on_save = on_save
        self.on_close = on_close
        self.on_pop_out = on_pop_out
        self.is_dialog = is_dialog

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_label = QLabel(f"<b>单条经验编辑</b> · <span style='color:#3b4d89'>{entry.get('id', '')}</span>")
        header.addWidget(title_label)
        header.addStretch()

        if not is_dialog and on_pop_out:
            pop_btn = QPushButton("独立窗口编辑")
            pop_btn.setToolTip("在独立弹窗中编辑此条经验")
            pop_btn.clicked.connect(self.on_pop_out)
            header.addWidget(pop_btn)

        reset_btn = QPushButton("重置")
        reset_btn.setToolTip("恢复至打开时的原始数据")
        reset_btn.clicked.connect(self.reset_edit)
        header.addWidget(reset_btn)

        save_btn = QPushButton("保存此条修改")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self.save_edit)
        header.addWidget(save_btn)

        if not is_dialog and on_close:
            close_btn = QPushButton("收起")
            close_btn.clicked.connect(self.on_close)
            header.addWidget(close_btn)

        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self.on_tab_changed)

        # Tab 0: Form Editor
        form_scroll = QScrollArea()
        form_scroll.setWidgetResizable(True)
        form_container = QWidget()
        form_layout = QFormLayout(form_container)
        form_layout.setContentsMargins(10, 10, 10, 10)
        form_layout.setSpacing(8)

        self.title_edit = QLineEdit()
        form_layout.addRow("经验标题：", self.title_edit)

        self.topic_combo = QComboBox()
        for code, name in TOPICS.items():
            self.topic_combo.addItem(name, code)
        form_layout.addRow("主题分类：", self.topic_combo)

        self.subjects_edit = QLineEdit()
        self.subjects_edit.setPlaceholderText("多个科目以逗号分隔，如：数学, 物理")
        form_layout.addRow("涉及科目：", self.subjects_edit)

        self.contributor_combo = QComboBox()
        for c in self.library_data.get("contributors", []):
            self.contributor_combo.addItem(f"{c['alias']} ({c['id']})", c["id"])
        form_layout.addRow("贡献者：", self.contributor_combo)

        self.problem_edit = QPlainTextEdit()
        self.problem_edit.setMaximumHeight(65)
        self.problem_edit.setPlaceholderText("此经验针对的具体痛点或问题")
        form_layout.addRow("针对问题：", self.problem_edit)

        ctx_group = QGroupBox("情境与背景")
        ctx_form = QFormLayout(ctx_group)
        self.stage_edit = QLineEdit()
        self.stage_edit.setPlaceholderText("例如：高三一轮复习 / 暑期")
        ctx_form.addRow("所处学段：", self.stage_edit)
        self.baseline_edit = QLineEdit()
        self.baseline_edit.setPlaceholderText("例如：平时模考90分左右")
        ctx_form.addRow("初始基线：", self.baseline_edit)
        self.goal_edit = QLineEdit()
        self.goal_edit.setPlaceholderText("例如：突破120分，稳住基础题")
        ctx_form.addRow("期望目标：", self.goal_edit)
        self.constraints_edit = QLineEdit()
        self.constraints_edit.setPlaceholderText("约束条件，逗号分隔，如：不报辅导班, 每天晚自习1小时")
        ctx_form.addRow("约束条件：", self.constraints_edit)
        form_layout.addRow(ctx_group)

        self.steps_edit = QPlainTextEdit()
        self.steps_edit.setMaximumHeight(85)
        self.steps_edit.setPlaceholderText("具体操作步骤与做法，每行一步")
        form_layout.addRow("具体步骤：", self.steps_edit)

        self.rationale_edit = QPlainTextEdit()
        self.rationale_edit.setMaximumHeight(65)
        self.rationale_edit.setPlaceholderText("核心依据、原理或为什么有效")
        form_layout.addRow("依据原理：", self.rationale_edit)

        self.outcome_edit = QPlainTextEdit()
        self.outcome_edit.setMaximumHeight(65)
        self.outcome_edit.setPlaceholderText("实际观察到的成效或结果")
        form_layout.addRow("观察成效：", self.outcome_edit)

        self.limitations_edit = QPlainTextEdit()
        self.limitations_edit.setMaximumHeight(60)
        self.limitations_edit.setPlaceholderText("适用边界与注意事项，每行一条")
        form_layout.addRow("适用局限：", self.limitations_edit)

        self.questions_edit = QPlainTextEdit()
        self.questions_edit.setMaximumHeight(60)
        self.questions_edit.setPlaceholderText("待澄清或留给后续探索的问题，每行一个")
        form_layout.addRow("待澄清问题：", self.questions_edit)

        self.review_combo = QComboBox()
        self.review_combo.addItem("草稿 (draft)", "draft")
        self.review_combo.addItem("已审核 (reviewed)", "reviewed")
        form_layout.addRow("审核状态：", self.review_combo)

        self.evidence_container = QWidget()
        self.evidence_layout = QVBoxLayout(self.evidence_container)
        self.evidence_layout.setContentsMargins(0, 0, 0, 0)
        self.evidence_layout.setSpacing(6)
        form_layout.addRow("证据记录：", self.evidence_container)

        form_scroll.setWidget(form_container)
        self.tabs.addTab(form_scroll, "表单编辑器（结构化）")

        # Tab 1: JSON Editor
        json_container = QWidget()
        json_layout = QVBoxLayout(json_container)
        json_layout.setContentsMargins(8, 8, 8, 8)
        json_hint = QLabel("提示：下方为本条经验在 JSON 内单独对应的原文片段，可直接手动修改。保存前将自动校验格式与引用。")
        json_hint.setStyleSheet("color:#656d82;font-size:12px;")
        json_layout.addWidget(json_hint)
        self.json_edit = QPlainTextEdit()
        self.json_edit.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-size: 13px;")
        json_layout.addWidget(self.json_edit, 1)
        self.tabs.addTab(json_container, "JSON 原文")

        layout.addWidget(self.tabs, 1)

        self.evidence_editors = []
        self.populate_form_from_entry()

    def populate_form_from_entry(self):
        self.title_edit.setText(self.entry.get("title", ""))
        topic_idx = self.topic_combo.findData(self.entry.get("topic", ""))
        if topic_idx >= 0:
            self.topic_combo.setCurrentIndex(topic_idx)
        self.subjects_edit.setText("，".join(self.entry.get("subjects", [])))
        contrib_idx = self.contributor_combo.findData(self.entry.get("contributor_id", ""))
        if contrib_idx >= 0:
            self.contributor_combo.setCurrentIndex(contrib_idx)
        self.problem_edit.setPlainText(self.entry.get("problem", ""))
        ctx = self.entry.get("context", {}) or {}
        self.stage_edit.setText(ctx.get("stage") or "")
        self.baseline_edit.setText(ctx.get("baseline") or "")
        self.goal_edit.setText(ctx.get("goal") or "")
        self.constraints_edit.setText("，".join(ctx.get("constraints") or []))
        self.steps_edit.setPlainText("\n".join(self.entry.get("steps", [])))
        self.rationale_edit.setPlainText(self.entry.get("rationale") or "")
        self.outcome_edit.setPlainText(self.entry.get("observed_outcome") or "")
        self.limitations_edit.setPlainText("\n".join(self.entry.get("limitations", [])))
        self.questions_edit.setPlainText("\n".join(self.entry.get("open_questions", [])))

        review_status = self.entry.get("review", {}).get("status", "draft")
        self.review_combo.setCurrentIndex(1 if review_status == "reviewed" else 0)

        self.evidence_editors = []
        while self.evidence_layout.count():
            item = self.evidence_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for i, ev in enumerate(self.entry.get("evidence", [])):
            ev_box = QFrame()
            ev_box.setStyleSheet("background:#f9fafc;border:1px solid #e2e5ef;border-radius:6px;padding:6px;")
            ev_col = QVBoxLayout(ev_box)
            ev_col.setContentsMargins(6, 6, 6, 6)
            ev_header = QHBoxLayout()
            basis_combo = QComboBox()
            for b_code, b_name in [("first-person", "亲身经历"), ("second-hand", "间接转述"), ("uncertain", "不确定")]:
                basis_combo.addItem(b_name, b_code)
            b_idx = basis_combo.findData(ev.get("basis", "first-person"))
            if b_idx >= 0:
                basis_combo.setCurrentIndex(b_idx)
            ev_header.addWidget(QLabel(f"来源 #{i+1}（{ev.get('source_type', 'text')} / {ev.get('source_id', '')}）:"))
            ev_header.addWidget(QLabel("依据类型:"))
            ev_header.addWidget(basis_combo)
            ev_header.addStretch()
            ev_col.addLayout(ev_header)
            summary_edit = QLineEdit(ev.get("summary", ""))
            summary_edit.setPlaceholderText("证据来源摘要")
            ev_col.addWidget(summary_edit)
            self.evidence_layout.addWidget(ev_box)
            self.evidence_editors.append((ev, basis_combo, summary_edit))

        self.json_edit.setPlainText(json.dumps(self.entry, ensure_ascii=False, indent=2))

    def sync_form_to_entry(self):
        self.entry["title"] = self.title_edit.text().strip()
        self.entry["topic"] = self.topic_combo.currentData()
        self.entry["subjects"] = [s.strip() for s in self.subjects_edit.text().replace("，", ",").split(",") if s.strip()]
        self.entry["contributor_id"] = self.contributor_combo.currentData()
        self.entry["problem"] = self.problem_edit.toPlainText().strip()
        if "context" not in self.entry or not isinstance(self.entry["context"], dict):
            self.entry["context"] = {}
        self.entry["context"]["stage"] = self.stage_edit.text().strip() or None
        self.entry["context"]["baseline"] = self.baseline_edit.text().strip() or None
        self.entry["context"]["goal"] = self.goal_edit.text().strip() or None
        self.entry["context"]["constraints"] = [s.strip() for s in self.constraints_edit.text().replace("，", ",").split(",") if s.strip()]
        steps = [s.strip() for s in self.steps_edit.toPlainText().splitlines() if s.strip()]
        self.entry["steps"] = steps if steps else self.entry.get("steps", [""])
        self.entry["rationale"] = self.rationale_edit.toPlainText().strip() or None
        self.entry["observed_outcome"] = self.outcome_edit.toPlainText().strip() or None
        self.entry["limitations"] = [s.strip() for s in self.limitations_edit.toPlainText().splitlines() if s.strip()]
        self.entry["open_questions"] = [s.strip() for s in self.questions_edit.toPlainText().splitlines() if s.strip()]

        status = self.review_combo.currentData()
        if status == "reviewed":
            if self.entry.get("review", {}).get("status") == "reviewed" and self.entry.get("review", {}).get("reviewed_at"):
                pass
            else:
                self.entry["review"] = {"status": "reviewed", "reviewed_at": now()}
        else:
            self.entry["review"] = {"status": "draft", "reviewed_at": None}

        for ev, basis_combo, summary_edit in self.evidence_editors:
            ev["basis"] = basis_combo.currentData()
            ev["summary"] = summary_edit.text().strip()

    def on_tab_changed(self, index):
        if index == 1:
            try:
                self.sync_form_to_entry()
                self.json_edit.setPlainText(json.dumps(self.entry, ensure_ascii=False, indent=2))
            except Exception:
                pass
        elif index == 0:
            text = self.json_edit.toPlainText()
            try:
                parsed = parse_json(text)
                if not isinstance(parsed, dict):
                    raise ValueError
                self.entry = parsed
                self.populate_form_from_entry()
            except Exception:
                QMessageBox.warning(self, "JSON 格式有误", "当前 JSON 内容无法正确解析，请修正格式后再切换至表单视图。")
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(1)
                self.tabs.blockSignals(False)

    def reset_edit(self):
        self.entry = copy.deepcopy(self.original_entry)
        self.populate_form_from_entry()
        self.tabs.setCurrentIndex(0)

    def save_edit(self):
        try:
            if self.tabs.currentIndex() == 1:
                parsed = parse_json(self.json_edit.toPlainText())
                if not isinstance(parsed, dict):
                    raise UserError("JSON 内容必须是对象格式。")
                self.entry = parsed
            else:
                self.sync_form_to_entry()

            validate_experience(self.entry, self.library_data)
            if self.on_save:
                self.on_save(copy.deepcopy(self.entry))
        except UserError as exc:
            QMessageBox.warning(self, "经验尚未保存", str(exc))
        except Exception as exc:
            QMessageBox.warning(self, "经验尚未保存", f"保存检查未通过：{exc}")


class ExperienceEditorDialog(QDialog):
    def __init__(self, entry: dict, library_data: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"编辑经验 · {entry.get('title', '')} ({entry.get('id', '')})")
        self.resize(880, 760)
        self.result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        self.widget = ExperienceEditorWidget(
            entry,
            library_data,
            on_save=self.handle_save,
            on_close=self.reject,
            is_dialog=True,
            parent=self
        )
        layout.addWidget(self.widget)

    def handle_save(self, updated_entry):
        self.result = updated_entry
        self.accept()


class MergeLibrariesDialog(QDialog):
    def __init__(self, loaded_libraries: dict[str, tuple[Path, dict]], default_dir: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("合并经验库")
        self.resize(780, 620)
        self.default_dir = default_dir
        self.libraries = dict(loaded_libraries)
        self.result = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        note = QLabel("选择需要合并的经验库（至少 2 个），设置新库名称与去重规则。合并将生成一个完整独立的新经验库。")
        note.setWordWrap(True)
        layout.addWidget(note)

        list_header = QHBoxLayout()
        list_header.addWidget(QLabel("<b>请勾选要合并的经验库：</b>"))
        list_header.addStretch()
        add_btn = QPushButton("添加外部经验库 JSON...")
        add_btn.clicked.connect(self.add_external_library)
        list_header.addWidget(add_btn)
        layout.addLayout(list_header)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["选择", "经验库名称与路径", "条目统计"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setColumnWidth(0, 50)
        self.table.setColumnWidth(2, 160)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        sel_all = QPushButton("全选")
        sel_all.clicked.connect(lambda: self.set_checked(True))
        btn_row.addWidget(sel_all)
        sel_none = QPushButton("清空选择")
        sel_none.clicked.connect(lambda: self.set_checked(False))
        btn_row.addWidget(sel_none)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        param_group = QGroupBox("新经验库参数")
        form = QFormLayout(param_group)
        self.title_edit = QLineEdit("合并经验库")
        form.addRow("新经验库名称：", self.title_edit)

        self.dedup_check = QCheckBox("自动去重合并语义完全相同的经验（推荐）")
        self.dedup_check.setChecked(True)
        form.addRow("", self.dedup_check)

        self.contrib_check = QCheckBox("同名同届同省的贡献者自动合并为一个贡献者（推荐）")
        self.contrib_check.setChecked(True)
        form.addRow("", self.contrib_check)

        self.review_combo = QComboBox()
        self.review_combo.addItem("全部重置为草稿（推荐合并后重新核对审核）", True)
        self.review_combo.addItem("保留各经验原有的审核状态", False)
        form.addRow("审核状态设置：", self.review_combo)
        layout.addWidget(param_group)

        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Ok).setText("合并并创建新经验库")
        actions.button(QDialogButtonBox.StandardButton.Ok).setObjectName("primary")
        actions.accepted.connect(self.execute_merge)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

        self.refresh_table()

    def refresh_table(self):
        self.table.setRowCount(len(self.libraries))
        for row, (key, (path, data)) in enumerate(self.libraries.items()):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked)
            check.setData(Qt.ItemDataRole.UserRole, key)
            self.table.setItem(row, 0, check)

            info = QTableWidgetItem(f"{data['title']}\n{path}")
            info.setToolTip(str(path))
            self.table.setItem(row, 1, info)

            stats = QTableWidgetItem(f"{len(data['experiences'])} 条经验 · {len(data['contributors'])} 位贡献者 · {format_size(path)}")
            self.table.setItem(row, 2, stats)

    def set_checked(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item:
                item.setCheckState(state)

    def add_external_library(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择要合并的经验库 JSON 文件", str(self.default_dir), "经验库 (*.json)")
        for p in paths:
            try:
                data = load_library(Path(p))
                key = data["library_id"]
                self.libraries[key] = (Path(p), data)
            except UserError as exc:
                QMessageBox.warning(self, "无法加载文件", f"文件 {Path(p).name} 无法作为经验库加载：{exc}")
        self.refresh_table()

    def execute_merge(self):
        selected_libs = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                key = item.data(Qt.ItemDataRole.UserRole)
                selected_libs.append(self.libraries[key][1])
        if len(selected_libs) < 2:
            QMessageBox.warning(self, "请选择经验库", "请至少勾选 2 个经验库进行合并。")
            return
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "名称不能为空", "请输入新经验库的名称。")
            return
        try:
            merged = merge_libraries(
                selected_libs,
                title,
                deduplicate=self.dedup_check.isChecked(),
                merge_contributors=self.contrib_check.isChecked(),
                reset_review=self.review_combo.currentData(),
            )
            self.result = (merged, title)
            self.accept()
        except UserError as exc:
            QMessageBox.warning(self, "合并失败", str(exc))


class SplitLibraryDialog(QDialog):
    def __init__(self, loaded_libraries: dict[str, tuple[Path, dict]], current_library_id: str | None,
                 preselected_entry_ids: set[str] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("分离经验库")
        self.resize(800, 660)
        self.libraries = loaded_libraries
        self.preselected_entry_ids = preselected_entry_ids or set()
        self.result = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        note = QLabel("从已有经验库中提取经验并分离为独立的全新经验库。支持按条目、主题或贡献者分离，并可设置新库名称等参数。")
        note.setWordWrap(True)
        layout.addWidget(note)

        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("<b>来源经验库：</b>"))
        self.source_combo = QComboBox()
        for key, (path, lib) in self.libraries.items():
            self.source_combo.addItem(f"{lib['title']} ({len(lib['experiences'])} 条经验 · {format_size(path)})", key)
        if current_library_id:
            idx = self.source_combo.findData(current_library_id)
            if idx >= 0:
                self.source_combo.setCurrentIndex(idx)
        self.source_combo.currentIndexChanged.connect(self.on_source_changed)
        source_row.addWidget(self.source_combo, 1)
        layout.addLayout(source_row)

        self.tabs = QTabWidget()

        # Tab 1: 按选定经验条目分离
        tab_entries = QWidget()
        tab_entries_layout = QVBoxLayout(tab_entries)
        tab_entries_layout.setContentsMargins(4, 8, 4, 4)
        self.entries_table = QTableWidget(0, 4)
        self.entries_table.setHorizontalHeaderLabels(["选择", "经验标题", "贡献者", "主题"])
        self.entries_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.entries_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.entries_table.verticalHeader().setVisible(False)
        self.entries_table.setColumnWidth(0, 50)
        self.entries_table.setColumnWidth(2, 100)
        self.entries_table.setColumnWidth(3, 100)
        tab_entries_layout.addWidget(self.entries_table)

        btn_row = QHBoxLayout()
        sel_all = QPushButton("全选")
        sel_all.clicked.connect(lambda: self.set_entries_checked(True))
        btn_row.addWidget(sel_all)
        sel_none = QPushButton("清空")
        sel_none.clicked.connect(lambda: self.set_entries_checked(False))
        btn_row.addWidget(sel_none)
        if self.preselected_entry_ids:
            sel_pre = QPushButton("按主界面勾选")
            sel_pre.clicked.connect(self.select_preselected)
            btn_row.addWidget(sel_pre)
        btn_row.addStretch()
        tab_entries_layout.addLayout(btn_row)
        self.tabs.addTab(tab_entries, "按选定经验条目分离")

        # Tab 2: 按主题分离
        tab_topics = QWidget()
        tab_topics_layout = QVBoxLayout(tab_topics)
        tab_topics_layout.setContentsMargins(10, 10, 10, 10)
        tab_topics_layout.addWidget(QLabel("勾选需要分离出的主题（将提取该主题下的所有经验）："))
        self.topic_checks = {}
        for code, name in TOPICS.items():
            chk = QCheckBox(name)
            chk.toggled.connect(self.update_default_title)
            tab_topics_layout.addWidget(chk)
            self.topic_checks[code] = chk
        tab_topics_layout.addStretch()
        self.tabs.addTab(tab_topics, "按主题分离")

        # Tab 3: 按贡献者分离
        tab_contribs = QWidget()
        tab_contribs_layout = QVBoxLayout(tab_contribs)
        tab_contribs_layout.setContentsMargins(10, 10, 10, 10)
        tab_contribs_layout.addWidget(QLabel("选择要独立分离出的贡献者："))
        self.contrib_combo = QComboBox()
        self.contrib_combo.currentIndexChanged.connect(self.update_default_title)
        tab_contribs_layout.addWidget(self.contrib_combo)
        tab_contribs_layout.addStretch()
        self.tabs.addTab(tab_contribs, "按贡献者分离")

        self.tabs.currentChanged.connect(self.update_default_title)
        layout.addWidget(self.tabs, 1)

        param_group = QGroupBox("新经验库参数")
        form = QFormLayout(param_group)
        self.title_edit = QLineEdit()
        form.addRow("新经验库名称：", self.title_edit)

        self.remove_check = QCheckBox("从原经验库中移除已分离的经验（若不勾选，原库中将保留副本）")
        form.addRow("", self.remove_check)
        layout.addWidget(param_group)

        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Ok).setText("执行分离并创建新经验库")
        actions.button(QDialogButtonBox.StandardButton.Ok).setObjectName("primary")
        actions.accepted.connect(self.execute_split)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

        self.on_source_changed()

    def on_source_changed(self):
        source_key = self.source_combo.currentData()
        if not source_key or source_key not in self.libraries:
            return
        _, lib = self.libraries[source_key]
        people = {c["id"]: c["alias"] for c in lib.get("contributors", [])}

        self.entries_table.setRowCount(len(lib.get("experiences", [])))
        for r, exp in enumerate(lib.get("experiences", [])):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            chk.setCheckState(Qt.CheckState.Checked if exp["id"] in self.preselected_entry_ids else Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, exp["id"])
            self.entries_table.setItem(r, 0, chk)
            self.entries_table.setItem(r, 1, QTableWidgetItem(exp.get("title", "")))
            self.entries_table.setItem(r, 2, QTableWidgetItem(people.get(exp.get("contributor_id"), "")))
            self.entries_table.setItem(r, 3, QTableWidgetItem(TOPICS.get(exp.get("topic"), "")))

        self.contrib_combo.clear()
        for c in lib.get("contributors", []):
            count = sum(1 for e in lib.get("experiences", []) if e.get("contributor_id") == c["id"])
            self.contrib_combo.addItem(f"{c['alias']} ({count} 条经验)", c["id"])

        self.update_default_title()

    def select_preselected(self):
        for r in range(self.entries_table.rowCount()):
            item = self.entries_table.item(r, 0)
            if item:
                eid = item.data(Qt.ItemDataRole.UserRole)
                item.setCheckState(Qt.CheckState.Checked if eid in self.preselected_entry_ids else Qt.CheckState.Unchecked)

    def set_entries_checked(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for r in range(self.entries_table.rowCount()):
            item = self.entries_table.item(r, 0)
            if item:
                item.setCheckState(state)

    def update_default_title(self):
        source_key = self.source_combo.currentData()
        if not source_key or source_key not in self.libraries:
            return
        source_title = self.libraries[source_key][1].get("title", "经验库")
        tab_idx = self.tabs.currentIndex()
        if tab_idx == 0:
            self.title_edit.setText(f"{source_title}-提取分离")
        elif tab_idx == 1:
            chosen = [TOPICS[c] for c, chk in self.topic_checks.items() if chk.isChecked()]
            suffix = "、".join(chosen) if chosen else "主题"
            self.title_edit.setText(f"{source_title}-{suffix}")
        elif tab_idx == 2:
            c_text = self.contrib_combo.currentText().split(" (")[0]
            self.title_edit.setText(f"{source_title}-{c_text or '贡献者'}")

    def execute_split(self):
        source_key = self.source_combo.currentData()
        if not source_key or source_key not in self.libraries:
            QMessageBox.warning(self, "请选择来源", "请选择有效的来源经验库。")
            return
        source_path, source_lib = self.libraries[source_key]

        selected_eids = set()
        tab_idx = self.tabs.currentIndex()
        if tab_idx == 0:
            for r in range(self.entries_table.rowCount()):
                item = self.entries_table.item(r, 0)
                if item and item.checkState() == Qt.CheckState.Checked:
                    selected_eids.add(item.data(Qt.ItemDataRole.UserRole))
        elif tab_idx == 1:
            chosen_topics = {c for c, chk in self.topic_checks.items() if chk.isChecked()}
            selected_eids = {e["id"] for e in source_lib.get("experiences", []) if e.get("topic") in chosen_topics}
        elif tab_idx == 2:
            chosen_cid = self.contrib_combo.currentData()
            selected_eids = {e["id"] for e in source_lib.get("experiences", []) if e.get("contributor_id") == chosen_cid}

        if not selected_eids:
            QMessageBox.warning(self, "未选择经验", "请至少勾选或筛选出一条要分离的经验。")
            return

        new_title = self.title_edit.text().strip()
        if not new_title:
            QMessageBox.warning(self, "名称不能为空", "请输入新经验库的名称。")
            return

        remove_from_source = self.remove_check.isChecked()
        try:
            new_lib, updated_source = split_library(
                source_lib,
                selected_eids,
                new_title,
                remove_from_source=remove_from_source,
            )
            self.result = (new_lib, updated_source, remove_from_source, source_key)
            self.accept()
        except UserError as exc:
            QMessageBox.warning(self, "分离失败", str(exc))

