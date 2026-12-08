"""Distillr / Gaokao-Retracer 模块化 UI (v2) 包入口。"""

from .consult_page import ConsultPage
from .contribute_page import ContributePage
from .library_page import LibraryPage
from .main_window import MainWindowV2, main
from .settings_about_page import AboutPage, SettingsPage
from .style import (
    PALETTE,
    STYLE_V2,
    CardFrame,
    CollapsibleSectionCard,
    PageHeaderBar,
    SegmentedBar,
    ShortcutMessageInput,
    StatCard,
    StatusPill,
)

__all__ = [
    "MainWindowV2",
    "main",
    "ConsultPage",
    "ContributePage",
    "LibraryPage",
    "SettingsPage",
    "AboutPage",
    "STYLE_V2",
    "PALETTE",
    "CardFrame",
    "CollapsibleSectionCard",
    "SegmentedBar",
    "ShortcutMessageInput",
    "StatusPill",
    "StatCard",
    "PageHeaderBar",
]
