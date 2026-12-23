from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QMimeData, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.audio_engine import AUTO_ADVANCE_MODES, PLAY_MODES, AudioEngine
from core.config import (
    DEFAULT_SFX_COUNT,
    AppConfig,
    AppInfo,
    hotkey_to_qt_sequences,
    normalize_sfx_pads,
    resolve_hotkeys,
)
from core.models import (
    CueTrack,
    Playlist,
    Workspace,
    WorkspaceTab,
    fmt_time,
    normalize_path,
    sanitize_filename,
)
from core.waveform import WaveformService
from ui.explorer import ExplorerPanel
from ui.hotkeys_dialog import HotkeySettingsDialog
from ui.icons import app_icon, app_logo_pixmap, svg_icon, svg_pixmap
from ui.playlist import PlaylistPanel, PlaylistTabBar, TrackSettingsDialog
from ui.waveform_bar import WaveformBar

MODE_LABELS = {
    "stop": "Stop after track",
    "default": "Default",
    "repeat_playlist": "Repeat (playlist)",
    "repeat_track": "Repeat (track)",
    "random": "Random",
}
MODE_SHORT_LABELS = {
    "stop": "Stop",
    "default": "Default",
    "repeat_playlist": "Repeat",
    "repeat_track": "Loop 1",
    "random": "Random",
}
MODE_ICONS = {
    "stop": "mode_stop",
    "default": "mode_default",
    "repeat_playlist": "mode_repeat_all",
    "repeat_track": "mode_repeat_one",
    "random": "mode_random",
}
MODE_MENU_LABELS = MODE_LABELS
DUCK_LEVEL_PRESETS = (15, 25, 35, 50)


class _ElidedLabel(QLabel):
    clicked = Signal()

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self._base_tooltip = ""
        self._clickable = False
        self.setProperty("clickable", "false")
        self.refresh_elide()

    def setText(self, text: str) -> None:  # noqa: N802
        self._full_text = text
        self.refresh_elide()

    def set_base_tooltip(self, tip: str) -> None:
        self._base_tooltip = tip
        self.refresh_elide()

    def set_clickable(self, clickable: bool) -> None:
        self._clickable = clickable
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if clickable
            else Qt.CursorShape.ArrowCursor
        )
        prop_val = "true" if clickable else "false"
        if self.property("clickable") != prop_val:
            self.setProperty("clickable", prop_val)
            self.style().unpolish(self)
            self.style().polish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refresh_elide()

    def refresh_elide(self) -> None:
        avail = self.contentsRect().width()
        if avail <= 0:
            if super().text() != self._full_text:
                super().setText(self._full_text)
            self.setToolTip(self._base_tooltip)
            return
        elided = self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, avail
        )
        if super().text() != elided:
            super().setText(elided)
        if elided != self._full_text:
            self.setToolTip(self._base_tooltip or self._full_text)
        else:
            self.setToolTip(self._base_tooltip)


class AboutDialog(QDialog):
    def __init__(
        self,
        info: AppInfo,
        data_dir: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Giới thiệu — {info.app_name}")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(app_logo_pixmap(64))
        logo.setFixedSize(64, 64)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)

        head = QVBoxLayout()
        head.setSpacing(3)
        title = QLabel(info.app_name)
        title.setObjectName("AboutTitle")
        ver = QLabel(f"Phiên bản {info.version}")
        ver.setObjectName("MutedLabel")
        desc = QLabel(info.description)
        desc.setWordWrap(True)
        head.addWidget(title)
        head.addWidget(ver)
        head.addWidget(desc)
        top.addLayout(head, 1)
        layout.addLayout(top)

        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        div.setStyleSheet("color: #323744;")
        layout.addWidget(div)

        form = QFormLayout()
        form.setSpacing(6)
        form.addRow("Tác giả:", QLabel(info.author))
        form.addRow("Bản quyền:", QLabel(info.copyright))
        form.addRow("Giấy phép:", QLabel(info.license))
        if info.website:
            href = info.website
            if not href.lower().startswith(("http://", "https://")):
                href = "https://" + href
            web_lbl = QLabel(f'<a href="{href}" style="color:#58a6ff;">{info.website}</a>')
            web_lbl.setOpenExternalLinks(True)
            form.addRow("Website:", web_lbl)

        def _sel(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            return lbl

        if info.phone:
            form.addRow("Điện thoại:", _sel(info.phone))
        if info.contact:
            form.addRow("Liên hệ:", _sel(info.contact))
        for key, val in info.extra_fields:
            label = key[:1].upper() + key[1:]
            form.addRow(f"{label}:", _sel(val))
        if data_dir is not None:
            data_lbl = QLabel(normalize_path(data_dir))
            data_lbl.setObjectName("MutedLabel")
            data_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow("Thư mục dữ liệu:", data_lbl)
        layout.addLayout(form)

        credits = QLabel("Xây dựng trên: Python · PySide6 (Qt 6) · libmpv · FFmpeg")
        credits.setObjectName("MutedLabel")
        credits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(credits)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class SfxPadDialog(QDialog):
    def __init__(self, index: int, pad: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"SFX Pad {index + 1}")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self._label_edit = QLineEdit(str(pad.get("label") or ""))
        self._label_edit.setPlaceholderText(f"Tên hiển thị (VD: Vỗ tay, Trống khai mạc)")
        form.addRow("Tên nút:", self._label_edit)

        file_row = QHBoxLayout()
        file_row.setSpacing(6)
        self._file_edit = QLineEdit(str(pad.get("file_path") or ""))
        self._file_edit.setPlaceholderText("Chọn file âm thanh SFX...")
        btn_browse = QPushButton("...")
        btn_browse.setFixedWidth(32)
        btn_browse.clicked.connect(self._browse_file)
        file_row.addWidget(self._file_edit, 1)
        file_row.addWidget(btn_browse)
        form.addRow("File SFX:", file_row)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(8)
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(int(pad.get("volume", 100)))
        self._vol_spin = QSpinBox()
        self._vol_spin.setRange(0, 100)
        self._vol_spin.setSuffix("%")
        self._vol_spin.setValue(int(pad.get("volume", 100)))
        self._vol_slider.valueChanged.connect(self._vol_spin.setValue)
        self._vol_spin.valueChanged.connect(self._vol_slider.setValue)
        vol_row.addWidget(self._vol_slider, 1)
        vol_row.addWidget(self._vol_spin)
        form.addRow("Âm lượng:", vol_row)

        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_file(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn file SFX",
            "",
            "Audio/Video Files (*.mp3 *.wav *.flac *.m4a *.ogg *.aac *.mp4 *.mkv *.mov *.webm);;All Files (*)",
        )
        if selected:
            norm = normalize_path(selected)
            self._file_edit.setText(norm)
            if not self._label_edit.text().strip():
                self._label_edit.setText(Path(norm).stem[:14])

    def values(self) -> dict:
        fp = self._file_edit.text().strip()
        norm_fp = normalize_path(fp) if fp else ""
        label = self._label_edit.text().strip()
        if not label and norm_fp:
            label = Path(norm_fp).stem[:14]
        return {
            "label": label,
            "file_path": norm_fp,
            "volume": self._vol_spin.value(),
        }


class MainWindow(QMainWindow):
    COMPACT_WIDTH_THRESHOLD = 520
    NO_REPEAT_ACTIONS = frozenset({
        "play_pause", "play_selected", "fade_stop", "hard_stop",
        "toggle_duck", "cycle_mode", "set_cue_in", "set_cue_out",
        "clear_cue", "toggle_sfx_bar", "toggle_explorer",
    })

    def __init__(
        self,
        playlists_dir: Path,
        workspaces_dir: Path,
        bin_dir: Path,
        cache_dir: Path,
        config_path: Path,
        smoke_mode: bool = False,
        app_info: AppInfo | None = None,
        data_dir: Path | None = None,
        app_icon_obj: QIcon | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._app_info = app_info if app_info is not None else AppInfo()
        self._data_dir = data_dir
        self.setWindowIcon(app_icon_obj if app_icon_obj is not None else app_icon())
        self._playlists_dir = playlists_dir
        self._workspaces_dir = workspaces_dir
        self._session_path: Path = workspaces_dir / "_session.json"
        self._config_path = config_path
        self._smoke_mode = smoke_mode
        self._config_load_error: str | None = None
        self._ffmpeg_dialog_shown = False

        self._cfg_last_playlist: str = ""
        self._cfg_last_workspace: str = ""
        self._cfg_active_tab: int = 0

        self._current_workspace_path: Path | None = None
        self._current_workspace_name: str = ""
        self._saved_explorer_width: int = 280
        self._is_compact: bool = False
        self._shortcuts: list[QShortcut] = []
        self._shortcut_map: dict[str, list[QShortcut]] = {}
        self._menu_actions: dict[str, tuple[QAction, str]] = {}
        self._hotkey_overrides: dict[str, str] = {}
        self._active_hotkeys: dict[str, str] = resolve_hotkeys({})
        self._dialog_open: bool = False
        self._displayed_track: CueTrack | None = None
        self._playing_panel: PlaylistPanel | None = None
        self._last_playing_panel: PlaylistPanel | None = None
        self._remain_alert: str = "none"
        self._sfx_pads: list[dict] = normalize_sfx_pads(None)
        self._sfx_buttons: list[QPushButton] = []

        self._engine = AudioEngine(bin_dir=bin_dir, parent=self)
        self._waveform = WaveformService(bin_dir=bin_dir, cache_dir=cache_dir, parent=self)

        self.setMinimumSize(420, 500)
        self.resize(1020, 660)

        self._build_ui()
        self._build_menus()
        self._build_shortcuts()
        self._connect_focus_suspension()
        self._connect_engine()
        self._connect_waveform()
        self._load_config()
        self._load_initial_session()
        self._update_compact_mode()
        self._apply_engine_availability()

        if not self._smoke_mode:
            QTimer.singleShot(0, self._show_startup_warnings)

    @property
    def playlist(self) -> PlaylistPanel:
        return self._current_playlist()

    def _build_ui(self) -> None:
        central = QWidget()
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self.explorer = ExplorerPanel()
        self.explorer.file_activated.connect(self._on_explorer_file_activated)

        self._tabs = QTabWidget()
        self._tab_bar = PlaylistTabBar(self._tabs)
        self._tabs.setTabBar(self._tab_bar)
        self._tabs.setTabsClosable(True)
        self._tabs.setMovable(True)
        self._tabs.setDocumentMode(True)

        self._add_tab_btn = QToolButton(self._tabs)
        self._add_tab_btn.setObjectName("AddTabButton")
        self._add_tab_btn.setText("+")
        self._add_tab_btn.setFixedSize(28, 26)
        self._add_tab_btn.setToolTip("Thêm tab playlist mới (Ctrl+T)")
        self._add_tab_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._add_tab_btn.clicked.connect(self._new_playlist_tab)
        self._tabs.setCornerWidget(self._add_tab_btn, Qt.Corner.TopRightCorner)

        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._tabs.tabCloseRequested.connect(self._close_tab)
        self._tabs.tabBarDoubleClicked.connect(self._rename_tab)

        self._tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tab_bar.customContextMenuRequested.connect(self._show_tab_context_menu)
        self._tab_bar.hover_switch_requested.connect(self._tabs.setCurrentIndex)
        self._tab_bar.dropped_on_tab.connect(self._on_dropped_on_tab)

        self._splitter.addWidget(self.explorer)
        self._splitter.addWidget(self._tabs)
        self._splitter.setCollapsible(0, True)
        self._splitter.setCollapsible(1, False)
        self._splitter.setSizes([280, 740])
        self._splitter.splitterMoved.connect(lambda _pos, _idx: self._update_compact_mode())

        deck = self._build_deck()
        self._sfx_panel = self._build_sfx_bar()
        self._sfx_panel.setVisible(False)
        root_layout.addWidget(deck)
        root_layout.addWidget(self._sfx_panel)
        root_layout.addWidget(self._splitter, 1)

        self.setCentralWidget(central)
        self._build_footer()

    def _build_sfx_bar(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("SfxPanel")
        row = QHBoxLayout(panel)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(4)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(svg_pixmap("sfx", color="#9aa0ad", size=14))
        icon_lbl.setFixedWidth(18)
        icon_lbl.setToolTip("SFX / Hot Pads — phát đè hiệu ứng mà không ngắt nhạc chính")
        row.addWidget(icon_lbl)

        self._sfx_buttons = []
        for idx in range(DEFAULT_SFX_COUNT):
            btn = QPushButton(f"{idx + 1}")
            btn.setObjectName("SfxPad")
            btn.setFixedHeight(26)
            btn.setMinimumWidth(36)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setProperty("assigned", "false")
            btn.setProperty("flash", "false")
            btn.clicked.connect(lambda _c=False, i=idx: self._trigger_sfx_pad(i, allow_configure=True))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, i=idx: self._show_sfx_pad_menu(i, pos)
            )
            self._sfx_buttons.append(btn)
            row.addWidget(btn, 1)

        stop_btn = self._make_icon_button(
            "stop",
            "Dừng hiệu ứng SFX đang phát",
            width=26,
            height=26,
        )
        stop_btn.clicked.connect(self._engine.stop_sfx)
        row.addWidget(stop_btn)
        self._refresh_sfx_buttons()
        return panel

    def _refresh_sfx_buttons(self) -> None:
        for i, btn in enumerate(self._sfx_buttons):
            pad = self._sfx_pads[i]
            fp = str(pad.get("file_path") or "")
            label = str(pad.get("label") or "")
            hk = self._active_hotkeys.get(f"sfx_{i + 1}", "")
            hk_txt = f" ({hk})" if hk else ""
            if fp:
                short_name = label or Path(fp).stem
                if len(short_name) > 12:
                    short_name = short_name[:11] + "…"
                btn.setText(short_name)
                btn.setProperty("assigned", "true")
                exists_note = "" if Path(fp).is_file() else "\n(Không tìm thấy file)"
                btn.setToolTip(
                    f"SFX {i + 1}: {label or Path(fp).stem}{hk_txt}\n"
                    f"Vol: {pad.get('volume', 100)}% | {fp}{exists_note}\n"
                    "Chuột phải để cài đặt / xóa"
                )
            else:
                btn.setText(f"Pad {i + 1}")
                btn.setProperty("assigned", "false")
                btn.setToolTip(f"SFX Pad {i + 1} (trống){hk_txt}\nBấm để gán file âm thanh")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _toggle_sfx_bar(self) -> None:
        vis = self._sfx_panel.isHidden()
        self._sfx_panel.setVisible(vis)
        if hasattr(self, "_act_toggle_sfx"):
            self._act_toggle_sfx.setChecked(vis)

    def _trigger_sfx_pad(self, index: int, allow_configure: bool = False) -> None:
        if not (0 <= index < len(self._sfx_pads)):
            return
        pad = self._sfx_pads[index]
        fp = str(pad.get("file_path") or "")
        if not fp:
            if allow_configure:
                self._configure_sfx_pad(index)
            return
        if not self._engine.is_available:
            return
        if self._engine.play_sfx(fp, int(pad.get("volume", 100))):
            btn = self._sfx_buttons[index]
            btn.setProperty("flash", "true")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            QTimer.singleShot(350, lambda b=btn: self._clear_sfx_flash(b))
            self.statusBar().showMessage(f"SFX: {pad.get('label') or Path(fp).name}", 1500)

    def _clear_sfx_flash(self, btn: QPushButton) -> None:
        btn.setProperty("flash", "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _configure_sfx_pad(self, index: int) -> None:
        dlg = SfxPadDialog(index, self._sfx_pads[index], self)
        if dlg.exec() == SfxPadDialog.DialogCode.Accepted:
            self._sfx_pads[index] = dlg.values()
            self._refresh_sfx_buttons()

    def _clear_sfx_pad(self, index: int) -> None:
        self._sfx_pads[index] = {"label": "", "file_path": "", "volume": 100}
        self._refresh_sfx_buttons()

    def _show_sfx_pad_menu(self, index: int, pos) -> None:
        menu = QMenu(self)
        act_cfg = menu.addAction("Cài đặt pad...")
        act_clr = menu.addAction("Xóa pad")
        menu.addSeparator()
        act_stop = menu.addAction("Dừng SFX đang phát")
        chosen = menu.exec(self._sfx_buttons[index].mapToGlobal(pos))
        if chosen is act_cfg:
            self._configure_sfx_pad(index)
        elif chosen is act_clr:
            self._clear_sfx_pad(index)
        elif chosen is act_stop:
            self._engine.stop_sfx()

    def _build_footer(self) -> None:
        sb = self.statusBar()
        self._footer_file_label = _ElidedLabel("Unsaved")
        self._footer_file_label.setObjectName("FooterFileLabel")
        self._footer_file_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._footer_file_label.setMinimumWidth(60)
        sb.addWidget(self._footer_file_label, 1)

        self._footer_duck_label = QLabel("")
        self._footer_duck_label.setObjectName("FooterDuckLabel")
        self._footer_duck_label.setVisible(False)
        self._footer_duck_sep = QLabel("|")
        self._footer_duck_sep.setObjectName("FooterSep")
        self._footer_duck_sep.setVisible(False)

        self._footer_mode_label = QLabel("Stop")
        self._footer_mode_label.setObjectName("FooterModeLabel")
        self._footer_mode_label.setProperty("active", "false")

        sep = QLabel("|")
        sep.setObjectName("FooterSep")

        self._footer_count_label = QLabel("0 tracks")
        self._footer_count_label.setObjectName("FooterCountLabel")

        sb.addPermanentWidget(self._footer_duck_label)
        sb.addPermanentWidget(self._footer_duck_sep)
        sb.addPermanentWidget(self._footer_mode_label)
        sb.addPermanentWidget(sep)
        sb.addPermanentWidget(self._footer_count_label)
        sb.showMessage("Ready", 2500)

    def _update_footer(self) -> None:
        if self._tabs.count() > 0:
            panel = self._tabs.currentWidget()
            if isinstance(panel, PlaylistPanel):
                file_text, file_tip, count_text = panel.status_info()
                self._footer_file_label.set_base_tooltip(file_tip)
                self._footer_file_label.setText(file_text)
                self._footer_count_label.setText(count_text)

        mode = self._engine.play_mode
        self._footer_mode_label.setText(MODE_SHORT_LABELS.get(mode, "Stop"))
        self._footer_mode_label.setToolTip(
            f"Chế độ phát: {MODE_MENU_LABELS.get(mode, MODE_LABELS['stop'])}"
        )
        mode_active = "true" if mode != "stop" else "false"
        if self._footer_mode_label.property("active") != mode_active:
            self._footer_mode_label.setProperty("active", mode_active)
            self._footer_mode_label.style().unpolish(self._footer_mode_label)
            self._footer_mode_label.style().polish(self._footer_mode_label)

        duck_on = self._btn_duck.isChecked()
        self._footer_duck_label.setVisible(duck_on)
        self._footer_duck_sep.setVisible(duck_on)
        if duck_on:
            self._footer_duck_label.setText(f"DUCK {self._engine.duck_level}%")
            self._footer_duck_label.setToolTip(
                f"Talkover / Ducking ({self._engine.duck_level}%)"
            )

    def _make_icon_button(
        self,
        icon_name: str,
        tooltip: str,
        *,
        color: str = "#e6e8ee",
        object_name: str = "IconButton",
        checkable: bool = False,
        width: int = 26,
        height: int = 26,
    ) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(object_name)
        btn.setIcon(svg_icon(icon_name, color=color, size=16))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(width, height)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCheckable(checkable)
        btn.setToolTip(tooltip)
        return btn

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("DeckDivider")
        line.setFixedSize(5, 18)
        return line

    def _build_deck(self) -> QFrame:
        deck = QFrame()
        deck.setObjectName("DeckPanel")
        layout = QVBoxLayout(deck)
        layout.setContentsMargins(6, 7, 6, 8)
        layout.setSpacing(6)

        info_row = QHBoxLayout()
        info_row.setSpacing(6)
        self._now_playing_label = _ElidedLabel("Stopped")
        self._now_playing_label.setObjectName("NowPlayingLabel")
        self._now_playing_label.setProperty("state", "stopped")
        self._now_playing_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._now_playing_label.setMinimumWidth(80)
        self._now_playing_label.clicked.connect(self._jump_to_playing)
        self._time_label = QLabel("00:00/--:--")
        self._time_label.setObjectName("TimeLabel")
        self._remain_label = QLabel("")
        self._remain_label.setObjectName("RemainLabel")
        self._remain_label.setProperty("alert", "none")
        self._remain_label.setToolTip("Thời gian còn lại (tính theo Cue Out nếu có)")
        info_row.addWidget(self._now_playing_label, 1)
        info_row.addWidget(self._time_label)
        info_row.addWidget(self._remain_label)
        layout.addLayout(info_row)

        self._waveform_bar = WaveformBar()
        layout.addWidget(self._waveform_bar)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(2)

        # Group 1: Transport
        self._btn_prev = self._make_icon_button(
            "prev_track",
            "Phát bài trước (Ctrl+Left)",
            width=26,
            height=28,
        )
        self._btn_play = self._make_icon_button(
            "play",
            "Phát / Tạm dừng (Space)\nNhấn Enter để phát ngay bài đang chọn",
            object_name="PlayButton",
            width=34,
            height=28,
        )
        self._btn_play.setProperty("active", "false")
        self._btn_next = self._make_icon_button(
            "next_track",
            "Phát bài kế tiếp (Ctrl+Right)",
            width=26,
            height=28,
        )
        self._btn_stop = self._make_icon_button(
            "stop",
            "Dừng ngay lập tức (Shift+Esc)",
            width=26,
            height=28,
        )
        self._btn_fade = self._make_icon_button(
            "fade_out",
            "Fade-Out mượt rồi dừng (Esc)",
            width=26,
            height=28,
        )

        self._btn_prev.clicked.connect(self._play_prev_track)
        self._btn_play.clicked.connect(self._play_or_pause)
        self._btn_next.clicked.connect(self._play_next_track)
        self._btn_stop.clicked.connect(self._engine.stop)
        self._btn_fade.clicked.connect(self._engine.fade_out_and_stop)

        for btn in (self._btn_prev, self._btn_play, self._btn_next, self._btn_stop, self._btn_fade):
            ctrl_row.addWidget(btn)

        ctrl_row.addWidget(self._make_divider())

        # Group 2: Cue & Track settings
        self._btn_set_in = self._make_icon_button(
            "cue_in",
            "Đặt Cue In tại vị trí hiện tại (I)",
            color="#3fb950",
            width=26,
            height=28,
        )
        self._btn_set_out = self._make_icon_button(
            "cue_out",
            "Đặt Cue Out tại vị trí hiện tại (O)",
            color="#f85149",
            width=26,
            height=28,
        )
        self._btn_clear_cue = self._make_icon_button(
            "clear_cue",
            "Xóa Cue In/Out của bài đang chọn (Ctrl+Backspace)",
            width=26,
            height=28,
        )
        self._btn_track_cfg = self._make_icon_button(
            "track_settings",
            "Cài đặt riêng bài hát: Tên, Âm lượng (%), Fade-Out (ms)",
            width=26,
            height=28,
        )

        self._btn_set_in.clicked.connect(self._set_cue_in)
        self._btn_set_out.clicked.connect(self._set_cue_out)
        self._btn_clear_cue.clicked.connect(self._clear_cue_selected)
        self._btn_track_cfg.clicked.connect(lambda: self._edit_track_settings(None))

        for btn in (self._btn_set_in, self._btn_set_out, self._btn_clear_cue, self._btn_track_cfg):
            ctrl_row.addWidget(btn)

        ctrl_row.addWidget(self._make_divider())

        # Group 3: Playback Order dropdown
        self._btn_mode = self._make_icon_button(
            MODE_ICONS["stop"],
            f"Chế độ phát: {MODE_MENU_LABELS['stop']} (Phím M)\nBấm để chọn chế độ khác",
            object_name="ModeButton",
            width=38,
            height=28,
        )
        self._btn_mode.setIconSize(QSize(14, 14))
        self._btn_mode.setText("▾")
        self._btn_mode.setProperty("active", "false")
        self._mode_menu = QMenu(self._btn_mode)
        self._mode_group = QActionGroup(self._mode_menu)
        self._mode_group.setExclusive(True)
        self._mode_actions = {}
        for mode_key in PLAY_MODES:
            act = self._mode_menu.addAction(
                svg_icon(MODE_ICONS[mode_key], size=15),
                MODE_MENU_LABELS[mode_key],
            )
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, m=mode_key: self._select_play_mode(m))
            self._mode_group.addAction(act)
            self._mode_actions[mode_key] = act
        self._btn_mode.setMenu(self._mode_menu)
        ctrl_row.addWidget(self._btn_mode)

        ctrl_row.addStretch(1)

        # Group 4: Volume, Duck, Always-on-Top
        self._vol_icon_label = QLabel()
        self._vol_icon_label.setPixmap(svg_pixmap("volume", color="#9aa0ad", size=16))
        self._vol_icon_label.setFixedSize(18, 20)
        self._vol_icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._vol_icon_label.setToolTip("Âm lượng tổng — Chuột phải để chọn thiết bị xuất âm thanh")
        self._vol_icon_label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._vol_icon_label.customContextMenuRequested.connect(self._show_audio_device_popup)

        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(100)
        self._vol_slider.setMinimumWidth(34)
        self._vol_slider.setMaximumWidth(112)
        self._vol_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._vol_slider.setToolTip("Âm lượng tổng (Master Volume)")
        self._vol_slider.valueChanged.connect(self._on_volume_changed)

        self._vol_value_label = QLabel("100%")
        self._vol_value_label.setObjectName("MutedLabel")
        self._vol_value_label.setFixedWidth(34)
        self._vol_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._btn_duck = self._make_icon_button(
            "duck",
            "Talkover / Ducking (25%) — hạ nhạc nền khi MC nói (Phím D)\nChuột phải để chọn mức giảm",
            object_name="DuckButton",
            checkable=True,
            width=26,
            height=28,
        )
        self._btn_duck.toggled.connect(self._on_duck_toggled)
        self._btn_duck.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._btn_duck.customContextMenuRequested.connect(self._show_duck_menu)

        self._btn_on_top = self._make_icon_button(
            "pin",
            "Ghim cửa sổ luôn nổi trên cùng (Always on Top)",
            object_name="OnTopButton",
            checkable=True,
            width=26,
            height=28,
        )
        self._btn_on_top.toggled.connect(self._toggle_always_on_top)

        ctrl_row.addWidget(self._vol_icon_label)
        ctrl_row.addWidget(self._vol_slider)
        ctrl_row.addWidget(self._vol_value_label)
        ctrl_row.addWidget(self._btn_duck)
        ctrl_row.addWidget(self._btn_on_top)

        layout.addLayout(ctrl_row)
        return deck

    def _add_menu_action(
        self,
        menu: QMenu,
        label: str,
        slot,
        action_id: str | None = None,
    ) -> QAction:
        act = menu.addAction(label)
        act.triggered.connect(slot)
        if action_id is not None:
            self._menu_actions[action_id] = (act, label)
        return act

    def _build_menus(self) -> None:
        menubar = self.menuBar()

        # Shortcut hints are shown via tab text only; actual bindings live in QShortcut
        # to avoid Qt ambiguous shortcut overloads.
        file_menu = menubar.addMenu("File")
        self._add_menu_action(file_menu, "New Playlist Tab", self._new_playlist_tab, "new_tab")
        self._add_menu_action(file_menu, "Open Playlist...", self._open_playlist, "open_playlist")
        self._add_menu_action(file_menu, "Save Playlist", self._save_playlist, "save_playlist")
        self._add_menu_action(file_menu, "Save Playlist As...", self._save_playlist_as)
        self._add_menu_action(file_menu, "Close Tab", self._close_current_tab, "close_tab")
        file_menu.addSeparator()
        self._add_menu_action(file_menu, "Open Workspace...", self._open_workspace, "open_workspace")
        self._add_menu_action(file_menu, "Save Workspace", self._save_workspace, "save_workspace")
        self._add_menu_action(file_menu, "Save Workspace As...", self._save_workspace_as)

        edit_menu = menubar.addMenu("Edit")
        self._add_menu_action(edit_menu, "Undo", self._undo_playlist, "undo")
        self._add_menu_action(edit_menu, "Redo", self._redo_playlist, "redo")

        view_menu = menubar.addMenu("View")
        self._add_menu_action(
            view_menu,
            "Find in Playlist...",
            lambda: self._current_playlist().open_search(),
            "find_playlist",
        )
        self._add_menu_action(
            view_menu,
            "Jump to Playing Track",
            self._jump_to_playing,
            "jump_playing",
        )
        self._act_toggle_sfx = self._add_menu_action(
            view_menu,
            "SFX Pads Bar",
            self._toggle_sfx_bar,
            "toggle_sfx_bar",
        )
        self._act_toggle_sfx.setCheckable(True)
        self._act_toggle_sfx.setChecked(False)
        self._add_menu_action(view_menu, "Toggle Explorer", self._toggle_explorer, "toggle_explorer")

        self._audio_menu = menubar.addMenu("Audio")
        self._audio_menu.aboutToShow.connect(self._populate_audio_menu)

        settings_menu = menubar.addMenu("Settings")
        settings_menu.addAction("Phím tắt... (Hotkeys)").triggered.connect(self._open_hotkeys_dialog)

        help_menu = menubar.addMenu("Help")
        help_menu.addAction("Giới thiệu... (About)").triggered.connect(self._open_about_dialog)

    def _open_about_dialog(self) -> None:
        dlg = AboutDialog(self._app_info, data_dir=self._data_dir, parent=self)
        dlg.exec()

    def _register_shortcut(self, key: str | QKeySequence, slot, action_id: str | None = None) -> QShortcut:
        seq = key if isinstance(key, QKeySequence) else QKeySequence(key)
        sc = QShortcut(seq, self)
        sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
        sc.activated.connect(slot)
        if action_id in self.NO_REPEAT_ACTIONS:
            # Holding the key must not flip a toggle back and forth
            sc.setAutoRepeat(False)
        self._shortcuts.append(sc)
        if action_id is not None:
            self._shortcut_map.setdefault(action_id, []).append(sc)
        return sc

    def _register_action_shortcut(self, key_str: str, slot, action_id: str) -> None:
        primary, companion = hotkey_to_qt_sequences(key_str)
        self._register_shortcut(primary, slot, action_id)
        self._register_shortcut(companion, slot, action_id)

    def _build_shortcuts(self) -> None:
        hk = self._active_hotkeys
        # Playback & cue hotkeys
        self._register_action_shortcut(hk["play_pause"], self._play_or_pause, "play_pause")
        self._register_action_shortcut(hk["play_selected"], self._play_selected, "play_selected")
        self._register_action_shortcut(hk["fade_stop"], self._engine.fade_out_and_stop, "fade_stop")
        self._register_action_shortcut(hk["hard_stop"], self._engine.stop, "hard_stop")
        self._register_action_shortcut(hk["play_prev"], self._play_prev_track, "play_prev")
        self._register_action_shortcut(hk["play_next"], self._play_next_track, "play_next")
        self._register_action_shortcut(hk["set_cue_in"], self._set_cue_in, "set_cue_in")
        self._register_action_shortcut(hk["set_cue_out"], self._set_cue_out, "set_cue_out")
        self._register_action_shortcut(hk["toggle_duck"], lambda: self._btn_duck.toggle(), "toggle_duck")
        self._register_action_shortcut(hk["cycle_mode"], self._cycle_play_mode, "cycle_mode")
        self._register_action_shortcut(hk["seek_back_5"], lambda: self._engine.seek_relative(-5.0), "seek_back_5")
        self._register_action_shortcut(hk["seek_fwd_5"], lambda: self._engine.seek_relative(5.0), "seek_fwd_5")
        self._register_action_shortcut(hk["seek_back_fine"], lambda: self._engine.seek_relative(-0.5), "seek_back_fine")
        self._register_action_shortcut(hk["seek_fwd_fine"], lambda: self._engine.seek_relative(0.5), "seek_fwd_fine")

        # Tabs, playlist, workspace & window hotkeys
        self._register_action_shortcut(hk["new_tab"], self._new_playlist_tab, "new_tab")
        self._register_action_shortcut(hk["close_tab"], self._close_current_tab, "close_tab")
        self._register_action_shortcut(hk["find_playlist"], lambda: self._current_playlist().open_search(), "find_playlist")
        self._register_action_shortcut(hk["jump_playing"], self._jump_to_playing, "jump_playing")
        self._register_action_shortcut(hk["next_tab"], lambda: self._cycle_tab(1), "next_tab")
        self._register_action_shortcut(hk["prev_tab"], lambda: self._cycle_tab(-1), "prev_tab")
        for i in range(9):
            self._register_shortcut(f"Ctrl+{i + 1}", lambda idx=i: self._switch_to_tab(idx))
        self._register_action_shortcut(hk["toggle_explorer"], self._toggle_explorer, "toggle_explorer")
        self._register_action_shortcut(hk["save_playlist"], self._save_playlist, "save_playlist")
        self._register_action_shortcut(hk["open_playlist"], self._open_playlist, "open_playlist")
        self._register_action_shortcut(hk["save_workspace"], self._save_workspace, "save_workspace")
        self._register_action_shortcut(hk["open_workspace"], self._open_workspace, "open_workspace")
        self._register_action_shortcut(hk["duplicate_track"], self._duplicate_selected, "duplicate_track")
        self._register_action_shortcut(hk["clear_cue"], self._clear_cue_selected, "clear_cue")
        self._register_action_shortcut(hk["prev_track"], lambda: self._current_playlist().select_offset(-1), "prev_track")
        self._register_action_shortcut(hk["next_track"], lambda: self._current_playlist().select_offset(1), "next_track")
        self._register_action_shortcut(hk["undo"], self._undo_playlist, "undo")
        self._register_action_shortcut(hk["redo"], self._redo_playlist, "redo")
        self._register_action_shortcut(hk["toggle_sfx_bar"], self._toggle_sfx_bar, "toggle_sfx_bar")
        for i in range(DEFAULT_SFX_COUNT):
            aid = f"sfx_{i + 1}"
            self._register_action_shortcut(
                hk[aid],
                lambda idx=i: self._trigger_sfx_pad(idx, allow_configure=False),
                aid,
            )

        self._refresh_hotkey_labels()

    def _apply_hotkeys(self, overrides: dict[str, str]) -> None:
        self._hotkey_overrides = dict(overrides)
        self._active_hotkeys = resolve_hotkeys(overrides)
        for aid, shortcuts in self._shortcut_map.items():
            primary, companion = hotkey_to_qt_sequences(self._active_hotkeys.get(aid, ""))
            if shortcuts:
                shortcuts[0].setKey(QKeySequence(primary) if primary else QKeySequence())
            if len(shortcuts) > 1:
                shortcuts[1].setKey(QKeySequence(companion) if companion else QKeySequence())
        self._refresh_hotkey_labels()

    def _hk_hint(self, action_id: str) -> str:
        seq = self._active_hotkeys.get(action_id, "")
        return f" ({seq})" if seq else ""

    def _refresh_hotkey_labels(self) -> None:
        for aid, (act, base_label) in self._menu_actions.items():
            seq = self._active_hotkeys.get(aid, "")
            act.setText(f"{base_label}\t{seq}" if seq else base_label)

        self._btn_prev.setToolTip(f"Phát bài trước{self._hk_hint('play_prev')}")
        self._btn_play.setToolTip(
            f"Phát / Tạm dừng{self._hk_hint('play_pause')}\n"
            f"Nhấn{self._hk_hint('play_selected') or ' nút'} để phát ngay bài đang chọn"
        )
        self._btn_next.setToolTip(f"Phát bài kế tiếp{self._hk_hint('play_next')}")
        self._btn_stop.setToolTip(f"Dừng ngay lập tức{self._hk_hint('hard_stop')}")
        self._btn_fade.setToolTip(f"Fade-Out mượt rồi dừng{self._hk_hint('fade_stop')}")
        self._btn_set_in.setToolTip(f"Đặt Cue In tại vị trí hiện tại{self._hk_hint('set_cue_in')}")
        self._btn_set_out.setToolTip(f"Đặt Cue Out tại vị trí hiện tại{self._hk_hint('set_cue_out')}")
        self._btn_clear_cue.setToolTip(f"Xóa Cue In/Out của bài đang chọn{self._hk_hint('clear_cue')}")
        self._add_tab_btn.setToolTip(f"Thêm tab playlist mới{self._hk_hint('new_tab')}")
        self._update_duck_tooltip()
        cur_mode = self._engine.play_mode
        self._btn_mode.setToolTip(
            f"Chế độ phát: {MODE_MENU_LABELS.get(cur_mode, MODE_LABELS['stop'])}{self._hk_hint('cycle_mode')}\n"
            "Bấm để chọn chế độ khác"
        )
        if self._sfx_buttons:
            self._refresh_sfx_buttons()

    def _open_hotkeys_dialog(self) -> None:
        self._dialog_open = True
        for sc in self._shortcuts:
            sc.setEnabled(False)
        try:
            dlg = HotkeySettingsDialog(self._active_hotkeys, self)
            if dlg.exec() == HotkeySettingsDialog.DialogCode.Accepted:
                self._apply_hotkeys(dlg.hotkey_overrides())
                self.statusBar().showMessage("Đã cập nhật phím tắt", 2500)
        finally:
            self._dialog_open = False
            self._on_focus_changed(None, QApplication.focusWidget())

    def _connect_focus_suspension(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)
            app.installEventFilter(self)

    def _sync_shortcuts_enabled(self, focused: QWidget | None = None) -> None:
        active_win = QApplication.activeWindow()
        in_other_window = (
            (focused is not None and focused.window() is not self)
            or (active_win is not None and active_win is not self)
            or (QApplication.activeModalWidget() is not None)
        )
        disabled = self._dialog_open or isinstance(focused, QLineEdit) or in_other_window
        for sc in self._shortcuts:
            sc.setEnabled(not disabled)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # Clicking anywhere outside a focused text box (buttons, waveform,
        # tab bar... which never take focus) releases it, so single-key
        # hotkeys like D / M / Space work again immediately.
        et = event.type()
        if et in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate) and (
            obj is self or isinstance(obj, QDialog)
        ):
            self._sync_shortcuts_enabled(QApplication.focusWidget())
        elif et == QEvent.Type.Show and isinstance(obj, QDialog):
            self._sync_shortcuts_enabled(QApplication.focusWidget())
        elif et == QEvent.Type.Hide and isinstance(obj, QDialog):
            QTimer.singleShot(0, lambda: self._sync_shortcuts_enabled(QApplication.focusWidget()))
        elif et == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
            focused = QApplication.focusWidget()
            if (
                isinstance(focused, QLineEdit)
                and focused.window() is self
                and obj is not focused
                and not focused.isAncestorOf(obj)
                and obj.window() is self
            ):
                focused.clearFocus()
        elif (
            et == QEvent.Type.KeyPress
            and isinstance(obj, QLineEdit)
            and obj.window() is self
            and event.key() == Qt.Key.Key_Escape
        ):
            parent = obj.parent()
            in_item_view = parent is not None and isinstance(parent.parent(), QAbstractItemView)
            if not in_item_view:
                obj.clearFocus()
        return super().eventFilter(obj, event)

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        self._sync_shortcuts_enabled(new)

    def _connect_engine(self) -> None:
        self._engine.position_changed.connect(self._on_engine_position_changed)
        self._engine.duration_changed.connect(self._on_engine_duration_changed)
        self._engine.state_changed.connect(self._on_engine_state_changed)
        self._engine.track_finished.connect(self._on_track_finished)
        self._engine.error.connect(self._on_engine_error)

    def _connect_waveform(self) -> None:
        self._waveform.peaks_ready.connect(self._on_peaks_ready)
        self._waveform.duration_ready.connect(self._on_duration_ready)
        self._waveform.ffmpeg_missing.connect(self._on_ffmpeg_missing)
        self._waveform_bar.seek_requested.connect(self._on_waveform_seek)
        self._waveform_bar.cue_changed.connect(self._on_waveform_cue_changed)

    def _apply_engine_availability(self) -> None:
        if self._engine.is_available:
            return
        for btn in (
            self._btn_prev,
            self._btn_play,
            self._btn_next,
            self._btn_stop,
            self._btn_fade,
            self._btn_set_in,
            self._btn_set_out,
        ):
            btn.setEnabled(False)
        self._now_playing_label.setText("mpv-2.dll not found in bin/ — playback disabled")
        self.statusBar().showMessage("mpv-2.dll not found in bin/ — playback disabled", 6000)

    # --- Tab helpers ---

    def _iter_playlists(self) -> list[PlaylistPanel]:
        panels: list[PlaylistPanel] = []
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if isinstance(w, PlaylistPanel):
                panels.append(w)
        return panels

    def _current_playlist(self) -> PlaylistPanel:
        w = self._tabs.currentWidget()
        if isinstance(w, PlaylistPanel):
            return w
        # Defensive fallback: ensure at least one tab exists.
        return self._add_playlist_tab(Playlist(name="Default Playlist"))

    def _find_panel_by_model_id(self, model_id: str) -> PlaylistPanel | None:
        for panel in self._iter_playlists():
            if panel.model_id == model_id:
                return panel
        return None

    def _find_panel_by_track(self, track: CueTrack) -> PlaylistPanel | None:
        for panel in self._iter_playlists():
            if panel.track_by_id(track.id) is not None:
                return panel
        return None

    def _next_playlist_name(self) -> str:
        existing = {p.playlist().name for p in self._iter_playlists()}
        idx = 2
        while f"Playlist {idx}" in existing:
            idx += 1
        return f"Playlist {idx}"

    def _add_playlist_tab(
        self,
        playlist: Playlist,
        file_path: Path | None = None,
        dirty: bool = False,
        switch: bool = True,
    ) -> PlaylistPanel:
        panel = PlaylistPanel(self._tabs)
        panel.file_path = file_path
        panel.dirty = dirty
        panel.set_compact(self._is_compact)
        panel.tracks_added.connect(self._on_tracks_added)
        panel.cross_tab_move_requested.connect(self._on_cross_tab_move)
        panel.track_settings_requested.connect(self._edit_track_settings)
        panel.playing_track_removed.connect(
            lambda tid, p=panel: self._on_playing_track_removed(p, tid)
        )
        panel.load_playlist(playlist)

        idx = self._tabs.addTab(panel, "")
        # Connect selection/modification tracking after adding tab to avoid spurious
        # dirty flags or recursive lookups while self._tabs is still empty.
        panel.track_selected.connect(
            lambda track, p=panel: self._on_panel_track_selected(p, track)
        )
        panel.track_activated.connect(
            lambda track, p=panel: self._on_panel_track_activated(p, track)
        )
        panel.playlist_modified.connect(lambda p=panel: self._on_panel_modified(p))

        self._update_tab_label(panel)
        if switch:
            self._tabs.setCurrentIndex(idx)
        return panel

    def _update_tab_label(self, panel: PlaylistPanel) -> None:
        idx = self._tabs.indexOf(panel)
        if idx < 0:
            return
        play_icon = ""
        if panel is self._playing_panel:
            if self._engine.state == "playing":
                play_icon = "▶ "
            elif self._engine.state == "paused":
                play_icon = "⏸ "
        dirty_mark = " *" if panel.dirty else ""
        label = f"{play_icon}{panel.playlist().name}{dirty_mark}"
        self._tabs.setTabText(idx, label)
        tip = normalize_path(panel.file_path) if panel.file_path else "Unsaved playlist"
        self._tabs.setTabToolTip(idx, tip)
        if panel is self._tabs.currentWidget():
            self._update_footer()

    def _on_playing_track_removed(self, panel: PlaylistPanel, track_id: str) -> None:
        if (
            panel is self._playing_panel
            and self._engine.state != "stopped"
            and self._engine.current_track is not None
            and self._engine.current_track.id == track_id
        ):
            self._engine.stop()
            self.statusBar().showMessage("Đã dừng phát vì bài đang phát vừa bị xóa", 3000)

    def _on_panel_modified(self, panel: PlaylistPanel) -> None:
        panel.dirty = True
        self._update_tab_label(panel)
        shown = self._displayed_track
        if shown is not None:
            fresh = panel.track_by_id(shown.id)
            if fresh is not None:
                if fresh is not shown:
                    self._displayed_track = fresh
                    self._engine.rebind_current_track(fresh)
                self._waveform_bar.set_cue(fresh.cue_in, fresh.cue_out)
                self._sync_waveform_seekable()
                if self._engine.state != "stopped":
                    self._update_time_label(self._engine.position, self._engine.duration)
                else:
                    self._update_time_label(0.0, fresh.duration or 0.0)
        if panel is self._tabs.currentWidget():
            self._update_title()
            self._update_footer()

    def _on_panel_track_selected(self, panel: PlaylistPanel, track: object) -> None:
        if panel is self._tabs.currentWidget() and self._engine.state == "stopped":
            self._show_track_in_waveform(track if isinstance(track, CueTrack) else None)

    def _on_panel_track_activated(self, panel: PlaylistPanel, track: object) -> None:
        if not self._engine.is_available or not isinstance(track, CueTrack):
            return
        if not track.file_exists():
            self.statusBar().showMessage(f"Missing file: {track.file_path}", 4000)
            return
        self._play_on_panel(panel, track)

    def _on_tab_changed(self, _index: int) -> None:
        self._update_title()
        self._update_footer()
        if self._engine.state == "stopped" and self._tabs.count() > 0:
            panel = self._tabs.currentWidget()
            if isinstance(panel, PlaylistPanel):
                self._show_track_in_waveform(panel.selected_track())

    def _show_tab_context_menu(self, pos) -> None:
        idx = self._tab_bar.tabAt(pos)
        if idx < 0:
            return
        menu = QMenu(self)
        act_rename = menu.addAction("Rename Playlist...")
        act_dup = menu.addAction("Duplicate Tab")
        act_save = menu.addAction("Save Playlist")
        menu.addSeparator()
        act_close = menu.addAction("Close Tab")

        chosen = menu.exec(self._tab_bar.mapToGlobal(pos))
        if chosen is act_rename:
            self._rename_tab(idx)
        elif chosen is act_dup:
            self._duplicate_tab(idx)
        elif chosen is act_save:
            panel = self._tabs.widget(idx)
            if isinstance(panel, PlaylistPanel):
                self._save_playlist_panel(panel)
        elif chosen is act_close:
            self._close_tab(idx)

    def _new_playlist_tab(self) -> None:
        name = self._next_playlist_name()
        self._add_playlist_tab(Playlist(name=name), file_path=None, dirty=False, switch=True)
        self._update_title()
        self.statusBar().showMessage(f"Created tab: {name}", 2000)

    def _rename_tab(self, index: int) -> None:
        if index < 0:
            return
        panel = self._tabs.widget(index)
        if not isinstance(panel, PlaylistPanel):
            return
        current = panel.playlist().name
        name, ok = QInputDialog.getText(self, "Rename Playlist", "Playlist name:", text=current)
        if not ok:
            return
        new_name = name.strip()
        if not new_name or new_name == current:
            return
        panel.playlist().name = new_name
        panel.dirty = True
        self._update_tab_label(panel)
        self._update_title()

    def _duplicate_tab(self, index: int) -> None:
        panel = self._tabs.widget(index)
        if not isinstance(panel, PlaylistPanel):
            return
        src = panel.playlist()
        cloned_tracks = []
        for t in src.tracks:
            ct = CueTrack.from_dict(t.to_dict())
            ct.id = str(uuid.uuid4())
            cloned_tracks.append(ct)
        dup_pl = Playlist(name=f"{src.name} (copy)", tracks=cloned_tracks)
        self._add_playlist_tab(dup_pl, file_path=None, dirty=True, switch=True)
        self._update_title()
        self.statusBar().showMessage(f"Duplicated tab: {src.name}", 2000)

    def _close_current_tab(self) -> None:
        idx = self._tabs.currentIndex()
        if idx >= 0:
            self._close_tab(idx)

    def _close_tab(self, index: int) -> None:
        panel = self._tabs.widget(index)
        if not isinstance(panel, PlaylistPanel):
            return

        if not self._smoke_mode and panel.dirty and panel.playlist().tracks:
            reply = QMessageBox.question(
                self,
                "Unsaved Playlist",
                f"Save changes to '{panel.playlist().name}' before closing?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if reply == QMessageBox.StandardButton.Cancel:
                return
            if reply == QMessageBox.StandardButton.Save:
                if not self._save_playlist_panel(panel):
                    return

        if panel is self._playing_panel and self._engine.state != "stopped":
            self._engine.stop()
            self._playing_panel = None

        self._tabs.removeTab(index)
        panel.deleteLater()

        if self._tabs.count() == 0:
            self._add_playlist_tab(Playlist(name="Default Playlist"), file_path=None, dirty=False)
        self._update_title()

    def _on_cross_tab_move(self, source_model_id: str, rows: list) -> None:
        src = self._find_panel_by_model_id(source_model_id)
        if src is None:
            return
        src_rows = [int(r) for r in rows]
        src.remove_rows(src_rows)
        self.statusBar().showMessage(f"Moved {len(src_rows)} track(s) between tabs", 2000)

    def _on_dropped_on_tab(self, index: int, mime_data: QMimeData) -> None:
        panel = self._tabs.widget(index)
        if not isinstance(panel, PlaylistPanel):
            return
        if panel.accept_mime_drop(mime_data):
            self.statusBar().showMessage(f"Added to tab: {panel.playlist().name}", 2000)

    # --- Config & Session persistence ---

    def _load_config(self) -> None:
        cfg, err = AppConfig.load(self._config_path)
        self._config_load_error = err
        self._cfg_last_playlist = cfg.last_playlist
        self._cfg_last_workspace = cfg.last_workspace
        self._cfg_active_tab = cfg.active_tab_index

        if cfg.last_explorer_path and Path(cfg.last_explorer_path).is_dir():
            self.explorer.set_root_path(cfg.last_explorer_path)

        self._vol_slider.setValue(max(0, min(100, cfg.volume)))

        if cfg.geometry:
            try:
                raw = base64.b64decode(cfg.geometry)
                self.restoreGeometry(QByteArray(raw))
            except (ValueError, TypeError):
                pass

        if cfg.splitter_state:
            try:
                raw = base64.b64decode(cfg.splitter_state)
                self._splitter.restoreState(QByteArray(raw))
                sizes = self._splitter.sizes()
                if self.explorer.isVisible() and sizes and sizes[0] > 0:
                    self._saved_explorer_width = sizes[0]
            except (ValueError, TypeError):
                pass

        if cfg.always_on_top:
            self._btn_on_top.blockSignals(True)
            self._btn_on_top.setChecked(True)
            self._btn_on_top.blockSignals(False)
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        self._engine.set_duck_level(cfg.duck_level)
        self._engine.set_duck_fade_ms(cfg.duck_fade_ms)
        self._engine.set_audio_device(cfg.audio_device)
        self._sfx_pads = normalize_sfx_pads(cfg.sfx_pads)
        self._sfx_panel.setVisible(cfg.show_sfx_bar)
        self._act_toggle_sfx.setChecked(cfg.show_sfx_bar)
        self._refresh_sfx_buttons()
        self._apply_play_mode(cfg.play_mode)
        self._apply_hotkeys(cfg.hotkeys)

    def _build_workspace_snapshot(self, name: str) -> Workspace:
        tabs: list[WorkspaceTab] = []
        for panel in self._iter_playlists():
            fp = normalize_path(panel.file_path) if panel.file_path else None
            tabs.append(WorkspaceTab(playlist=panel.playlist(), file_path=fp))
        return Workspace(
            name=name,
            tabs=tabs,
            active_tab=max(0, self._tabs.currentIndex()),
        )

    def _save_session(self) -> None:
        ws_name = self._current_workspace_name or "Session"
        ws = self._build_workspace_snapshot(ws_name)
        try:
            ws.save(self._session_path)
        except OSError:
            pass

    def _save_config(self) -> None:
        cur = self._tabs.currentWidget()
        last_pl = ""
        if isinstance(cur, PlaylistPanel) and cur.file_path is not None:
            last_pl = normalize_path(cur.file_path)
        cfg = AppConfig(
            last_explorer_path=self.explorer.root_path(),
            volume=self._vol_slider.value(),
            geometry=base64.b64encode(bytes(self.saveGeometry())).decode("ascii"),
            splitter_state=base64.b64encode(bytes(self._splitter.saveState())).decode("ascii"),
            last_playlist=last_pl,
            last_workspace=normalize_path(self._current_workspace_path)
            if self._current_workspace_path
            else "",
            active_tab_index=max(0, self._tabs.currentIndex()),
            always_on_top=self._btn_on_top.isChecked(),
            play_mode=self._engine.play_mode,
            duck_level=self._engine.duck_level,
            duck_fade_ms=self._engine.duck_fade_ms,
            audio_device=self._engine.audio_device,
            hotkeys=dict(self._hotkey_overrides),
            sfx_pads=normalize_sfx_pads(self._sfx_pads),
            show_sfx_bar=not self._sfx_panel.isHidden(),
        )
        try:
            cfg.save(self._config_path)
        except OSError:
            pass

    def _load_initial_session(self) -> None:
        # 1. Auto-saved session workspace (Foobar-style)
        if not self._smoke_mode and self._session_path.is_file():
            try:
                ws = Workspace.load(self._session_path)
                if ws.tabs:
                    self._apply_workspace(ws, workspace_path=None, restore_named=self._cfg_last_workspace)
                    self.statusBar().showMessage("Session restored", 2500)
                    return
            except (OSError, ValueError, json.JSONDecodeError):
                pass

        # 2. Last saved workspace
        if self._cfg_last_workspace and Path(self._cfg_last_workspace).is_file():
            try:
                wp = Path(self._cfg_last_workspace)
                ws = Workspace.load(wp)
                if ws.tabs:
                    self._apply_workspace(ws, workspace_path=wp)
                    self.statusBar().showMessage(f"Loaded workspace: {wp.name}", 3000)
                    return
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                self._warn_load_error("Workspace Load Error", self._cfg_last_workspace, exc)

        # 3. Last playlist (backward compatibility)
        candidates: list[Path] = []
        if self._cfg_last_playlist:
            candidates.append(Path(self._cfg_last_playlist))
        candidates.append(self._playlists_dir / "Default Playlist.json")

        for path in candidates:
            if path.is_file():
                try:
                    pl = Playlist.load(path)
                    self._add_playlist_tab(pl, file_path=path, dirty=False, switch=True)
                    self._update_title()
                    self.statusBar().showMessage(f"Loaded: {path.name}", 3000)
                    return
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    self._warn_load_error("Playlist Load Error", path.name, exc)

        # 4. Empty default tab
        self._add_playlist_tab(Playlist(name="Default Playlist"), file_path=None, dirty=False)
        self._update_title()

    def _warn_load_error(self, title: str, target: str, exc: Exception) -> None:
        if not self._smoke_mode:
            QMessageBox.warning(
                self,
                title,
                f"Could not load {target}:\n{exc}\n\nFalling back to defaults.",
            )
        else:
            self.statusBar().showMessage(f"Could not load {target}: {exc}", 5000)

    def _apply_workspace(
        self,
        ws: Workspace,
        workspace_path: Path | None,
        restore_named: str = "",
    ) -> None:
        if self._engine.state != "stopped":
            self._engine.stop()
        self._playing_panel = None

        while self._tabs.count() > 0:
            w = self._tabs.widget(0)
            self._tabs.removeTab(0)
            if w is not None:
                w.deleteLater()

        if workspace_path is not None:
            self._current_workspace_path = workspace_path
            self._current_workspace_name = ws.name
        elif restore_named and Path(restore_named).is_file():
            self._current_workspace_path = Path(restore_named)
            self._current_workspace_name = ws.name
        else:
            self._current_workspace_path = None
            self._current_workspace_name = ws.name

        for tab in ws.tabs:
            fp = Path(tab.file_path) if tab.file_path else None
            self._add_playlist_tab(tab.playlist, file_path=fp, dirty=False, switch=False)

        if self._tabs.count() == 0:
            self._add_playlist_tab(Playlist(name="Default Playlist"), file_path=None, dirty=False)
        else:
            target = max(0, min(ws.active_tab, self._tabs.count() - 1))
            self._tabs.setCurrentIndex(target)
        self._update_title()
        self._update_footer()

    # --- Startup warnings ---

    def _show_startup_warnings(self) -> None:
        if self._config_load_error:
            QMessageBox.warning(
                self,
                "Config Load Error",
                f"Could not read {self._config_path.name}:\n{self._config_load_error}\n\n"
                "Using default settings.",
            )
        if not self._engine.is_available:
            QMessageBox.critical(
                self,
                "Playback Engine Unavailable",
                "Could not load libmpv (libmpv-2.dll / mpv-2.dll).\n\n"
                "Please place libmpv-2.dll or mpv-2.dll inside the 'bin/' folder and restart LK CueDeck.\n\n"
                "You can still edit and save playlists in the meantime.",
            )
        if not self._waveform.is_available:
            self._show_ffmpeg_warning_once()

    def _show_ffmpeg_warning_once(self) -> None:
        if self._ffmpeg_dialog_shown:
            return
        self._ffmpeg_dialog_shown = True
        QMessageBox.warning(
            self,
            "FFmpeg Not Found",
            "ffmpeg.exe was not found in 'bin/' or system PATH.\n\n"
            "Audio tracks will use a flat seekbar, and durations will be filled in when tracks are played.",
        )

    # --- Playback & Cue ---

    def _play_or_pause(self) -> None:
        if not self._engine.is_available:
            return
        if self._engine.state == "stopped":
            self._play_selected()
        else:
            self._engine.toggle_pause()

    def _play_selected(self) -> None:
        if not self._engine.is_available:
            return
        panel = self._current_playlist()
        track = panel.selected_track()
        if track is None:
            return
        if not track.file_exists():
            self.statusBar().showMessage(f"Missing file: {track.file_path}", 4000)
            return
        if self._playing_panel is not None and self._playing_panel is not panel:
            old = self._playing_panel
            old.set_playing(None, "stopped")
            self._playing_panel = panel
            self._update_tab_label(old)
        else:
            self._playing_panel = panel
        self._last_playing_panel = panel
        self._engine.play_track(track, exact_duration=self._exact_duration_for(track))

    def _play_on_panel(self, panel: PlaylistPanel, track: CueTrack) -> None:
        if self._playing_panel is not None and self._playing_panel is not panel:
            old = self._playing_panel
            old.set_playing(None, "stopped")
            self._playing_panel = panel
            self._update_tab_label(old)
        else:
            self._playing_panel = panel
        self._last_playing_panel = panel
        if panel is self._tabs.currentWidget():
            row = panel.row_of_track(track.id)
            if row is not None:
                panel.select_row(row)
        self._engine.play_track(track, exact_duration=self._exact_duration_for(track))

    def _play_prev_track(self) -> None:
        if not self._engine.is_available:
            return
        mode = self._engine.play_mode
        wrap = mode == "repeat_playlist"
        if (
            self._engine.state != "stopped"
            and self._playing_panel is not None
            and self._tabs.indexOf(self._playing_panel) >= 0
            and self._engine.current_track is not None
        ):
            panel = self._playing_panel
            target = panel.prev_playable_track(self._engine.current_track.id, wrap=wrap)
        else:
            panel = self._current_playlist()
            ref = panel.selected_track()
            target = panel.prev_playable_track(ref.id, wrap=wrap) if ref else panel.last_playable_track()
        if target is None:
            self.statusBar().showMessage("Đã ở đầu danh sách", 2000)
            return
        self._play_on_panel(panel, target)

    def _play_next_track(self) -> None:
        if not self._engine.is_available:
            return
        mode = self._engine.play_mode
        wrap = mode == "repeat_playlist"
        if (
            self._engine.state != "stopped"
            and self._playing_panel is not None
            and self._tabs.indexOf(self._playing_panel) >= 0
            and self._engine.current_track is not None
        ):
            panel = self._playing_panel
            ref = self._engine.current_track
            target = (
                panel.random_playable_track(exclude_track_id=ref.id)
                if mode == "random"
                else panel.next_playable_track(ref.id, wrap=wrap)
            )
        else:
            panel = self._current_playlist()
            ref = panel.selected_track()
            target = panel.next_playable_track(ref.id, wrap=wrap) if ref else panel.first_playable_track()
        if target is None:
            self.statusBar().showMessage("Đã ở cuối danh sách", 2000)
            return
        self._play_on_panel(panel, target)

    def _jump_to_playing(self) -> None:
        if self._engine.state == "stopped" or self._engine.current_track is None:
            self.statusBar().showMessage("Không có bài nào đang phát", 2000)
            return
        panel = self._playing_panel
        if panel is None or self._tabs.indexOf(panel) < 0:
            panel = self._find_panel_by_track(self._engine.current_track)
        if panel is None:
            self.statusBar().showMessage("Không tìm thấy tab chứa bài đang phát", 2500)
            return
        idx = self._tabs.indexOf(panel)
        if idx >= 0:
            self._tabs.setCurrentIndex(idx)
            panel.select_track_by_id(self._engine.current_track.id)
            self.statusBar().showMessage(f"Đang phát ở tab: {panel.playlist().name}", 2000)

    def _update_now_playing_label(self) -> None:
        if not self._engine.is_available:
            return
        if self._engine.state != "stopped" and self._engine.current_track is not None:
            track = self._engine.current_track
            icon = "▶" if self._engine.state == "playing" else "⏸"
            suffix = " [Audio-only]" if track.is_video else ""
            text = f"{icon} {track.title}{suffix}"
            label_state = self._engine.state
            self._now_playing_label.set_clickable(True)
            tip_lines = [text]
            if self._playing_panel is not None and self._tabs.indexOf(self._playing_panel) >= 0:
                tip_lines.append(f"Tab: {self._playing_panel.playlist().name}")
            tip_lines.append("Bấm để quay về bài đang phát (Ctrl+G)")
            self._now_playing_label.set_base_tooltip("\n".join(tip_lines))
        else:
            if self._displayed_track is not None:
                suffix = " [Audio-only]" if self._displayed_track.is_video else ""
                text = f"Stopped — {self._displayed_track.title}{suffix}"
            else:
                text = "Stopped"
            label_state = "stopped"
            self._now_playing_label.set_clickable(False)
            self._now_playing_label.set_base_tooltip("")
        self._now_playing_label.setText(text)
        if self._now_playing_label.property("state") != label_state:
            self._now_playing_label.setProperty("state", label_state)
            self._now_playing_label.style().unpolish(self._now_playing_label)
            self._now_playing_label.style().polish(self._now_playing_label)
        self._now_playing_label.refresh_elide()

    def _exact_duration_for(self, track: CueTrack | None) -> float | None:
        if track is None or track.is_video:
            return None
        return self._waveform.get_exact_duration(track.file_path)

    def _sync_waveform_seekable(self) -> None:
        can_seek = (
            self._engine.state != "stopped"
            and self._displayed_track is not None
            and self._displayed_track is self._engine.current_track
        )
        self._waveform_bar.set_seekable(can_seek)

    def _show_track_in_waveform(self, track: CueTrack | None) -> None:
        self._displayed_track = track
        if track is None:
            self._waveform_bar.clear()
            self._time_label.setText("00:00/--:--")
            self._update_now_playing_label()
            return

        if track.is_video:
            self._waveform_bar.set_track(track, peaks=None, loading=False)
        else:
            cached = self._waveform.get_cached_peaks(track.file_path)
            if cached is not None:
                self._waveform_bar.set_track(track, peaks=cached, loading=False)
            else:
                self._waveform_bar.set_track(
                    track,
                    peaks=None,
                    loading=self._waveform.is_available,
                )
                self._waveform.request_peaks(track)

        exact_dur = self._exact_duration_for(track)
        if exact_dur is not None:
            self._waveform_bar.set_duration(exact_dur)
            if track.duration is None or abs(track.duration - exact_dur) > 0.5:
                for panel in self._iter_playlists():
                    panel.update_duration_for_path(track.file_path, exact_dur, force=True)

        if track.duration is None:
            self._waveform.request_duration(track)

        if self._engine.state != "stopped" and track is self._engine.current_track:
            if exact_dur is not None:
                self._engine.set_exact_duration(exact_dur)
            if self._engine.duration > 0:
                self._waveform_bar.set_duration(self._engine.duration)
            self._waveform_bar.set_position(self._engine.position)
            self._update_time_label(self._engine.position, self._engine.duration)
        else:
            self._update_time_label(0.0, exact_dur or track.duration or 0.0)
        self._sync_waveform_seekable()
        self._update_now_playing_label()

    def _on_tracks_added(self, tracks: list) -> None:
        for track in tracks:
            if isinstance(track, CueTrack) and track.duration is None:
                self._waveform.request_duration(track)

    def _on_peaks_ready(self, file_path: str, peaks: list) -> None:
        if (
            self._displayed_track is not None
            and not self._displayed_track.is_video
            and normalize_path(self._displayed_track.file_path) == file_path
        ):
            self._waveform_bar.set_peaks(peaks, loading=False)

    def _on_duration_ready(self, file_path: str, duration: float) -> None:
        exact = self._waveform.get_exact_duration(file_path)
        is_exact = exact is not None and abs(exact - duration) < 0.01
        for panel in self._iter_playlists():
            panel.update_duration_for_path(file_path, duration, force=is_exact)
        if (
            is_exact
            and self._engine.state != "stopped"
            and self._engine.current_track is not None
            and normalize_path(self._engine.current_track.file_path) == file_path
        ):
            self._engine.set_exact_duration(duration)
        if (
            self._displayed_track is not None
            and normalize_path(self._displayed_track.file_path) == file_path
        ):
            if (
                is_exact
                or self._engine.state == "stopped"
                or self._displayed_track is not self._engine.current_track
            ):
                self._waveform_bar.set_duration(duration)
            if self._engine.state == "stopped":
                self._update_time_label(0.0, duration)
            elif is_exact and self._displayed_track is self._engine.current_track:
                self._update_time_label(self._engine.position, duration)

    def _on_ffmpeg_missing(self) -> None:
        self.statusBar().showMessage("ffmpeg.exe not found — using flat seekbar", 5000)
        if not self._smoke_mode:
            self._show_ffmpeg_warning_once()

    def _on_waveform_seek(self, seconds: float) -> None:
        if (
            self._engine.state != "stopped"
            and self._displayed_track is not None
            and self._displayed_track is self._engine.current_track
        ):
            self._engine.seek_absolute(seconds)

    def _undo_playlist(self) -> None:
        panel = self._current_playlist()
        if panel.undo():
            self._sync_after_undo_redo(panel)
            self.statusBar().showMessage("Đã hoàn tác (Undo)", 2000)

    def _redo_playlist(self) -> None:
        panel = self._current_playlist()
        if panel.redo():
            self._sync_after_undo_redo(panel)
            self.statusBar().showMessage("Đã làm lại (Redo)", 2000)

    def _sync_after_undo_redo(self, panel: PlaylistPanel) -> None:
        if self._engine.state == "stopped":
            self._show_track_in_waveform(panel.selected_track())
        elif self._engine.current_track is not None:
            refreshed = panel.track_by_id(self._engine.current_track.id)
            if refreshed is not None:
                self._engine.rebind_current_track(refreshed)
                if self._displayed_track is not None and self._displayed_track.id == refreshed.id:
                    self._displayed_track = refreshed
                self._waveform_bar.set_cue(refreshed.cue_in, refreshed.cue_out)
                self._sync_waveform_seekable()
                panel.set_playing(refreshed.id, self._engine.state)
                self._update_now_playing_label()
                self._update_time_label(self._engine.position, self._engine.duration)

    def _on_waveform_cue_changed(self, cue_in: object, cue_out: object) -> None:
        track = self._displayed_track
        if track is None:
            return
        prev_in, prev_out = track.cue_in, track.cue_out
        c_in = float(cue_in) if cue_in is not None else None
        c_out = float(cue_out) if cue_out is not None else None
        if not track.set_cue(c_in, c_out):
            self._waveform_bar.set_cue(prev_in, prev_out)
            self.statusBar().showMessage("Invalid cue range", 2500)
            return
        owner = self._find_panel_by_track(track)
        if owner is not None:
            track.cue_in, track.cue_out = prev_in, prev_out
            owner.push_undo()
            track.cue_in, track.cue_out = c_in, c_out
            owner.refresh_track(track.id)
            self._on_panel_modified(owner)
        self.statusBar().showMessage(f"Cue updated: {track.cue_range_text()}", 2000)

    def _set_cue_in(self) -> None:
        if self._engine.state == "stopped":
            self.statusBar().showMessage("Start playback to set Cue In", 2500)
            return
        track = self._engine.current_track
        if track is None:
            return
        prev_in, prev_out = track.cue_in, track.cue_out
        pos = round(self._engine.position, 2)
        if not track.set_cue(pos, prev_out):
            self.statusBar().showMessage("Invalid Cue In (must be < Cue Out and duration)", 3000)
            return
        owner = self._playing_panel or self._find_panel_by_track(track)
        if owner is not None:
            track.cue_in, track.cue_out = prev_in, prev_out
            owner.push_undo()
            track.cue_in, track.cue_out = pos, prev_out
            owner.refresh_track(track.id)
            self._on_panel_modified(owner)
        if self._displayed_track is track:
            self._waveform_bar.set_cue(track.cue_in, track.cue_out)
        self.statusBar().showMessage(f"Cue In set: {fmt_time(pos, show_tenths=True)}", 2500)

    def _set_cue_out(self) -> None:
        if self._engine.state == "stopped":
            self.statusBar().showMessage("Start playback to set Cue Out", 2500)
            return
        track = self._engine.current_track
        if track is None:
            return
        prev_in, prev_out = track.cue_in, track.cue_out
        pos = round(self._engine.position, 2)
        if not track.set_cue(prev_in, pos):
            self.statusBar().showMessage("Invalid Cue Out (must be > Cue In and <= duration)", 3000)
            return
        owner = self._playing_panel or self._find_panel_by_track(track)
        if owner is not None:
            track.cue_in, track.cue_out = prev_in, prev_out
            owner.push_undo()
            track.cue_in, track.cue_out = prev_in, pos
            owner.refresh_track(track.id)
            self._on_panel_modified(owner)
        if self._displayed_track is track:
            self._waveform_bar.set_cue(track.cue_in, track.cue_out)
        self.statusBar().showMessage(f"Cue Out set: {fmt_time(pos, show_tenths=True)}", 2500)

    def _on_volume_changed(self, value: int) -> None:
        self._vol_value_label.setText(f"{value}%")
        icon_name = "volume_mute" if value == 0 else "volume"
        self._vol_icon_label.setPixmap(svg_pixmap(icon_name, color="#9aa0ad", size=16))
        self._engine.set_master_volume(value)

    def _on_duck_toggled(self, checked: bool) -> None:
        self._btn_duck.setIcon(svg_icon("duck", color="#181a1f" if checked else "#e6e8ee", size=16))
        self._engine.set_ducked(checked)
        if checked:
            self.statusBar().showMessage(f"Duck ON ({self._engine.duck_level}%)", 2000)
        else:
            self.statusBar().showMessage("Duck OFF (100%)", 2000)
        self._update_footer()

    def _update_duck_tooltip(self) -> None:
        self._btn_duck.setToolTip(
            f"Talkover / Ducking ({self._engine.duck_level}%) — hạ nhạc nền khi MC nói{self._hk_hint('toggle_duck')}\n"
            "Chuột phải để chọn mức giảm"
        )

    def _show_duck_menu(self, pos) -> None:
        menu = QMenu(self)
        for level in DUCK_LEVEL_PRESETS:
            act = menu.addAction(f"Duck to {level}%")
            act.setCheckable(True)
            act.setChecked(self._engine.duck_level == level)
            act.triggered.connect(lambda _c=False, lv=level: self._set_duck_level(lv))
        menu.exec(self._btn_duck.mapToGlobal(pos))

    def _set_duck_level(self, level: int) -> None:
        self._engine.set_duck_level(level)
        self._update_duck_tooltip()
        self._update_footer()
        self.statusBar().showMessage(f"Duck level set to {self._engine.duck_level}%", 2000)

    def _apply_play_mode(self, mode: str) -> None:
        self._engine.set_play_mode(mode)
        cur = self._engine.play_mode
        self._btn_mode.setIcon(svg_icon(MODE_ICONS.get(cur, "mode_stop"), size=14))
        self._btn_mode.setToolTip(
            f"Chế độ phát: {MODE_MENU_LABELS.get(cur, MODE_LABELS['stop'])}{self._hk_hint('cycle_mode')}\n"
            "Bấm để chọn chế độ khác"
        )
        act = self._mode_actions.get(cur)
        if act is not None:
            act.setChecked(True)
        self._btn_mode.setProperty("active", "true" if cur != "stop" else "false")
        self._btn_mode.style().unpolish(self._btn_mode)
        self._btn_mode.style().polish(self._btn_mode)
        self._update_footer()

    def _select_play_mode(self, mode: str) -> None:
        self._apply_play_mode(mode)
        cur = self._engine.play_mode
        self.statusBar().showMessage(f"Playback order: {MODE_MENU_LABELS[cur]}", 2000)

    def _cycle_play_mode(self) -> None:
        idx = PLAY_MODES.index(self._engine.play_mode)
        next_mode = PLAY_MODES[(idx + 1) % len(PLAY_MODES)]
        self._select_play_mode(next_mode)

    def _on_track_finished(self) -> None:
        panel = self._last_playing_panel
        track = self._engine.current_track
        mode = self._engine.play_mode
        if mode not in AUTO_ADVANCE_MODES or panel is None or track is None:
            return
        if self._tabs.indexOf(panel) < 0:
            return
        if mode == "default":
            next_track = panel.next_playable_track(track.id, wrap=False)
        elif mode == "repeat_playlist":
            next_track = panel.next_playable_track(track.id, wrap=True)
        else:
            next_track = panel.random_playable_track(exclude_track_id=track.id)
        if next_track is None:
            self.statusBar().showMessage("End of playlist", 2500)
            return
        self._playing_panel = panel
        self._last_playing_panel = panel
        self._engine.play_track(next_track, exact_duration=self._exact_duration_for(next_track))

    def _edit_track_settings(self, track: object = None) -> None:
        target = track if isinstance(track, CueTrack) else (
            self._current_playlist().selected_track() or self._displayed_track
        )
        if target is None:
            return
        dlg = TrackSettingsDialog(target, self)
        if dlg.exec() != TrackSettingsDialog.DialogCode.Accepted:
            return
        new_title, new_vol, new_fade_in, new_fade_out, new_note = dlg.values()
        owner = self._find_panel_by_track(target)
        if owner is not None:
            owner.push_undo()
        if new_title:
            target.title = new_title
        target.volume = new_vol
        target.fade_in_ms = new_fade_in
        target.fade_out_ms = new_fade_out
        target.note = new_note
        if owner is not None:
            owner.refresh_track(target.id)
            self._on_panel_modified(owner)
        if target is self._engine.current_track:
            self._engine.refresh_volume()
        if target is self._engine.current_track or target is self._displayed_track:
            self._update_now_playing_label()
        self.statusBar().showMessage(
            f"Updated '{target.title}' (Vol {target.volume}%, In {target.fade_in_ms} ms, Out {target.fade_out_ms} ms)",
            3000,
        )

    def _populate_audio_menu(self) -> None:
        self._fill_audio_menu(self._audio_menu)

    def _fill_audio_menu(self, menu: QMenu) -> None:
        menu.clear()
        group = QActionGroup(menu)
        group.setExclusive(True)
        current = self._engine.audio_device
        for dev_name, desc in self._engine.list_audio_devices():
            act = menu.addAction(desc)
            act.setCheckable(True)
            act.setChecked(dev_name == current)
            act.triggered.connect(
                lambda _c=False, n=dev_name, d=desc: self._select_audio_device(n, d)
            )
            group.addAction(act)

    def _show_audio_device_popup(self, pos) -> None:
        menu = QMenu(self)
        self._fill_audio_menu(menu)
        menu.exec(self._vol_icon_label.mapToGlobal(pos))

    def _select_audio_device(self, device_name: str, description: str) -> None:
        if self._engine.set_audio_device(device_name):
            self.statusBar().showMessage(f"Audio output: {description}", 2500)

    def _switch_to_tab(self, index: int) -> None:
        if 0 <= index < self._tabs.count():
            self._tabs.setCurrentIndex(index)

    def _cycle_tab(self, delta: int) -> None:
        count = self._tabs.count()
        if count <= 1:
            return
        self._tabs.setCurrentIndex((self._tabs.currentIndex() + delta) % count)

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()

    def _update_time_label(self, pos: float, dur: float) -> None:
        dur_val = dur if dur > 0 else None
        self._time_label.setText(f"{fmt_time(pos)}/{fmt_time(dur_val)}")

        track = (
            self._engine.current_track
            if self._engine.state != "stopped"
            else self._displayed_track
        )
        end_point: float | None = None
        if track is not None and track.cue_out is not None:
            end_point = track.cue_out
        elif dur > 0:
            end_point = dur

        if end_point is not None and end_point > 0:
            rem = max(0.0, end_point - pos)
            self._remain_label.setText(fmt_time(rem))
            if self._engine.state == "playing":
                alert = "crit" if rem <= 10.0 else ("warn" if rem <= 15.0 else "none")
            else:
                alert = "none"
        else:
            self._remain_label.setText("")
            alert = "none"

        if alert != self._remain_alert:
            self._remain_alert = alert
            self._remain_label.setProperty("alert", alert)
            self._remain_label.style().unpolish(self._remain_label)
            self._remain_label.style().polish(self._remain_label)

    def _on_engine_state_changed(self, state: str) -> None:
        track = self._engine.current_track
        if state == "playing":
            self._btn_play.setIcon(svg_icon("pause", color="#ffffff", size=16))
            self._btn_play.setProperty("active", "true")
        else:
            self._btn_play.setIcon(svg_icon("play", color="#e6e8ee", size=16))
            self._btn_play.setProperty("active", "false")
        self._btn_play.style().unpolish(self._btn_play)
        self._btn_play.style().polish(self._btn_play)

        self._update_now_playing_label()

        if self._playing_panel is not None:
            active_id = track.id if state != "stopped" and track is not None else None
            self._playing_panel.set_playing(active_id, state)
            self._update_tab_label(self._playing_panel)
            if state == "stopped":
                self._playing_panel = None

        if state == "stopped":
            self._show_track_in_waveform(self._current_playlist().selected_track())
        elif track is not None and self._displayed_track is not track:
            self._show_track_in_waveform(track)
        self._sync_waveform_seekable()

    def _on_engine_position_changed(self, pos: float) -> None:
        self._update_time_label(pos, self._engine.duration)
        if self._displayed_track is self._engine.current_track:
            self._waveform_bar.set_position(pos)

    def _on_engine_duration_changed(self, dur: float) -> None:
        self._update_time_label(self._engine.position, dur)
        track = self._engine.current_track
        if track is not None and dur > 0:
            if self._displayed_track is track:
                self._waveform_bar.set_duration(dur)
            for panel in self._iter_playlists():
                panel.update_duration_for_path(track.file_path, dur)

    def _on_engine_error(self, message: str) -> None:
        self.statusBar().showMessage(message, 5000)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._smoke_mode:
            self._save_session()
            self._save_config()
        self._waveform.shutdown()
        self._engine.shutdown()
        super().closeEvent(event)

    # --- Explorer / Playlist actions ---

    def _on_explorer_file_activated(self, path: str) -> None:
        panel = self._current_playlist()
        added = panel.add_files([path])
        if added > 0:
            self.statusBar().showMessage(
                f"Added to {panel.playlist().name}: {Path(path).name}",
                2500,
            )

    def _duplicate_selected(self) -> None:
        n = self._current_playlist().duplicate_selected()
        if n == 1:
            self.statusBar().showMessage("Track duplicated", 2000)
        elif n > 1:
            self.statusBar().showMessage(f"Duplicated {n} tracks", 2000)

    def _clear_cue_selected(self) -> None:
        # While playing and the displayed track has a cue, clear that cue first;
        # otherwise clear cues for all selected rows in the active tab.
        if (
            self._engine.state != "stopped"
            and self._displayed_track is not None
            and (
                self._displayed_track.cue_in is not None
                or self._displayed_track.cue_out is not None
            )
        ):
            target = self._displayed_track
            panel = self._find_panel_by_track(target)
            if panel is not None:
                panel.push_undo()
                target.clear_cue()
                panel.refresh_track(target.id)
                self._on_panel_modified(panel)
                self._waveform_bar.set_cue(None, None)
                self.statusBar().showMessage("Cue cleared", 2000)
                return

        n = self._current_playlist().clear_cue_selected()
        if n == 1:
            self.statusBar().showMessage("Cue cleared", 2000)
        elif n > 1:
            self.statusBar().showMessage(f"Cleared cue for {n} tracks", 2000)

    def _toggle_explorer(self) -> None:
        sizes = self._splitter.sizes()
        if self.explorer.isVisible() and sizes[0] > 0:
            self._saved_explorer_width = sizes[0]
            self.explorer.hide()
        else:
            self.explorer.show()
            total = max(self.width(), self._saved_explorer_width + 320)
            self._splitter.setSizes([self._saved_explorer_width, total - self._saved_explorer_width])
        self._update_compact_mode()

    def _update_compact_mode(self) -> None:
        self._is_compact = self._tabs.width() < self.COMPACT_WIDTH_THRESHOLD
        for panel in self._iter_playlists():
            panel.set_compact(self._is_compact)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_compact_mode()

    def _update_title(self) -> None:
        app_name = self._app_info.app_name
        if self._tabs.count() == 0:
            self.setWindowTitle(app_name)
            return
        panel = self._tabs.currentWidget()
        pl_name = panel.playlist().name if isinstance(panel, PlaylistPanel) else ""
        if self._current_workspace_path is not None:
            ws_name = self._current_workspace_name or self._current_workspace_path.stem
            self.setWindowTitle(f"{app_name} — [{ws_name}] {pl_name}")
        else:
            self.setWindowTitle(f"{app_name} — {pl_name}")

    # --- File: Playlist ---

    def _open_playlist(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Playlist",
            str(self._playlists_dir),
            "JSON Playlists (*.json);;All Files (*)",
        )
        if not selected:
            return
        path = Path(selected)
        norm = normalize_path(path)
        for i, panel in enumerate(self._iter_playlists()):
            if panel.file_path is not None and normalize_path(panel.file_path) == norm:
                self._tabs.setCurrentIndex(i)
                self.statusBar().showMessage(f"Switched to: {panel.playlist().name}", 2500)
                return
        try:
            pl = Playlist.load(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(
                self,
                "Playlist Load Error",
                f"Failed to open playlist:\n{exc}",
            )
            return
        self._add_playlist_tab(pl, file_path=path, dirty=False, switch=True)
        self._update_title()
        self.statusBar().showMessage(f"Opened: {path.name}", 3000)

    def _save_playlist(self) -> None:
        self._save_playlist_panel(self._current_playlist())

    def _save_playlist_panel(self, panel: PlaylistPanel) -> bool:
        if panel.file_path is not None:
            return self._write_playlist(panel, panel.file_path)
        candidate = self._playlists_dir / f"{sanitize_filename(panel.playlist().name)}.json"
        if candidate.exists():
            return self._save_playlist_as(panel, suggested=candidate)
        return self._write_playlist(panel, candidate)

    def _save_playlist_as(
        self,
        panel: PlaylistPanel | None = None,
        suggested: Path | None = None,
    ) -> bool:
        target_panel = panel if isinstance(panel, PlaylistPanel) else self._current_playlist()
        start = (
            suggested
            or target_panel.file_path
            or (self._playlists_dir / f"{sanitize_filename(target_panel.playlist().name)}.json")
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Playlist As",
            str(start),
            "JSON Playlists (*.json);;All Files (*)",
        )
        if not selected:
            return False
        path = Path(selected)
        if path.suffix.lower() != ".json":
            path = path.with_suffix(".json")
        target_panel.playlist().name = path.stem
        ok = self._write_playlist(target_panel, path)
        self._update_title()
        return ok

    def _write_playlist(self, panel: PlaylistPanel, path: Path) -> bool:
        try:
            panel.playlist().save(path)
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Playlist Save Error",
                f"Failed to save playlist:\n{exc}",
            )
            return False
        panel.file_path = path
        panel.dirty = False
        self._update_tab_label(panel)
        self.statusBar().showMessage(f"Saved playlist: {path.name}", 3000)
        return True

    # --- File: Workspace ---

    def _open_workspace(self) -> None:
        if not self._smoke_mode and any(p.dirty and p.playlist().tracks for p in self._iter_playlists()):
            reply = QMessageBox.question(
                self,
                "Replace Current Tabs",
                "Some playlist tabs have unsaved changes.\nOpen workspace and replace all tabs?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Workspace",
            str(self._workspaces_dir),
            "JSON Workspaces (*.json);;All Files (*)",
        )
        if not selected:
            return
        path = Path(selected)
        try:
            ws = Workspace.load(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(
                self,
                "Workspace Load Error",
                f"Failed to open workspace:\n{exc}",
            )
            return
        self._apply_workspace(ws, workspace_path=path)
        self.statusBar().showMessage(f"Opened workspace: {path.name}", 3000)

    def _save_workspace(self) -> None:
        if self._current_workspace_path is not None:
            self._write_workspace(self._current_workspace_path)
        else:
            self._save_workspace_as()

    def _save_workspace_as(self) -> None:
        default_name = sanitize_filename(self._current_workspace_name or "Live Show")
        start = self._current_workspace_path or (self._workspaces_dir / f"{default_name}.json")
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Workspace As",
            str(start),
            "JSON Workspaces (*.json);;All Files (*)",
        )
        if not selected:
            return
        path = Path(selected)
        if path.suffix.lower() != ".json":
            path = path.with_suffix(".json")
        self._current_workspace_name = path.stem
        self._current_workspace_path = path
        self._write_workspace(path)
        self._update_title()

    def _write_workspace(self, path: Path) -> bool:
        ws = self._build_workspace_snapshot(self._current_workspace_name or path.stem)
        try:
            ws.save(path)
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Workspace Save Error",
                f"Failed to save workspace:\n{exc}",
            )
            return False
        self.statusBar().showMessage(f"Saved workspace: {path.name}", 3000)
        return True
