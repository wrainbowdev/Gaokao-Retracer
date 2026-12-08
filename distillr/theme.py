"""学习手册的视觉规范；仅使用 Qt 绘制，不依赖外部字体或图标。"""

from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QPlainTextEdit


STYLE = """
QWidget {font-family:'Microsoft YaHei UI','Segoe UI';font-size:14px;color:#303650;}
QMainWindow,QWidget#surface,QDialog {background:#f4f5f9;}
QFrame#sidebar {background:#ffffff;border:0;border-right:1px solid #e2e5ef;}
QLabel#brand {font-family:'Segoe UI';color:#303d72;font-size:19px;font-weight:700;}
QLabel#brandMark {background:#f3d877;color:#303d72;border-radius:10px;font-size:28px;font-weight:700;}
QLabel#tagline {color:#73798d;font-size:12px;line-height:1.6;}
QLabel#heading {font-size:27px;font-weight:700;color:#303d72;}
QLabel#subtitle {color:#656d82;font-size:12px;}
QLabel#sectionTitle {color:#303d72;font-size:14px;font-weight:600;}
QLabel#badge {background:#e9edf8;color:#46588d;border-radius:5px;padding:5px 9px;font-size:12px;}
QLabel#emptyHint {color:#70788b;font-size:13px;background:transparent;padding:8px;}
QListWidget#nav {background:transparent;border:0;padding:0;outline:0;color:#697188;}
QListWidget#nav::item {padding:14px 12px;margin:3px 0;border-radius:8px;}
QListWidget#nav::item:hover {background:#f4f5fa;}
QListWidget#nav::item:selected {background:#e9edf8;color:#303d72;font-weight:600;}
QFrame#card {background:#ffffff;border:1px solid #e0e4ef;border-radius:12px;}
QFrame#sourcePanel {background:#eef0f7;border:0;border-radius:10px;}
QFrame#composer {background:#ffffff;border:1px solid #d5dbeb;border-radius:12px;}
QFrame#composer[active="true"] {border:1px solid #6578b6;}
QPushButton {background:#ffffff;border:1px solid #d9deec;border-radius:7px;padding:8px 13px;color:#434d70;}
QPushButton:hover {background:#edf0fa;border-color:#b7c2df;}
QPushButton:pressed {background:#e1e6f6;}
QPushButton:focus {border:2px solid #6578b6;padding:7px 12px;}
QPushButton:disabled {background:#eff1f6;color:#9a9fb0;border-color:#e2e5ee;}
QPushButton#primary {background:#3b4d89;border:1px solid #3b4d89;color:#ffffff;font-weight:600;}
QPushButton#primary:hover {background:#2e3e76;border-color:#2e3e76;}
QPushButton#primary:focus {border:2px solid #8796c9;}
QPushButton#primary:disabled {background:#a2accb;border-color:#a2accb;color:#ffffff;}
QPushButton#quiet {background:transparent;border:1px solid transparent;color:#5c6786;}
QPushButton#quiet:hover {background:#e9edf8;border-color:#dce2f1;}
QPushButton#suggestion {background:#f2f4fa;border:1px solid #e1e5f0;color:#59678d;padding:6px 11px;border-radius:6px;font-size:12px;}
QPushButton#suggestion:hover {background:#e5eaf8;border-color:#bec9e5;}
QPushButton#danger {color:#98505b;}
QLineEdit,QPlainTextEdit,QTextBrowser,QListWidget,QTableWidget,QComboBox,QSpinBox {
background:#ffffff;border:1px solid #dce1ed;border-radius:7px;padding:8px;selection-background-color:#dce3f6;selection-color:#303d72;}
QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus,QListWidget:focus,QTableWidget:focus {border-color:#7183ba;}
QPlainTextEdit#messageInput {border:0;background:transparent;padding:3px;font-size:14px;}
QTextBrowser#conversation {background:#ffffff;border:1px solid #e0e4ef;border-radius:12px;padding:22px;}
QListWidget#sourceList {background:transparent;border:0;padding:0;}
QListWidget::item {padding:12px 8px;border-radius:5px;}
QListWidget::item:selected {background:#e9edf8;color:#303d72;}
QListWidget::item:hover {background:#f0f3fa;}
QComboBox {padding-right:24px;min-height:18px;}
QComboBox::drop-down {border:0;width:24px;}
QComboBox::down-arrow {image:url(@ASSETS@/chevron-down.svg);width:14px;height:14px;}
QSpinBox {padding-right:26px;}
QSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:24px;border:0;}
QSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:24px;border:0;}
QSpinBox::up-arrow {image:url(@ASSETS@/chevron-up.svg);width:14px;height:14px;}
QSpinBox::down-arrow {image:url(@ASSETS@/chevron-down.svg);width:14px;height:14px;}
QComboBox QAbstractItemView {background:#ffffff;selection-background-color:#e9edf8;selection-color:#303d72;padding:4px;}
QCheckBox {spacing:7px;}
QCheckBox::indicator {width:15px;height:15px;border:1px solid #afb9d1;border-radius:4px;background:white;}
QCheckBox::indicator:checked {background:#3b4d89;border:1px solid #3b4d89;image:url(@ASSETS@/check.svg);}
QCheckBox::indicator:focus {border:2px solid #6578b6;}
QAbstractItemView::indicator {width:15px;height:15px;border:1px solid #afb9d1;border-radius:4px;background:white;}
QAbstractItemView::indicator:checked {background:#3b4d89;border:1px solid #3b4d89;image:url(@ASSETS@/check.svg);}
QCheckBox:focus {color:#303d72;}
QTableWidget {gridline-color:#eff1f6;alternate-background-color:#f8f9fc;padding:0;}
QTableWidget::item {padding:10px 8px;border-bottom:1px solid #eff1f6;}
QTableWidget::item:selected {background:#e9edf8;color:#303d72;}
QHeaderView::section {background:#eef1f8;color:#5c6786;border:0;border-bottom:1px solid #dfe4f0;padding:12px 8px;font-size:12px;}
QStatusBar {background:#ffffff;color:#747c91;border-top:1px solid #e2e5ef;font-size:11px;}
QStatusBar::item {border:0;}
QSplitter::handle {background:transparent;width:16px;}
QScrollArea {background:transparent;border:0;}
QScrollBar:vertical {width:9px;background:transparent;margin:3px;}
QScrollBar::handle:vertical {background:#c7cedf;min-height:35px;border-radius:2px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QToolTip {background:#303d72;color:#ffffff;border:0;padding:7px;}
QTabWidget::pane {border:1px solid #dce1ed;border-radius:8px;background:#ffffff;padding:6px;}
QTabBar::tab {background:#edf0f8;color:#5c6786;padding:7px 14px;border-top-left-radius:6px;border-top-right-radius:6px;margin-right:3px;font-size:13px;font-weight:500;}
QTabBar::tab:selected {background:#ffffff;color:#303d72;font-weight:600;border-bottom:2px solid #3b4d89;}
QTabBar::tab:hover {background:#e4e9f5;}
QGroupBox {font-weight:600;color:#303d72;border:1px solid #dce1ed;border-radius:8px;margin-top:12px;padding-top:14px;background:#ffffff;}
QGroupBox::title {subcontrol-origin:margin;left:10px;padding:0 5px;}
""".replace("@ASSETS@", Path(__file__).with_name("assets").as_posix())


class MessageInput(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setObjectName("messageInput")
        self.setTabChangesFocus(True)

    def _focus_frame(self, active):
        frame = self.parentWidget()
        if frame:
            frame.setProperty("active", active)
            frame.style().unpolish(frame)
            frame.style().polish(frame)
            frame.update()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._focus_frame(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._focus_frame(False)


def nav_icon(kind):
    """为导航生成适配高 DPI 的线性图标。"""
    icon = QIcon()
    for selected, color in ((False, "#78819c"), (True, "#3b4d89")):
        pixmap = QPixmap(44, 44)
        pixmap.fill(Qt.GlobalColor.transparent)
        pixmap.setDevicePixelRatio(2)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if kind == 0:
            path = QPainterPath()
            path.moveTo(5, 3)
            path.lineTo(17, 3)
            path.quadTo(20, 3, 20, 6)
            path.lineTo(20, 13)
            path.quadTo(20, 16, 17, 16)
            path.lineTo(9, 16)
            path.lineTo(4, 20)
            path.lineTo(4, 16)
            path.quadTo(2, 16, 2, 13)
            path.lineTo(2, 6)
            path.quadTo(2, 3, 5, 3)
            painter.drawPath(path)
            painter.drawLine(6, 8, 16, 8)
            painter.drawLine(6, 12, 12, 12)
        elif kind == 1:
            painter.drawLine(3, 19, 19, 19)
            painter.drawPolygon([QPointF(5, 15), QPointF(6, 10), QPointF(15, 1),
                                 QPointF(19, 5), QPointF(10, 14)])
            painter.drawLine(12, 4, 16, 8)
        elif kind == 2:
            painter.drawRoundedRect(2, 3, 5, 16, 1, 1)
            painter.drawRoundedRect(9, 3, 5, 16, 1, 1)
            painter.drawLine(17, 4, 21, 18)
            painter.drawLine(3, 7, 6, 7)
            painter.drawLine(10, 7, 13, 7)
        elif kind == 4:
            painter.drawEllipse(QPointF(11, 11), 9, 9)
            painter.drawLine(11, 10, 11, 16)
            painter.drawPoint(QPointF(11, 6))
        elif kind == 5:
            painter.drawEllipse(QPointF(9, 9), 6, 6)
            painter.drawLine(14, 14, 20, 20)
        else:
            for y, x in ((5, 8), (11, 15), (17, 6)):
                painter.drawLine(2, y, x - 3, y)
                painter.drawLine(x + 3, y, 20, y)
                painter.drawEllipse(QPointF(x, y), 2.5, 2.5)
        painter.end()
        icon.addPixmap(pixmap, QIcon.Mode.Normal,
                       QIcon.State.On if selected else QIcon.State.Off)
        if selected:
            icon.addPixmap(pixmap, QIcon.Mode.Selected)
    return icon


class EmptyHint(QLabel):
    """空列表提示不占用数据行，也不会阻挡列表交互。"""
    def __init__(self, view, text):
        super().__init__(text, view.viewport())
        self.setObjectName("emptyHint")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.view = view
        view.viewport().installEventFilter(self)
        model = view.model()
        model.rowsInserted.connect(self.refresh)
        model.rowsRemoved.connect(self.refresh)
        model.modelReset.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        self.setGeometry(self.view.viewport().rect().adjusted(8, 0, -8, 0))
        self.setVisible(self.view.model().rowCount() == 0)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.refresh()
        return super().eventFilter(watched, event)
