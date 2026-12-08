"""模块化 UI (v2) · 模型设置页面 (SettingsPage) 与关于及诊断页面 (AboutPage)。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..errors import UserError
from ..workspace import CredentialStore
from .style import (
    CardFrame,
    PageHeaderBar,
    StatusPill,
    make_button,
    make_caption,
)


class SettingsPage(QWidget):
    """三卡式模块化设置页：
    1. 模型服务连接卡（含预设快填、密钥显隐切换、连接与视觉能力自检）
    2. 推理与输出控制卡（Token 上限快捷档位 + 思考模式）
    3. 本地私有工作区与凭据存储卡
    """

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__(parent)
        self.host = host
        self._build_ui()

    def _build_ui(self):
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(24, 20, 24, 18)
        page_layout.setSpacing(10)

        header = PageHeaderBar(
            "模型与设置",
            "配置 OpenAI 兼容模型服务、推理预算与本地安全凭据。",
            help_text=(
                "1. 填写 API key、服务地址与模型名称，点击“应用设置”。\n"
                "2. 点击“检查连接与图片能力”可验证网络及所选模型是否支持视觉输入。\n"
                "3. 勾选保存到 Windows 凭据存储后，下次启动会自动读取密钥。"
            ),
        )
        page_layout.addWidget(header)

        body = QWidget()
        body.setObjectName("surface")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(14)

        # 卡片 1：模型服务连接
        conn_card = CardFrame(
            "模型连接",
            "填写服务地址、模型名称与 API key。",
        )
        self.connection_pill = StatusPill("待检查连接", variant="muted")
        conn_card.add_header_widget(self.connection_pill)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_row.addWidget(make_caption("快速预设："))
        preset_row.addWidget(
            make_button(
                "DeepSeek 默认 (deepseek-flash)",
                lambda: self._apply_preset("https://api.deepseek.com", "deepseek-flash"),
                chip=True,
            )
        )
        preset_row.addWidget(
            make_button(
                "本地离线网关 (127.0.0.1:8765)",
                lambda: self._apply_preset("http://127.0.0.1:8765/v1", "deepseek-flash"),
                chip=True,
            )
        )
        preset_row.addStretch(1)
        conn_card.main_layout.addLayout(preset_row)

        form1 = QFormLayout()
        form1.setSpacing(12)

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("输入 API key（不会写入日志或分发包）")
        keyrow = QHBoxLayout()
        keyrow.setSpacing(6)
        keyrow.addWidget(self.api_key, 1)
        self.toggle_key_btn = make_button("显示", self._toggle_key_echo)
        keyrow.addWidget(self.toggle_key_btn)
        keyrow.addWidget(make_button("从本地文件读取…", self.read_key_file))
        form1.addRow("API key", keyrow)

        self.api_address = QLineEdit("https://api.deepseek.com")
        form1.addRow("服务地址", self.api_address)

        self.api_model = QLineEdit("deepseek-flash")
        form1.addRow("模型名称", self.api_model)

        self.remember_key = QCheckBox("将密钥加密保存到本机 Windows 凭据存储")
        form1.addRow("", self.remember_key)
        conn_card.main_layout.addLayout(form1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(make_button("应用设置", self.apply_settings, primary=True))
        actions.addWidget(make_button("检查连接与图片能力", self.check_connection))
        forget = make_button(
            "移除已保存的密钥", lambda: self.host.guarded(self.forget_key), quiet=True
        )
        actions.addWidget(forget)
        actions.addStretch(1)
        conn_card.main_layout.addLayout(actions)

        self.connection_note = make_caption("检查服务连接及模型的图片支持情况。")
        conn_card.main_layout.addWidget(self.connection_note)
        layout.addWidget(conn_card)

        # 卡片 2：推理与生成参数
        gen_card = CardFrame(
            "使用与存储",
            "控制单轮输出上限与思考模式。",
        )
        form2 = QFormLayout()
        form2.setSpacing(12)

        limit_row = QHBoxLayout()
        limit_row.setSpacing(8)
        self.api_limit = QSpinBox()
        self.api_limit.setRange(256, 64000)
        self.api_limit.setSingleStep(512)
        self.api_limit.setValue(16384)
        limit_row.addWidget(self.api_limit)
        for preset_val in (8192, 16384, 32768):
            limit_row.addWidget(
                make_button(
                    f"{preset_val}",
                    lambda _=False, v=preset_val: self.api_limit.setValue(v),
                    chip=True,
                )
            )
        limit_row.addStretch(1)
        form2.addRow("单次输出上限", limit_row)

        self.api_thinking = QCheckBox("启用思考模式（DeepSeek）")
        form2.addRow("", self.api_thinking)

        self.api_effort = QComboBox()
        self.api_effort.addItems(["low", "high", "max"])
        self.api_effort.setCurrentText("high")
        self.api_thinking.toggled.connect(self.api_effort.setEnabled)
        form2.addRow("思考强度", self.api_effort)
        gen_card.main_layout.addLayout(form2)
        gen_card.main_layout.addWidget(
            make_caption("提示：思考过程也计入输出上限；复杂资料若被截断，可提高上限或减少本批片段。")
        )
        layout.addWidget(gen_card)

        # 卡片 3：本地工作目录
        ws_card = CardFrame(
            "本地工作目录",
            "会话草稿、原始资料片段与备份均保存在本机私有目录中。",
        )
        ws_row = QHBoxLayout()
        ws_row.addWidget(
            make_caption("私有工作目录：" + str(self.host.workspace.root)), 1
        )
        ws_row.addWidget(make_button("打开私有工作目录", self.host.open_workspace))
        ws_card.main_layout.addLayout(ws_row)
        layout.addWidget(ws_card)
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        page_layout.addWidget(scroll, 1)

    def _toggle_key_echo(self):
        if self.api_key.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("隐藏")
        else:
            self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("显示")

    def _apply_preset(self, url: str, model: str):
        self.api_address.setText(url)
        self.api_model.setText(model)
        self.host.statusBar().showMessage(f"已填入预设：{model} ({url})")

    def read_key_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self.host,
            "选择仅含 API key 的文本文件",
            "",
            "文本文件 (*.txt);;所有文件 (*)",
        )
        if not filename:
            return

        def read():
            if Path(filename).stat().st_size > 4096:
                raise UserError("密钥文件过大；请选择只包含密钥的短文本文件。")
            key = Path(filename).read_text(encoding="utf-8-sig").strip()
            if not key or any(c.isspace() for c in key):
                raise UserError("密钥文件应只包含一行 API key。")
            self.api_key.setText(key)
            self.host.statusBar().showMessage("已读取 API key")

        self.host.guarded(read)

    def apply_settings(self):
        def save():
            self.host.sync_client()
            if self.remember_key.isChecked():
                CredentialStore.set(self.api_key.text().strip())
            self.connection_pill.setText("设置已应用")
            self.connection_pill.set_variant("default")
            self.host.update_sidebar_badges()
            self.host.statusBar().showMessage("设置已应用")

        self.host.guarded(save)

    def forget_key(self):
        CredentialStore.delete()
        self.remember_key.setChecked(False)
        self.api_key.clear()
        self.host.client.config.api_key = ""
        self.connection_pill.setText("密钥已移除")
        self.connection_pill.set_variant("muted")
        self.host.update_sidebar_badges()
        self.host.statusBar().showMessage("已移除保存的密钥")

    def check_connection(self):
        def start():
            self.host.sync_client()

            def ready(models):
                current = next(
                    (m for m in models if m.get("id") == self.host.client.config.model),
                    None,
                )
                if not current:
                    raise UserError("连接成功，但未找到所选模型；请检查模型名称。")
                modalities = current.get("input_modalities")
                vision = (
                    "支持图片"
                    if modalities and "image" in modalities
                    else "未声明图片能力，发送图片前需自行确认"
                )
                text = "连接成功 · " + vision
                self.connection_note.setText(text)
                self.connection_pill.setText(text)
                self.connection_pill.set_variant("gold" if "支持图片" in vision else "default")
                self.host.update_sidebar_badges()

            self.host.run_job(self.host.client.list_models, ready)

        self.host.guarded(start)


class AboutPage(QWidget):
    """模块化关于与诊断日志页。"""

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__(parent)
        self.host = host
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(10)

        header = PageHeaderBar(
            "关于",
            "Gaokao-Retracer，让走过的学习经历成为后来者的参考。",
        )
        layout.addWidget(header)

        content = QTextBrowser()
        content.setObjectName("conversation")
        content.setHtml(
            f"""
            <h2 style="color:#303d72;margin-bottom:4px;">Gaokao-Retracer</h2>
            <p style="color:#656d82;margin-top:0;">高中学习经验助教 · 版本 {__version__}</p>
            <p style="line-height:1.8;">从聊天记录、文字与访谈中整理经验，
            保留贡献者化名与来源，再结合你的具体情况提供学习建议。</p>
            <h3 style="color:#303d72;">如何使用</h3>
            <p style="line-height:1.75;">
            在“模型与设置”连接模型服务；在“贡献经验”导入资料或进行访谈；
            在“经验库”审核、整理与导出；在“学习咨询”选择来源并提出问题。
            </p>
            <h3 style="color:#303d72;">经验的适用范围</h3>
            <p style="line-height:1.75;">适用于学习方法、复习规划、时间安排、学习心态、选科与志愿经验，
            不提供具体题目解答。个人经验需要结合自己的情况调整。</p>
            <p style="line-height:1.75;">志愿填报内容来自贡献者的个人经历，院校、专业及当年招生信息请自行查询比对。</p>
            <h3 style="color:#303d72;">资料与模型服务</h3>
            <p style="line-height:1.75;">经验库和进度保存在本机。处理资料时，选定的文字与图片会发送到你配置的模型服务。
            分享经验库前请核对内容、来源及个人信息；分发文件包含整理后的经验，不包含原始聊天和访谈。</p>
            """
        )
        layout.addWidget(content, 1)

        diag_card = CardFrame(
            "诊断日志",
            "记录调用用量、处理状态和校验原因，不包含聊天正文、图片或密钥。",
        )
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(140)
        self.log_view.setPlainText(self.host.diagnostics.text())
        diag_card.main_layout.addWidget(self.log_view)

        log_actions = QHBoxLayout()
        log_actions.addWidget(
            make_button(
                "刷新日志",
                lambda: self.log_view.setPlainText(self.host.diagnostics.text()),
            )
        )
        log_actions.addWidget(make_button("导出日志…", self.export_logs))
        log_actions.addStretch(1)
        diag_card.main_layout.addLayout(log_actions)
        layout.addWidget(diag_card)

    def export_logs(self):
        name, _ = QFileDialog.getSaveFileName(
            self.host,
            "导出诊断日志",
            "Gaokao-Retracer-诊断日志.jsonl",
            "日志 (*.jsonl)",
        )
        if name:
            self.host.guarded(lambda: self.host.diagnostics.export(name))
