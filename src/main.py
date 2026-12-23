from __future__ import annotations

import os
import sys
from pathlib import Path


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
    IS_PORTABLE = (ROOT / "portable.flag").is_file() or _is_writable_dir(ROOT / "data")
    if IS_PORTABLE:
        DATA_DIR = ROOT / "data"
    else:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home())
        DATA_DIR = Path(local_app) / "LKCueDeck"
else:
    ROOT = Path(__file__).resolve().parent.parent
    DATA_DIR = ROOT / "data"

BIN_DIR = ROOT / "bin"
ASSETS_DIR = ROOT / "assets"
PLAYLISTS_DIR = DATA_DIR / "playlists"
WORKSPACES_DIR = DATA_DIR / "workspaces"
CACHE_DIR = DATA_DIR / "cache"
CONFIG_PATH = DATA_DIR / "config.json"

SRC_DIR = str(ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

if sys.platform == "win32":
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LK.CueDeck.App")
    except Exception:  # noqa: BLE001
        pass

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.config import load_app_info
from ui.icons import app_icon
from ui.main_window import MainWindow

DARK_QSS = """
QWidget {
    background-color: #181a1f;
    color: #e6e8ee;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

QLabel, QSlider {
    background-color: transparent;
}

QMenuBar {
    background-color: #20232a;
    border-bottom: 1px solid #323744;
    padding: 2px;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: #2c313d;
}

QMenu {
    background-color: #20232a;
    border: 1px solid #323744;
    padding: 4px;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2f6feb;
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background-color: #323744;
    margin: 4px 6px;
}

QLabel#PanelTitle {
    font-weight: 600;
    font-size: 13px;
    color: #e6e8ee;
}
QLabel#MutedLabel {
    color: #9aa0ad;
    font-size: 12px;
}

QFrame#DeckPanel {
    background-color: #1f2229;
    border-bottom: 1px solid #323744;
}
QFrame#DeckDivider {
    background-color: #3f4759;
    margin: 0px 2px;
}
QToolTip {
    background-color: #262a33;
    color: #e6e8ee;
    border: 1px solid #464e62;
    padding: 5px 8px;
    border-radius: 4px;
    font-size: 12px;
}
QLabel#NowPlayingLabel {
    font-weight: 600;
    font-size: 13px;
    color: #e6e8ee;
}
QLabel#NowPlayingLabel[state="stopped"] {
    font-weight: 500;
    color: #a9b1c2;
}
QLabel#NowPlayingLabel[state="playing"] {
    font-weight: 600;
    color: #ffffff;
}
QLabel#NowPlayingLabel[state="paused"] {
    font-weight: 600;
    color: #e3b341;
}
QLabel#NowPlayingLabel[clickable="true"]:hover {
    text-decoration: underline;
}
QLabel#TimeLabel {
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
    color: #9aa4b5;
}
QLabel#RemainLabel {
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
    font-weight: 600;
    color: #58a6ff;
    padding-left: 2px;
}
QLabel#RemainLabel[alert="warn"] {
    color: #e3b341;
    font-weight: 700;
}
QLabel#RemainLabel[alert="crit"] {
    color: #ff5c5c;
    font-weight: 700;
}
QPushButton#MiniButton {
    padding: 0px;
    font-size: 13px;
}
QPushButton#KeyCaptureButton[capturing="true"] {
    background-color: #2f6feb;
    border-color: #58a6ff;
    color: #ffffff;
}
QPushButton#KeyCaptureButton[conflict="true"] {
    background-color: #5a1d1d;
    border-color: #da3633;
    color: #ff9492;
}
QLabel#ConflictLabel {
    color: #ff5c5c;
    font-weight: 600;
}
QFrame#SfxPanel {
    background-color: #1c1f26;
    border-bottom: 1px solid #2e3340;
}
QPushButton#SfxPad {
    background-color: #20232a;
    border: 1px solid #323744;
    border-radius: 4px;
    color: #7f8798;
    padding: 2px 6px;
    font-size: 11px;
}
QPushButton#SfxPad[assigned="true"] {
    background-color: #262c38;
    border-color: #464e62;
    color: #e6e8ee;
    font-weight: 600;
}
QPushButton#SfxPad[assigned="true"]:hover {
    background-color: #2f3848;
    border-color: #58a6ff;
}
QPushButton#SfxPad[flash="true"] {
    background-color: #238636;
    border-color: #3fb950;
    color: #ffffff;
}
QLabel#AboutTitle {
    font-size: 18px;
    font-weight: 700;
    color: #ffffff;
}

QPushButton {
    background-color: #262a33;
    border: 1px solid #323744;
    border-radius: 4px;
    padding: 5px 10px;
    color: #e6e8ee;
}
QPushButton:hover {
    background-color: #2f3542;
    border-color: #464e62;
}
QPushButton:pressed {
    background-color: #2f6feb;
    border-color: #2f6feb;
}
QPushButton:checked {
    background-color: #2f6feb;
    border-color: #2f6feb;
    color: #ffffff;
}
QPushButton#DuckButton:checked {
    background-color: #d29922;
    border-color: #d29922;
    color: #181a1f;
    font-weight: 700;
}
QPushButton#IconButton,
QPushButton#PlayButton,
QPushButton#DuckButton,
QPushButton#OnTopButton {
    padding: 0px;
}
QPushButton#PlayButton {
    background-color: #2c3342;
    border-color: #414b63;
}
QPushButton#PlayButton:hover {
    background-color: #353e52;
    border-color: #556280;
}
QPushButton#PlayButton[active="true"] {
    background-color: #2f6feb;
    border-color: #3b7bf5;
}
QPushButton#ModeButton {
    padding: 0px 3px;
    font-size: 10px;
    color: #b4bccb;
}
QPushButton#ModeButton::menu-indicator {
    image: none;
    width: 0px;
}
QPushButton#ModeButton[active="true"] {
    background-color: #238636;
    border-color: #2ea043;
    color: #ffffff;
}
QSpinBox {
    background-color: #20232a;
    border: 1px solid #323744;
    border-radius: 4px;
    padding: 4px 6px;
    color: #e6e8ee;
}
QSpinBox:focus {
    border-color: #2f6feb;
}
QPushButton:disabled {
    color: #5c6370;
    background-color: #1e2128;
    border-color: #282c36;
}

QLineEdit {
    background-color: #20232a;
    border: 1px solid #323744;
    border-radius: 4px;
    padding: 4px 8px;
    selection-background-color: #2f6feb;
}
QLineEdit:focus {
    border-color: #2f6feb;
}

QTreeView, QTableView {
    background-color: #20232a;
    alternate-background-color: #232730;
    border: 1px solid #2e3340;
    border-radius: 4px;
    outline: 0;
    selection-background-color: #2f6feb;
    selection-color: #ffffff;
}
QTreeView::item {
    padding: 3px 6px;
    border: none;
}
QTableView::item {
    padding: 3px 6px;
    border: none;
}
QTreeView::branch {
    background: transparent;
}
QTreeView::branch:selected {
    background-color: #2f6feb;
}
QTreeView::item:hover, QTableView::item:hover {
    background-color: #2a2f3a;
}
QTreeView::item:selected, QTableView::item:selected {
    background-color: #2f6feb;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #262a33;
    color: #9aa0ad;
    border: none;
    border-bottom: 1px solid #323744;
    border-right: 1px solid #2c313d;
    padding: 5px 6px;
    font-weight: 600;
    font-size: 12px;
}
QHeaderView::section:last {
    border-right: none;
}

QSplitter::handle {
    background-color: #323744;
}
QSplitter::handle:horizontal {
    width: 2px;
}

QScrollBar:vertical {
    background: #181a1f;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #3a404f;
    min-height: 24px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background: #4e566a;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

QScrollBar:horizontal {
    background: #181a1f;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #3a404f;
    min-width: 24px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:horizontal:hover {
    background: #4e566a;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}

QStatusBar {
    background-color: #1c1f26;
    border-top: 1px solid #323744;
    color: #d8dee9;
    font-size: 12px;
    min-height: 24px;
    padding: 0px 4px;
}
QStatusBar::item {
    border: none;
}
QLabel#FooterFileLabel {
    color: #9aa0ad;
    font-size: 12px;
    padding-left: 2px;
}
QLabel#FooterCountLabel,
QLabel#FooterModeLabel {
    color: #9aa0ad;
    font-size: 12px;
    padding: 0px 4px;
}
QLabel#FooterModeLabel[active="true"] {
    color: #3fb950;
    font-weight: 600;
}
QLabel#FooterDuckLabel {
    color: #e3b341;
    font-size: 12px;
    font-weight: 700;
    padding: 0px 4px;
}
QLabel#FooterSep {
    color: #3f4759;
    font-size: 12px;
    padding: 0px 1px;
}

QTabWidget::pane {
    border-top: 1px solid #2e3340;
    background-color: #181a1f;
    top: -1px;
}
QTabWidget::tab-bar {
    left: 6px;
}
QTabBar {
    background-color: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background-color: #1e2128;
    color: #9aa0ad;
    border: 1px solid transparent;
    border-bottom: 1px solid #2e3340;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 5px 10px;
    margin-right: 2px;
    margin-top: 6px;
    min-height: 16px;
}
QTabBar::tab:hover {
    background-color: #252933;
    color: #e6e8ee;
}
QTabBar::tab:selected {
    background-color: #181a1f;
    color: #ffffff;
    border: 1px solid #2e3340;
    border-top: 2px solid #2f6feb;
    border-bottom: 1px solid #181a1f;
}
QToolButton#AddTabButton {
    background-color: #20232a;
    color: #c8cdd8;
    border: 1px solid #2e3340;
    border-radius: 4px;
    padding: 0px;
    margin: 6px 6px 2px 4px;
    font-weight: 700;
    font-size: 14px;
}
QToolButton#AddTabButton:hover {
    background-color: #2f6feb;
    border-color: #2f6feb;
    color: #ffffff;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #323744;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #2f6feb;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #e6e8ee;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}
QSlider::handle:horizontal:hover {
    background: #ffffff;
}
"""


def main() -> int:
    for directory in (DATA_DIR, PLAYLISTS_DIR, WORKSPACES_DIR, CACHE_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    info = load_app_info(ASSETS_DIR)

    app = QApplication(sys.argv)
    icon = app_icon(ASSETS_DIR / "lk_cuedeck.ico")
    app.setApplicationName(info.app_name)
    app.setApplicationVersion(info.version)
    app.setOrganizationName(info.author)
    app.setWindowIcon(icon)
    app.setStyleSheet(DARK_QSS)

    smoke_mode = "--smoke-exit" in sys.argv
    window = MainWindow(
        playlists_dir=PLAYLISTS_DIR,
        workspaces_dir=WORKSPACES_DIR,
        bin_dir=BIN_DIR,
        cache_dir=CACHE_DIR,
        config_path=CONFIG_PATH,
        smoke_mode=smoke_mode,
        app_info=info,
        data_dir=DATA_DIR,
        app_icon_obj=icon,
    )
    window.show()

    if smoke_mode:
        QTimer.singleShot(1500, app.quit)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
