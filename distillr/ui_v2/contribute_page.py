"""模块化 UI (v2) · 贡献经验与多轮访谈页面模块 (ContributePage)。"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..dialogs import BatchImageDialog, ImageDialog
from ..errors import UserError
from ..interview import PAIN_POINT_PROMPTS, compute_coverage, select_questions
from ..library import (
    TOPICS,
    add_contributor,
    library_filename,
    load_library,
    load_library_snapshot,
    new_library,
    save_library,
    touch,
)
from ..media import prepare_images
from ..privacy import redact
from ..workflows import ContributionSession
from .style import (
    CollapsibleSectionCard,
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


class ContributePage(QWidget):
    """三步式模块化经验贡献工作台：
    步骤 1：可折叠的贡献者档案与目标库配置卡
    步骤 2：直观的分段输入模式切换与访谈议程状态栏
    步骤 3：多模态资料抽屉 + 访谈对话区 + 防误触发送台
    """

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__(parent)
        self.host = host
        self._pending_pain_points: list[str] = []
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(10)

        # 0. 页面头部栏
        header = PageHeaderBar(
            "贡献经验",
            "从聊天截图、本人自述或多轮访谈中提炼结构化学习方法，沉淀至本地经验库。",
            help_text=(
                "步骤 1：填写贡献者化名与目标库名称，点击“开始整理”（开始后档案卡会自动收起以腾出空间）。\n"
                "步骤 2：用分段栏切换“聊天记录/截图”、“本人文字分享”或“回答助教提问”。\n"
                "步骤 3：聊天截图每批最多发送 20 段，支持双击预览与涂黑遮挡；勾选发送同意框后即可提炼。"
            ),
        )
        layout.addWidget(header)

        # 1. 步骤一：可折叠的贡献者档案与目标库卡片
        self.profile_card = CollapsibleSectionCard(
            "贡献者与经验库",
            step_badge="1",
            summary_text="尚未开始整理",
            expanded=True,
        )
        self.profile_card.header_actions.addWidget(
            make_button("恢复进度…", self.resume_contribution)
        )
        self.profile_card.header_actions.addWidget(
            make_button("开始整理", self.start_contribution, primary=True)
        )

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("目标经验库"))
        self.target_library = QComboBox()
        self.target_library.setMinimumWidth(180)
        self.target_library.currentIndexChanged.connect(self.refresh_people)
        row1.addWidget(self.target_library)

        row1.addWidget(QLabel("贡献者"))
        self.target_person = QComboBox()
        self.target_person.setMinimumWidth(130)
        self.target_person.currentIndexChanged.connect(self.load_contributor_profile)
        row1.addWidget(self.target_person)

        row1.addWidget(QLabel("化名"))
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("必填，如：林学长")
        self.alias.setMaximumWidth(150)
        row1.addWidget(self.alias)

        row1.addWidget(QLabel("库名称"))
        self.library_title = QLineEdit()
        self.library_title.setPlaceholderText("自定经验库名称（可选）")
        row1.addWidget(self.library_title, 1)
        row1.addWidget(make_button("保存名称", self.rename_contribution))
        self.profile_card.body_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(QLabel("高考年份"))
        self.year = QSpinBox()
        self.year.setRange(0, 2200)
        self.year.setSpecialValueText("未知")
        self.year.setValue(0)
        self.year.setMinimumWidth(110)
        self.year.setToolTip("高考年份，未知时保留 0")
        row2.addWidget(self.year)

        row2.addWidget(QLabel("选科组合"))
        self.subjects = QLineEdit()
        self.subjects.setPlaceholderText("逗号分隔，如：物理，化学，生物")
        row2.addWidget(self.subjects, 1)
        self.profile_card.body_layout.addLayout(row2)
        layout.addWidget(self.profile_card)

        # 2. 步骤二：输入模式切换与访谈议程控制条
        mode_card = QFrame()
        mode_card.setObjectName("toolbarFrame")
        mode_outer = QVBoxLayout(mode_card)
        mode_outer.setContentsMargins(12, 8, 12, 8)
        mode_outer.setSpacing(8)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        step2_badge = QLabel("2")
        step2_badge.setObjectName("stepBadge")
        mode_row.addWidget(step2_badge)

        self.material_mode = SegmentedBar(
            [
                ("聊天记录 / 截图", "chat"),
                ("本人文字分享", "self"),
                ("回答助教提问", "interview"),
            ]
        )
        mode_row.addWidget(self.material_mode)

        # 保留隐藏的 input_kind 以完全兼容原有状态机与测试逻辑
        self.input_kind = QComboBox()
        self.input_kind.addItem("补充资料", "text")
        self.input_kind.addItem("回答访谈", "interview")
        self.input_kind.hide()

        self.speaker_toggle = QCheckBox("指定说话者")
        mode_row.addWidget(self.speaker_toggle)

        self.interview_status = StatusPill("访谈未启动 · 覆盖 0/6 类", variant="muted")
        mode_row.addWidget(self.interview_status)
        mode_row.addStretch(1)

        self.topic_btn = make_button(
            "访谈范围 (6/6)",
            lambda: self.topic_panel.setVisible(not self.topic_panel.isVisible()),
        )
        mode_row.addWidget(self.topic_btn)
        self.pain_point_btn = make_button("痛点唤醒 (0)", lambda: self.pain_point_panel.setVisible(not self.pain_point_panel.isVisible()))
        mode_row.addWidget(self.pain_point_btn)
        mode_row.addWidget(make_button("跳过本轮", self.skip_interview))
        mode_row.addWidget(make_button("结束并去审核", self.finish_interview))
        mode_outer.addLayout(mode_row)

        # 说话者线索子行（仅聊天模式且勾选时展开）
        self.speaker_details = QFrame()
        self.speaker_details.setObjectName("subCard")
        speaker_row = QHBoxLayout(self.speaker_details)
        speaker_row.setContentsMargins(10, 6, 10, 6)
        speaker_row.addWidget(QLabel("聊天记录里哪位是经验提供者？"))
        self.speaker = QComboBox()
        self.speaker.setEditable(True)
        self.speaker.addItems(
            ["让助教根据内容判断", "右侧发言者", "左侧发言者", "文字中明确标注的贡献者"]
        )
        speaker_row.addWidget(self.speaker, 1)
        self.mode_note = make_caption("")
        speaker_row.addWidget(self.mode_note)
        self.speaker_details.hide()
        mode_outer.addWidget(self.speaker_details)

        # 六大访谈主题折叠面板
        self.topic_panel = QFrame()
        self.topic_panel.setObjectName("subCard")
        topic_layout = QGridLayout(self.topic_panel)
        topic_layout.setContentsMargins(12, 8, 12, 8)
        self.topic_checks: dict[str, QCheckBox] = {}
        for i, (key, title) in enumerate(TOPICS.items()):
            check = QCheckBox(title)
            check.setChecked(True)
            check.toggled.connect(self._update_topic_btn_label)
            self.topic_checks[key] = check
            topic_layout.addWidget(check, i // 3, i % 3)
        btn_all = make_button("全选", lambda: [c.setChecked(True) for c in self.topic_checks.values()])
        btn_none = make_button("取消全选", lambda: [c.setChecked(False) for c in self.topic_checks.values()])
        btn_all.resize(80, 32)
        btn_none.resize(80, 32)
        topic_layout.addWidget(btn_all, 0, 3)
        topic_layout.addWidget(btn_none, 1, 3)
        self.topic_panel.resize(600, 76)
        self.topic_panel.hide()
        mode_outer.addWidget(self.topic_panel)
        self.pain_point_panel = QFrame()
        self.pain_point_panel.setObjectName("subCard")
        pain_layout = QGridLayout(self.pain_point_panel)
        self.pain_point_checks = {}
        for i, label in enumerate(PAIN_POINT_PROMPTS):
            check = QCheckBox(label)
            check.toggled.connect(self._update_pain_point_label)
            self.pain_point_checks[label] = check
            pain_layout.addWidget(check, i // 5, i % 5)
        queue_btn = make_button("围绕勾选痛点提问", self.queue_pain_points)
        queue_btn.setFixedHeight(32)
        pain_layout.addWidget(queue_btn, 2, 0, 1, 2)
        self.pain_point_panel.resize(700, 120)
        self.pain_point_panel.hide()
        mode_outer.addWidget(self.pain_point_panel)
        layout.addWidget(mode_card)

        # 3. 步骤三：主工作区分栏（左侧原始资料切片面板 + 右侧访谈与提炼日志）
        split = QSplitter()
        split.setHandleWidth(12)
        split.setChildrenCollapsible(False)

        left = QFrame()
        left.setObjectName("sourcePanel")
        materials_layout = QVBoxLayout(left)
        materials_layout.setContentsMargins(14, 14, 14, 14)
        materials_layout.setSpacing(8)

        mat_head = QHBoxLayout()
        mat_head.addWidget(make_section_title("原始图片 / PDF 片段"))
        mat_head.addStretch(1)
        materials_layout.addLayout(mat_head)

        materials_layout.addWidget(
            make_button("导入长截图或 PDF…", self.import_media, primary=False)
        )

        self.materials = QListWidget()
        self.materials.setObjectName("sourceList")
        self.materials_hint = EmptyHint(
            self.materials, "支持自动切分长图与 PDF\n双击片段可预览与涂黑遮挡"
        )
        self.materials.itemDoubleClicked.connect(self.preview_image)
        self.materials.itemChanged.connect(self.update_material_count)
        materials_layout.addWidget(self.materials, 1)

        self.material_count = StatusPill("已选 0 / 20 个片段", variant="muted")
        materials_layout.addWidget(self.material_count)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(5)
        sel_row.addWidget(make_button("全选", lambda: self._set_all_materials(True)))
        sel_row.addWidget(make_button("取消全选", lambda: self._set_all_materials(False)))
        materials_layout.addLayout(sel_row)

        materials_layout.addWidget(
            make_button("选择下一批（最多20个）", self.select_next_materials)
        )

        edit_row = QHBoxLayout()
        edit_row.setSpacing(5)
        edit_row.addWidget(make_button("预览 / 遮挡", self.preview_image))
        edit_row.addWidget(make_button("批量裁切", self.batch_images))
        materials_layout.addLayout(edit_row)

        self.materials_panel = QScrollArea()
        self.materials_panel.setWidgetResizable(True)
        self.materials_panel.setFrameShape(QFrame.Shape.NoFrame)
        self.materials_panel.setMinimumWidth(235)
        self.materials_panel.setMaximumWidth(285)
        self.materials_panel.setWidget(left)
        split.addWidget(self.materials_panel)

        self.contribution_log = QTextBrowser()
        self.contribution_log.setObjectName("conversation")
        self.contribution_log.setOpenLinks(False)
        self.contribution_log.setOpenExternalLinks(False)
        self.contribution_log.anchorClicked.connect(
            lambda url: show_source_details(self.contribution_log, url)
        )
        render_welcome(
            self.contribution_log,
            "从一段经历开始。",
            "先填写化名，点击“开始整理”。<br>选择聊天记录、本人文字分享，或回答助教提问。<br><br>"
            "助教会整理已有信息，再追问缺少的部分；进度可随时保存。",
        )
        split.addWidget(self.contribution_log)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)

        # 4. 底部防误触发送台
        composer = QFrame()
        composer.setObjectName("composer")
        editor = QVBoxLayout(composer)
        editor.setContentsMargins(14, 10, 14, 10)
        editor.setSpacing(6)

        self.material_text = ShortcutMessageInput()
        self.material_text.setFixedHeight(64)
        self.material_text.submitted.connect(self.process_contribution)
        editor.addWidget(self.material_text)

        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(8)
        self.send_consent = QCheckBox("已检查本批资料，允许发送到所配置的模型服务")
        self.material_text.textChanged.connect(self.revoke_send_consent)
        self.speaker.currentTextChanged.connect(self.revoke_send_consent)
        self.input_kind.currentIndexChanged.connect(self.revoke_send_consent)
        self.material_mode.currentIndexChanged.connect(self.revoke_send_consent)
        bottom_bar.addWidget(self.send_consent)
        bottom_bar.addStretch(1)
        bottom_bar.addWidget(make_button("导入文字文件…", self.import_text))
        bottom_bar.addWidget(make_button("保存进度 / 暂停", self.pause_contribution))
        bottom_bar.addWidget(
            make_button("提炼 / 继续访谈", self.process_contribution, primary=True)
        )
        editor.addLayout(bottom_bar)
        layout.addWidget(composer)

        self.material_mode.currentIndexChanged.connect(self.update_material_mode)
        self.input_kind.currentIndexChanged.connect(self.follow_interview_mode)
        self.speaker_toggle.toggled.connect(
            lambda checked: self.speaker_details.setVisible(
                checked and self.material_mode.currentData() == "chat"
            )
        )
        self.update_material_mode()

    def _update_topic_btn_label(self):
        selected = sum(c.isChecked() for c in self.topic_checks.values())
        self.topic_btn.setText(f"访谈范围 ({selected}/{len(self.topic_checks)})")
        self.update_interview_status()

    def _update_pain_point_label(self):
        self.pain_point_btn.setText(f"痛点唤醒 ({sum(c.isChecked() for c in self.pain_point_checks.values())})")

    def queue_pain_points(self):
        selected = [p for p, check in self.pain_point_checks.items() if check.isChecked()]
        if not selected:
            return
        if self.host.contribution:
            state = self.host.contribution.state
            control = state.setdefault("interview_control", {})
            control["expansion_enabled"] = True
            control["queued_pain_points"] = list(dict.fromkeys(control.get("queued_pain_points", []) + selected))
            self.host.workspace.save_session(state)
        else:
            self._pending_pain_points = list(dict.fromkeys(self._pending_pain_points + selected))
        if not self.material_text.toPlainText().strip():
            self.material_mode.setCurrentIndex(2)
            self.material_text.setPlainText("我想聊聊" + "、".join(f"【{p}】" for p in selected) + "的经历：")
        self.pain_point_panel.hide()

    def _set_all_materials(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.materials.count()):
            item = self.materials.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(state)

    def update_material_mode(self, *_):
        mode = self.material_mode.currentData()
        self.input_kind.blockSignals(True)
        self.input_kind.setCurrentIndex(1 if mode == "interview" else 0)
        self.input_kind.blockSignals(False)
        self.speaker_toggle.setVisible(mode == "chat")
        self.speaker_details.setVisible(mode == "chat" and self.speaker_toggle.isChecked())
        self.materials_panel.setVisible(mode == "chat")
        notes = {
            "chat": "助教先识别说话者，分不清时再向你确认。",
            "self": "直接分享自己的做法、背景与效果。",
            "interview": "直接回答助教的问题，无需选择说话者。",
        }
        self.mode_note.setText(notes[mode])
        self.material_text.setPlaceholderText(
            {
                "chat": "粘贴聊天文字，或从左侧勾选截图 / PDF 片段后发送（每批最多 12000 字）…  [Ctrl+Enter 发送]",
                "self": "例如：我高三时数学计算经常丢分，后来尝试了……  [Ctrl+Enter 发送]",
                "interview": "在这里直接回答助教刚才的问题，补充细节或要求修改/删除刚才的条目…  [Ctrl+Enter 发送]",
            }[mode]
        )

    def follow_interview_mode(self):
        if self.input_kind.currentData() == "interview":
            self.material_mode.setCurrentIndex(2)
        elif self.material_mode.currentData() == "interview":
            self.material_mode.setCurrentIndex(0)

    def contribution_speaker_hint(self) -> str:
        if self.input_kind.currentData() == "interview":
            return "本轮是贡献者本人对助教问题的回答，无需判断聊天位置。"
        if self.material_mode.currentData() == "self":
            return "全文为贡献者本人的文字自述。"
        return self.speaker.currentText()

    def refresh_people(self):
        self.target_person.blockSignals(True)
        self.target_person.clear()
        self.target_person.addItem("新贡献者", None)
        key = self.target_library.currentData()
        if key in self.host.libraries:
            for person in self.host.libraries[key][1]["contributors"]:
                self.target_person.addItem(person["alias"], person["id"])
        self.target_person.blockSignals(False)

    def load_contributor_profile(self):
        key, person_id = self.target_library.currentData(), self.target_person.currentData()
        if key in self.host.libraries and person_id:
            data = self.host.libraries[key][1]
            person = next(
                (c for c in data["contributors"] if c["id"] == person_id), None
            )
            if person:
                self.alias.setText(person["alias"])
                self.library_title.setText(data["title"])
                self.year.setValue(person.get("graduation_year") or 0)
                self.subjects.setText("，".join(person.get("subjects", [])))

    def rename_contribution(self):
        def rename():
            key = self.target_library.currentData()
            if key in self.host.libraries:
                path = self.host.libraries[key][0]
                person_id = self.target_person.currentData()
            elif self.host.contribution:
                path = self.host.contribution.library_path
                person_id = self.host.contribution.state["contributor_id"]
            else:
                self.host.statusBar().showMessage("名称将在开始整理时保存")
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
                self.host.save_revision(path, before, after, expected)
            self._sync_profile_summary()
            self.host.statusBar().showMessage("经验库与贡献者名称已保存")

        self.host.guarded(rename)

    def _sync_profile_summary(self):
        if not self.host.contribution:
            self.profile_card.set_summary("尚未开始整理 · 请填写化名后点击开始", variant="muted")
            return
        alias = self.alias.text().strip() or "当前贡献者"
        lib_title = self.library_title.text().strip() or "当前经验库"
        self.profile_card.set_summary(f"正在整理：{alias} · 《{lib_title}》", variant="gold")

    def update_interview_status(self):
        if not self.host.contribution:
            return
        control = self.host.contribution.state.get("interview_control", {})
        covered = control.get("covered", [])
        selected = [t for t, c in self.topic_checks.items() if c.isChecked()]
        pending = self.host.contribution.state.get("pending_material")
        if pending:
            self.interview_status.setText(
                f"资料尚待整理 · 下次回答将结合原来 {len(pending['images'])} 个图片片段重读"
            )
            self.interview_status.set_variant("gold")
            return
        prefix = "已收尾" if control.get("finished") else "访谈进行中"
        data = load_library(self.host.contribution.library_path)
        cov = compute_coverage(data, self.host.contribution.state["contributor_id"])
        subject_note = (f" · 学科 {len(set(cov['target_subjects']) - set(cov['missing_subjects']))}/{len(cov['target_subjects'])}"
                        if cov["target_subjects"] else "")
        self.interview_status.setText(
            f"{prefix} · 已沉淀 {cov['entry_count']} 条 · 主题 {len(set(covered) & set(selected))}/{len(selected)}{subject_note}"
        )
        self.interview_status.set_variant("default")

    def skip_interview(self):
        def skip():
            if not self.host.contribution:
                raise UserError("请先开始整理。")
            state = self.host.contribution.state
            if state.get("pending_material"):
                raise UserError(
                    "这批图片仍待确认或整理。请回答资料相关问题，或结束访谈保存进度；不会跳转到通用主题。"
                )
            state["interview_topics"] = [
                t for t, c in self.topic_checks.items() if c.isChecked()
            ]
            questions = select_questions(
                state, load_library(self.host.contribution.library_path), [], "跳过"
            )
            reply = "已跳过本轮问题。\n" + (
                "\n".join(questions) if questions else "本次访谈已收尾，可以查看草稿。"
            )
            state["history"].extend(
                [
                    {"role": "user", "text": "跳过本轮问题"},
                    {"role": "assistant", "text": reply},
                ]
            )
            state["pending_questions"] = questions
            state["input_kind"] = "interview" if questions else "text"
            state["material_mode"] = (
                "interview" if questions else self.material_mode.currentData()
            )
            self.host.workspace.save_session(state)
            append_transcript(self.contribution_log, "assistant", reply)
            self.input_kind.setCurrentIndex(1 if questions else 0)
            self.update_interview_status()

        self.host.guarded(skip)

    def finish_interview(self):
        def finish():
            if not self.host.contribution:
                raise UserError("请先开始整理。")
            self.save_contribution_progress()
            state = self.host.contribution.state
            state.setdefault("interview_control", {}).update(
                finished=True, reason="manual"
            )
            state["pending_questions"] = []
            self.host.workspace.save_session(state)
            self.host.diagnostics.event("interview_finished", code="manual")
            self.update_interview_status()
            append_transcript(
                self.contribution_log,
                "assistant",
                "访谈已结束，草稿与尚未发送的文字已保存。可到经验库检查、审核导出，或稍后补充新经历。",
            )
            self.host.nav.setCurrentRow(2)

        self.host.guarded(finish)

    def select_next_materials(self):
        if not self.host.contribution:
            return
        if self.host.contribution.state.get("pending_material"):
            QMessageBox.information(
                self, "先完成当前资料", "当前这批图片仍待整理，请先回答资料相关问题。"
            )
            return
        done = {
            p
            for source in self.host.contribution.state.get("sources", [])
            for p in source.get("images", [])
        }
        selected = 0
        first = None
        for i in range(self.materials.count()):
            item = self.materials.item(i)
            choose = item.data(Qt.ItemDataRole.UserRole) not in done and selected < 20
            item.setCheckState(
                Qt.CheckState.Checked if choose else Qt.CheckState.Unchecked
            )
            if choose:
                selected += 1
                if first is None:
                    first = item
        if first:
            self.materials.setCurrentItem(first)
            self.materials.scrollToItem(first)
        self.send_consent.setChecked(False)
        self.host.statusBar().showMessage(
            f"已选择下一批 {selected} 个未处理片段"
            if selected
            else "导入的片段均已处理"
        )

    def update_material_count(self, *_):
        self.revoke_send_consent()
        count = sum(
            self.materials.item(i).checkState() == Qt.CheckState.Checked
            for i in range(self.materials.count())
        )
        self.material_count.setText(f"已选 {count} 个片段 / 每批最多 20 个")
        self.material_count.set_variant("default" if count > 0 else "muted")

    def revoke_send_consent(self, *_):
        if hasattr(self, "send_consent"):
            self.send_consent.setChecked(False)

    def batch_images(self):
        def process():
            if not self.host.contribution:
                raise UserError("请先开始整理并导入图片。")
            paths = [
                Path(self.materials.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(self.materials.count())
                if self.materials.item(i).checkState() == Qt.CheckState.Checked
            ]
            if not paths:
                raise UserError("请先勾选需要统一处理的片段。")
            dialog = BatchImageDialog(
                paths, self.host.workspace.root / "materials", self.host
            )
            if dialog.exec():
                replacements = dict(zip(map(str, paths), map(str, dialog.result)))
                state = self.host.contribution.state
                state["materials"] = [
                    replacements.get(p, p) for p in state.get("materials", [])
                ]
                if state.get("pending_material"):
                    state["pending_material"]["images"] = [
                        replacements.get(p, p)
                        for p in state["pending_material"]["images"]
                    ]
                # 恢复逻辑也可能从历史来源找回待处理图片，必须同步路径。
                for source in state.get("sources", []):
                    if "images" in source:
                        source["images"] = [replacements.get(p, p) for p in source["images"]]
                self.host.workspace.save_session(state)
                self.refresh_materials()
                for i in range(self.materials.count()):
                    item = self.materials.item(i)
                    if item.data(Qt.ItemDataRole.UserRole) in replacements.values():
                        item.setCheckState(Qt.CheckState.Checked)
                self.send_consent.setChecked(False)
                self.host.statusBar().showMessage("批量处理完成，请预览新片段")

        self.host.guarded(process)

    def start_contribution(self):
        def start():
            # 仅将开始前已确认的痛点转入首个会话，避免复选框残留影响后续会话。
            pending_points = list(self._pending_pain_points) if not self.host.contribution else []
            unsent_text = self.material_text.toPlainText() if pending_points else ""
            if self.host.contribution:
                self.save_contribution_progress()
            key = self.target_library.currentData()
            if key in self.host.libraries:
                path = self.host.libraries[key][0]
                data, expected = load_library_snapshot(path)
            else:
                data = new_library(
                    self.library_title.text().strip()
                    or (self.alias.text().strip() or "学习") + "的经验库"
                )
                path = (
                    self.host.workspace.root
                    / "libraries"
                    / library_filename(data["title"], data["library_id"])
                )
                expected = None
            person_id = self.target_person.currentData()
            if person_id:
                person = next(
                    (c for c in data["contributors"] if c["id"] == person_id), None
                )
                if person is None:
                    raise UserError("贡献者已变化，请重新加载经验库。")
            else:
                alias = self.alias.text().strip()
                if not alias:
                    raise UserError("请先填写贡献者化名。")
                year = self.year.value() or None
                if year and year < 1900:
                    raise UserError("请填写四位高考年份，或设为未知。")
                subjects = [
                    s.strip()
                    for s in self.subjects.text().replace("，", ",").split(",")
                    if s.strip()
                ]
                person = add_contributor(data, alias, year, subjects)
                touch(data)
                save_library(path, data, expected=expected, check_conflict=True)
            state = self.host.workspace.new_session(
                "contribute",
                filename_title=data["title"],
                library_path=str(path),
                contributor_id=person["id"],
                speaker_hint=self.contribution_speaker_hint(),
                pending_questions=[],
                materials=[],
                unsent_text=unsent_text,
                sources=[],
                input_kind=self.input_kind.currentData(),
                material_mode=self.material_mode.currentData(),
                speaker_selection=self.speaker.currentText(),
                interview_topics=[
                    t for t, c in self.topic_checks.items() if c.isChecked()
                ],
                interview_control=(
                    {"expansion_enabled": True, "queued_pain_points": pending_points}
                    if pending_points else {}
                ),
            )
            self.host.contribution = ContributionSession(self.host.workspace, state)
            self._pending_pain_points.clear()
            self.revoke_send_consent()
            self.library_title.setText(data["title"])
            self.host.libraries[data["library_id"]] = (path, data)
            self.materials.clear()
            self.material_text.setPlainText(unsent_text)
            self.contribution_log.clear()
            append_transcript(
                self.contribution_log,
                "assistant",
                f"现在整理 {person['alias']} 的经验。你想先分享哪类经历？可以导入资料、讲一个具体例子，或让我逐步提问。进度会自动保存在本机。",
            )
            self.host.refresh_all()
            self.target_library.setCurrentIndex(
                self.target_library.findData(data["library_id"])
            )
            self.target_person.setCurrentIndex(
                self.target_person.findData(person["id"])
            )
            self._sync_profile_summary()
            self.profile_card.set_expanded(False)
            self.update_interview_status()
            self.host.update_sidebar_badges()

        self.host.guarded(start)

    def resume_contribution(self):
        path, _ = QFileDialog.getOpenFileName(
            self.host,
            "选择贡献者访谈进度",
            str(self.host.workspace.root / "sessions"),
            "会话 (*.json)",
        )
        if not path:
            return

        def restore():
            if (self.host.contribution and Path(path).resolve() !=
                    self.host.workspace.session_path(self.host.contribution.state["id"]).resolve()):
                self.save_contribution_progress()
            state = self.host.workspace.load_session(Path(path))
            if state["mode"] != "contribute":
                raise UserError("这不是贡献者访谈进度。")
            library_path = Path(state["library_path"])
            self.host.add_library(library_path, replace=True)
            data = load_library(library_path)
            if state["contributor_id"] not in {c["id"] for c in data["contributors"]}:
                raise UserError("该贡献者已从经验库删除，不能继续此访谈。")
            self.host.contribution = ContributionSession(self.host.workspace, state)
            self._pending_pain_points.clear()
            self.revoke_send_consent()
            self.host.contribution.recover_pending_images(data)
            self.library_title.setText(data["title"])
            person = next(
                c for c in data["contributors"] if c["id"] == state["contributor_id"]
            )
            self.alias.setText(person["alias"])
            for topic, check in self.topic_checks.items():
                check.setChecked(
                    topic in state.get("interview_topics", list(TOPICS))
                )
            self.update_interview_status()
            self.contribution_log.clear()
            for item in state["history"]:
                append_transcript(self.contribution_log, item["role"], item["text"])
            append_transcript(
                self.contribution_log,
                "assistant",
                "已恢复保存的访谈，可继续回答未完成的问题，或补充新资料。",
            )
            self.speaker.setCurrentText(
                state.get(
                    "speaker_selection",
                    state.get("speaker_hint", "让助教根据内容判断"),
                )
            )
            self.material_mode.setCurrentIndex(
                max(
                    0,
                    self.material_mode.findData(state.get("material_mode", "chat")),
                )
            )
            self.input_kind.setCurrentIndex(
                self.input_kind.findData(
                    state.get(
                        "input_kind",
                        "interview" if state.get("pending_questions") else "text",
                    )
                )
            )
            self.material_text.setPlainText(state.get("unsent_text", ""))
            self.refresh_materials()
            self.host.refresh_all()
            self.target_library.setCurrentIndex(
                self.target_library.findData(data["library_id"])
            )
            self.target_person.setCurrentIndex(
                self.target_person.findData(state["contributor_id"])
            )
            self._sync_profile_summary()
            self.profile_card.set_expanded(False)
            self.host.update_sidebar_badges()

        self.host.guarded(restore)

    def refresh_materials(self):
        self.materials.clear()
        self.update_material_count()
        if not self.host.contribution:
            return
        state = self.host.contribution.state
        done = {
            path
            for source in state.get("sources", [])
            for path in source.get("images", [])
        }
        missing = 0
        for index, name in enumerate(state.get("materials", []), 1):
            if not Path(name).is_file():
                missing += 1
                continue
            item = QListWidgetItem(
                ("✓ " if name in done else "") + f"片段 {index:03d}"
            )
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            if name in done:
                item.setToolTip("本访谈已处理；重新选择发送会产生请求")
            self.materials.addItem(item)
        if self.materials.count():
            self.materials.setCurrentRow(0)
        if missing:
            append_transcript(
                self.contribution_log,
                "assistant",
                f"有 {missing} 个私有片段已移动或删除，可重新导入需要的资料。",
            )

    def import_media(self):
        if not self.host.contribution:
            QMessageBox.information(
                self, "先建立访谈", "请先填写化名并开始整理，或恢复已有进度。"
            )
            return
        path, _ = QFileDialog.getOpenFileName(
            self.host,
            "导入长截图或截图 PDF",
            "",
            "图片或 PDF (*.png *.jpg *.jpeg *.webp *.gif *.pdf)",
        )
        if not path:
            return

        def done(paths):
            self.host.contribution.state.setdefault("materials", []).extend(
                str(p) for p in paths
            )
            self.host.workspace.save_session(self.host.contribution.state)
            self.refresh_materials()
            start = self.materials.count() - len(paths)
            self.materials.item(start).setCheckState(Qt.CheckState.Checked)
            self.materials.setCurrentRow(start)
            self.send_consent.setChecked(False)
            self.material_mode.setCurrentIndex(0)
            self.input_kind.setCurrentIndex(0)
            append_transcript(
                self.contribution_log,
                "assistant",
                f"本地生成 {len(paths)} 个片段，尚未发送。默认只勾选首段；请预览并遮挡后选择本批资料。",
            )

        self.host.run_job(
            lambda: prepare_images(Path(path), self.host.workspace.root / "materials"),
            done,
        )

    def preview_image(self, _=None):
        item = self.materials.currentItem()
        if item:
            dialog = ImageDialog(Path(item.data(Qt.ItemDataRole.UserRole)), self.host)
            dialog.exec()
            self.send_consent.setChecked(False)

    def import_text(self):
        path, _ = QFileDialog.getOpenFileName(
            self.host, "导入文字或聊天文本", "", "文字 (*.txt *.md)"
        )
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

        self.host.guarded(read)

    def save_contribution_progress(self):
        if not self.host.contribution:
            raise UserError("当前没有需要保存的访谈。")
        state = self.host.contribution.state
        state["unsent_text"] = redact(self.material_text.toPlainText())
        state["speaker_hint"] = self.contribution_speaker_hint()
        state["material_mode"] = self.material_mode.currentData()
        state["speaker_selection"] = self.speaker.currentText()
        state["input_kind"] = self.input_kind.currentData()
        state["interview_topics"] = [
            t for t, c in self.topic_checks.items() if c.isChecked()
        ]
        self.host.workspace.save_session(state)

    def pause_contribution(self):
        def save():
            self.save_contribution_progress()
            self.host.statusBar().showMessage(
                "进度已保存，可关闭程序；下次通过“恢复进度”继续"
            )
            path = self.host.workspace.session_path(
                self.host.contribution.state["id"]
            )
            QMessageBox.information(
                self.host,
                "进度已保存",
                f"进度和未发送的文字已保存。可以继续整理或关闭程序；下次点击“恢复进度”并选择此文件：\n{path}",
            )

        self.host.guarded(save)

    def process_contribution(self):
        def start():
            if not self.host.contribution:
                raise UserError("请先开始整理或恢复进度。")
            if not self.send_consent.isChecked():
                raise UserError("请先检查本批资料，并勾选允许发送到模型服务。")
            self.host.sync_client()
            text = self.material_text.toPlainText().strip()
            images = [
                Path(self.materials.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(self.materials.count())
                if self.material_mode.currentData() == "chat"
                and self.materials.item(i).checkState() == Qt.CheckState.Checked
            ]
            if len(images) > 20:
                raise UserError("每批最多选择 20 个片段，请分批处理以控制消耗。")
            state = self.host.contribution.state
            state["speaker_hint"] = self.contribution_speaker_hint()
            state["material_mode"] = self.material_mode.currentData()
            state["speaker_selection"] = self.speaker.currentText()
            state["unsent_text"] = redact(text)
            state["input_kind"] = self.input_kind.currentData()
            state["interview_topics"] = [
                t for t, c in self.topic_checks.items() if c.isChecked()
            ]
            self.host.workspace.save_session(state)
            session = self.host.contribution

            def done(result):
                reply, _ = result
                append_transcript(
                    self.contribution_log,
                    "user",
                    redact(text) if text else f"[本批 {len(images)} 个图片片段]",
                )
                append_transcript(self.contribution_log, "assistant", reply)
                self.material_text.clear()
                state["unsent_text"] = ""
                self.input_kind.setCurrentIndex(
                    1 if state.get("pending_questions") else 0
                )
                state["input_kind"] = self.input_kind.currentData()
                self.host.workspace.save_session(state)
                self.refresh_materials()
                self.update_interview_status()
                self.send_consent.setChecked(False)
                self.host.add_library(session.library_path, replace=True)
                self.host.refresh_all()

            self.host.run_job(
                lambda: session.process(self.host.client, text=text, images=images),
                done,
            )

        self.host.guarded(start)
