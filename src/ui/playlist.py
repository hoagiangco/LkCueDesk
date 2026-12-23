from __future__ import annotations

import json
import random
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QItemSelectionModel,
    QMimeData,
    QModelIndex,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.models import CueTrack, Playlist, fmt_time, is_supported_media, normalize_path
from ui.icons import app_icon
from ui.selectable_views import DragSelectTableView

ROW_MIME = "application/x-cuedeck-rows"
HEADERS = ("#", "Title", "Cue", "Duration")
MISSING_COLOR = QColor("#ff5c5c")
PLAYING_COLOR = QColor("#3fb950")
PAUSED_COLOR = QColor("#d29922")
PLAYING_BG = QColor(63, 185, 80, 32)
PAUSED_BG = QColor(210, 153, 34, 32)
MAX_UNDO = 50


class PlaylistModel(QAbstractTableModel):
    playlist_modified = Signal()
    rows_reordered = Signal(int, int)
    tracks_added = Signal(list)
    cross_tab_move_requested = Signal(str, list)
    playing_track_removed = Signal(str)

    def __init__(self, playlist: Playlist | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model_id: str = str(uuid.uuid4())
        self._playlist: Playlist = playlist if playlist is not None else Playlist()
        self._playing_id: str | None = None
        self._playing_state: str = "stopped"
        self._undo_stack: list[list[dict[str, Any]]] = []
        self._redo_stack: list[list[dict[str, Any]]] = []

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def playlist(self) -> Playlist:
        return self._playlist

    def set_playlist(self, playlist: Playlist) -> None:
        self.beginResetModel()
        self._playlist = playlist
        self._playing_id = None
        self._playing_state = "stopped"
        self._undo_stack.clear()
        self._redo_stack.clear()
        self.endResetModel()

    def push_undo(self) -> None:
        snapshot = [t.to_dict() for t in self._playlist.tracks]
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > MAX_UNDO:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def _restore_snapshot(self, snapshot: list[dict[str, Any]]) -> None:
        removed_id: str | None = None
        self.beginResetModel()
        self._playlist.tracks = [CueTrack.from_dict(d) for d in snapshot]
        if self._playing_id is not None and not any(t.id == self._playing_id for t in self._playlist.tracks):
            removed_id = self._playing_id
            self._playing_id = None
            self._playing_state = "stopped"
        self.endResetModel()
        self.playlist_modified.emit()
        if removed_id is not None:
            self.playing_track_removed.emit(removed_id)

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append([t.to_dict() for t in self._playlist.tracks])
        self._restore_snapshot(self._undo_stack.pop())
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append([t.to_dict() for t in self._playlist.tracks])
        self._restore_snapshot(self._redo_stack.pop())
        return True

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._playlist.tracks)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(HEADERS)

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return HEADERS[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                vcenter = Qt.AlignmentFlag.AlignVCenter
                if section == 0:
                    return int(Qt.AlignmentFlag.AlignHCenter | vcenter)
                if section == 1:
                    return int(Qt.AlignmentFlag.AlignLeft | vcenter)
                if section == 2:
                    return int(Qt.AlignmentFlag.AlignHCenter | vcenter)
                if section == 3:
                    return int(Qt.AlignmentFlag.AlignRight | vcenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if row < 0 or row >= len(self._playlist.tracks):
            return None
        track = self._playlist.tracks[row]
        is_active = bool(
            self._playing_id
            and track.id == self._playing_id
            and self._playing_state in ("playing", "paused")
        )

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                if is_active:
                    return "▶" if self._playing_state == "playing" else "⏸"
                return str(row + 1)
            if col == 1:
                return f"{track.title}  [{track.note}]" if track.note else track.title
            if col == 2:
                return track.cue_range_text()
            if col == 3:
                return fmt_time(track.effective_duration())

        elif role == Qt.ItemDataRole.EditRole and col == 1:
            return track.title

        elif role == Qt.ItemDataRole.ForegroundRole:
            if not track.file_exists():
                return QBrush(MISSING_COLOR)
            if is_active:
                return QBrush(
                    PLAYING_COLOR if self._playing_state == "playing" else PAUSED_COLOR
                )

        elif role == Qt.ItemDataRole.BackgroundRole:
            if is_active:
                return QBrush(
                    PLAYING_BG if self._playing_state == "playing" else PAUSED_BG
                )

        elif role == Qt.ItemDataRole.FontRole:
            if is_active:
                font = QFont()
                font.setBold(True)
                return font

        elif role == Qt.ItemDataRole.ToolTipRole:
            tip = track.file_path
            if not track.file_exists():
                tip += " (File not found)"
            fade_in = f" | Fade-In: {track.fade_in_ms} ms" if track.fade_in_ms > 0 else ""
            tip += f"\nCue: {track.cue_range_text()} | Vol: {track.volume}%{fade_in} | Fade-Out: {track.fade_out_ms} ms"
            if track.note:
                tip += f"\nNote: {track.note}"
            return tip

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            vcenter = Qt.AlignmentFlag.AlignVCenter
            if col == 0:
                return int(Qt.AlignmentFlag.AlignHCenter | vcenter)
            if col == 1:
                return int(Qt.AlignmentFlag.AlignLeft | vcenter)
            if col == 2:
                return int(Qt.AlignmentFlag.AlignHCenter | vcenter)
            if col == 3:
                return int(Qt.AlignmentFlag.AlignRight | vcenter)

        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.ItemIsDropEnabled
        base = (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsDragEnabled
        )
        if index.column() == 1:
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    def setData(  # noqa: N802
        self,
        index: QModelIndex,
        value: Any,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or index.column() != 1:
            return False
        title = str(value).strip()
        if not title:
            return False
        track = self._playlist.tracks[index.row()]
        if track.title == title:
            return False
        self.push_undo()
        track.title = title
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole])
        self.playlist_modified.emit()
        return True

    def supportedDropActions(self) -> Qt.DropAction:  # noqa: N802
        return Qt.DropAction.CopyAction | Qt.DropAction.MoveAction

    def supportedDragActions(self) -> Qt.DropAction:  # noqa: N802
        return Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:  # noqa: N802
        return [ROW_MIME, "text/uri-list"]

    def mimeData(self, indexes: list[QModelIndex]) -> QMimeData:  # noqa: N802
        mime = QMimeData()
        rows = sorted({idx.row() for idx in indexes if idx.isValid()})
        payload = {
            "source_id": self._model_id,
            "rows": rows,
            "tracks": [self._playlist.tracks[r].to_dict() for r in rows],
        }
        mime.setData(ROW_MIME, json.dumps(payload).encode("utf-8"))
        return mime

    def dropMimeData(  # noqa: N802
        self,
        data: QMimeData,
        action: Qt.DropAction,
        row: int,
        column: int,
        parent: QModelIndex,
    ) -> bool:
        if action == Qt.DropAction.IgnoreAction:
            return True

        if row != -1:
            insert_row = row
        elif parent.isValid():
            insert_row = parent.row()
        else:
            insert_row = self.rowCount()

        if data.hasFormat(ROW_MIME):
            try:
                raw = bytes(data.data(ROW_MIME)).decode("utf-8")
                payload = json.loads(raw)
            except (ValueError, TypeError, json.JSONDecodeError):
                return False

            if not isinstance(payload, dict):
                return False
            source_id = str(payload.get("source_id") or "")
            raw_rows = payload.get("rows", [])
            if not isinstance(raw_rows, list):
                return False

            if source_id == self._model_id:
                rows = sorted(
                    {int(r) for r in raw_rows if 0 <= int(r) < len(self._playlist.tracks)}
                )
                if not rows:
                    return False

                moved = [self._playlist.tracks[r] for r in rows]
                row_set = set(rows)
                remaining = [t for i, t in enumerate(self._playlist.tracks) if i not in row_set]
                adjusted_row = insert_row - sum(1 for r in rows if r < insert_row)
                adjusted_row = max(0, min(adjusted_row, len(remaining)))

                self.push_undo()
                self.beginResetModel()
                self._playlist.tracks = (
                    remaining[:adjusted_row] + moved + remaining[adjusted_row:]
                )
                self.endResetModel()
                self.playlist_modified.emit()
                self.rows_reordered.emit(adjusted_row, len(moved))
                return True

            # Cross-tab drop: default is Copy (fresh UUID, preserves title & cue).
            # Hold Shift to Move (removes source rows after inserting).
            raw_tracks = payload.get("tracks", [])
            if not isinstance(raw_tracks, list) or not raw_tracks:
                return False
            copied: list[CueTrack] = []
            for item in raw_tracks:
                if not isinstance(item, dict):
                    continue
                t = CueTrack.from_dict(item)
                t.id = str(uuid.uuid4())
                copied.append(t)
            if not copied:
                return False

            actual_row = self.add_tracks(copied, row=insert_row)
            self.rows_reordered.emit(actual_row, len(copied))
            modifiers = QApplication.keyboardModifiers()
            if (
                source_id
                and raw_rows
                and (modifiers & Qt.KeyboardModifier.ShiftModifier)
            ):
                src_rows = sorted({int(r) for r in raw_rows if int(r) >= 0})
                if src_rows:
                    self.cross_tab_move_requested.emit(source_id, src_rows)
            return True

        if data.hasUrls():
            paths = [
                url.toLocalFile()
                for url in data.urls()
                if url.isLocalFile() and is_supported_media(url.toLocalFile())
            ]
            if not paths:
                return False
            self.add_files(paths, row=insert_row)
            return True

        return False

    def track_at(self, row: int) -> CueTrack | None:
        if 0 <= row < len(self._playlist.tracks):
            return self._playlist.tracks[row]
        return None

    def track_by_id(self, track_id: str) -> CueTrack | None:
        for track in self._playlist.tracks:
            if track.id == track_id:
                return track
        return None

    def add_files(self, paths: list[str], row: int | None = None) -> int:
        valid = [p for p in paths if is_supported_media(p)]
        if not valid:
            return 0
        tracks = [CueTrack.from_path(p) for p in valid]
        self.add_tracks(tracks, row=row)
        return len(tracks)

    def add_tracks(self, tracks: list[CueTrack], row: int | None = None) -> int:
        if not tracks:
            return 0
        self.push_undo()
        insert_row = (
            len(self._playlist.tracks)
            if row is None
            else max(0, min(row, len(self._playlist.tracks)))
        )
        self.beginInsertRows(QModelIndex(), insert_row, insert_row + len(tracks) - 1)
        self._playlist.tracks[insert_row:insert_row] = tracks
        self.endInsertRows()
        self.playlist_modified.emit()
        self.tracks_added.emit(tracks)
        return insert_row

    def duplicate_row(self, row: int) -> int | None:
        track = self.track_at(row)
        if track is None:
            return None
        self.push_undo()
        dup = track.duplicate()
        insert_row = row + 1
        self.beginInsertRows(QModelIndex(), insert_row, insert_row)
        self._playlist.tracks.insert(insert_row, dup)
        self.endInsertRows()
        self.playlist_modified.emit()
        return insert_row

    def duplicate_rows(self, rows: list[int]) -> list[int]:
        valid = sorted({r for r in rows if 0 <= r < len(self._playlist.tracks)})
        if not valid:
            return []
        self.push_undo()
        dups = [self._playlist.tracks[r].duplicate() for r in valid]
        insert_row = valid[-1] + 1
        self.beginInsertRows(QModelIndex(), insert_row, insert_row + len(dups) - 1)
        self._playlist.tracks[insert_row:insert_row] = dups
        self.endInsertRows()
        self.playlist_modified.emit()
        return list(range(insert_row, insert_row + len(dups)))

    def clear_cues(self, rows: list[int]) -> int:
        valid = sorted({r for r in rows if 0 <= r < len(self._playlist.tracks)})
        targets = [
            r for r in valid
            if self._playlist.tracks[r].cue_in is not None
            or self._playlist.tracks[r].cue_out is not None
        ]
        if not targets:
            return 0
        self.push_undo()
        for r in targets:
            self._playlist.tracks[r].clear_cue()
        self.dataChanged.emit(
            self.index(targets[0], 2),
            self.index(targets[-1], 3),
            [Qt.ItemDataRole.DisplayRole],
        )
        self.playlist_modified.emit()
        return len(targets)

    def clear_cue(self, row: int) -> bool:
        return self.clear_cues([row]) > 0

    def remove_rows(self, rows: list[int]) -> int:
        valid = sorted({r for r in rows if 0 <= r < len(self._playlist.tracks)}, reverse=True)
        if not valid:
            return 0
        removed_id: str | None = None
        self.push_undo()
        for r in valid:
            self.beginRemoveRows(QModelIndex(), r, r)
            removed = self._playlist.tracks.pop(r)
            if self._playing_id == removed.id:
                removed_id = removed.id
                self._playing_id = None
                self._playing_state = "stopped"
            self.endRemoveRows()
        self.playlist_modified.emit()
        if removed_id is not None:
            self.playing_track_removed.emit(removed_id)
        return len(valid)

    def set_playing(self, track_id: str | None, state: str = "playing") -> None:
        if track_id is None or state == "stopped":
            new_id = None
            new_state = "stopped"
        else:
            new_id = track_id
            new_state = state if state in ("playing", "paused") else "playing"
        if self._playing_id == new_id and self._playing_state == new_state:
            return
        self._playing_id = new_id
        self._playing_state = new_state
        if self.rowCount() > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(self.rowCount() - 1, self.columnCount() - 1),
                [
                    Qt.ItemDataRole.DisplayRole,
                    Qt.ItemDataRole.ForegroundRole,
                    Qt.ItemDataRole.BackgroundRole,
                    Qt.ItemDataRole.FontRole,
                ],
            )

    def refresh_track(self, track_id: str) -> None:
        for row, track in enumerate(self._playlist.tracks):
            if track.id == track_id:
                self.dataChanged.emit(
                    self.index(row, 0),
                    self.index(row, self.columnCount() - 1),
                    [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ForegroundRole],
                )
                return

    def update_duration_for_path(
        self, file_path: str, duration: float, force: bool = False
    ) -> None:
        if duration <= 0:
            return
        norm = normalize_path(file_path)
        for row, track in enumerate(self._playlist.tracks):
            if normalize_path(track.file_path) != norm:
                continue
            if track.duration is None or (force and abs(track.duration - duration) > 0.5):
                track.duration = duration
                idx = self.index(row, 3)
                self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DisplayRole])


class PlaylistTabBar(QTabBar):
    hover_switch_requested = Signal(int)
    dropped_on_tab = Signal(int, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._hover_index = -1
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(350)
        self._hover_timer.timeout.connect(self._on_hover_timeout)

    def _can_accept(self, mime: QMimeData | None) -> bool:
        return mime is not None and (mime.hasFormat(ROW_MIME) or mime.hasUrls())

    def _on_hover_timeout(self) -> None:
        if 0 <= self._hover_index < self.count():
            self.hover_switch_requested.emit(self._hover_index)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._can_accept(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if not self._can_accept(event.mimeData()):
            event.ignore()
            return
        idx = self.tabAt(event.position().toPoint())
        if idx != self._hover_index:
            self._hover_index = idx
            if idx >= 0:
                self._hover_timer.start()
            else:
                self._hover_timer.stop()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._hover_timer.stop()
        self._hover_index = -1
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._hover_timer.stop()
        self._hover_index = -1
        if not self._can_accept(event.mimeData()):
            event.ignore()
            return
        idx = self.tabAt(event.position().toPoint())
        if idx < 0:
            event.ignore()
            return
        self.dropped_on_tab.emit(idx, event.mimeData())
        event.acceptProposedAction()


class TrackSettingsDialog(QDialog):
    def __init__(self, track: CueTrack, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Track Settings")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(340)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self._title_edit = QLineEdit(track.title)
        form.addRow("Title:", self._title_edit)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(8)
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(track.volume)
        self._vol_spin = QSpinBox()
        self._vol_spin.setRange(0, 100)
        self._vol_spin.setSuffix("%")
        self._vol_spin.setValue(track.volume)
        self._vol_slider.valueChanged.connect(self._vol_spin.setValue)
        self._vol_spin.valueChanged.connect(self._vol_slider.setValue)
        vol_row.addWidget(self._vol_slider, 1)
        vol_row.addWidget(self._vol_spin)
        form.addRow("Track Volume:", vol_row)

        self._fade_in_spin = QSpinBox()
        self._fade_in_spin.setRange(0, 10000)
        self._fade_in_spin.setSingleStep(250)
        self._fade_in_spin.setSuffix(" ms")
        self._fade_in_spin.setValue(track.fade_in_ms)
        form.addRow("Fade-In:", self._fade_in_spin)

        self._fade_spin = QSpinBox()
        self._fade_spin.setRange(0, 10000)
        self._fade_spin.setSingleStep(250)
        self._fade_spin.setSuffix(" ms")
        self._fade_spin.setValue(track.fade_out_ms)
        form.addRow("Fade-Out:", self._fade_spin)

        self._note_edit = QLineEdit(track.note)
        self._note_edit.setPlaceholderText("Ghi chú kịch bản (VD: Đợi MC đọc tên xong)...")
        form.addRow("Note:", self._note_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, int, int, int, str]:
        return (
            self._title_edit.text().strip(),
            self._vol_spin.value(),
            self._fade_in_spin.value(),
            self._fade_spin.value(),
            self._note_edit.text().strip(),
        )


class PlaylistPanel(QWidget):
    track_selected = Signal(object)
    track_activated = Signal(object)
    playlist_modified = Signal()
    tracks_added = Signal(list)
    cross_tab_move_requested = Signal(str, list)
    track_settings_requested = Signal(object)
    playing_track_removed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._compact = False
        self.file_path: Path | None = None
        self.dirty: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(5)

        self._search_matches: list[int] = []
        self._search_pos: int = -1
        self._search_bar = QWidget()
        self._search_bar.setVisible(False)
        s_layout = QHBoxLayout(self._search_bar)
        s_layout.setContentsMargins(0, 0, 0, 0)
        s_layout.setSpacing(4)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Tìm trong playlist... (Enter: tiếp, Esc: đóng)")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._update_search_matches)
        self._search_edit.returnPressed.connect(self._search_next)
        self._search_edit.installEventFilter(self)

        self._search_count = QLabel("")
        self._search_count.setObjectName("MutedLabel")
        self._search_count.setMinimumWidth(34)
        self._search_count.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_prev = QPushButton("‹")
        btn_prev.setObjectName("MiniButton")
        btn_prev.setFixedSize(22, 22)
        btn_prev.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_prev.setToolTip("Kết quả trước (Shift+Enter)")
        btn_prev.clicked.connect(self._search_prev)

        btn_next = QPushButton("›")
        btn_next.setObjectName("MiniButton")
        btn_next.setFixedSize(22, 22)
        btn_next.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_next.setToolTip("Kết quả tiếp (Enter)")
        btn_next.clicked.connect(self._search_next)

        btn_close = QPushButton("×")
        btn_close.setObjectName("MiniButton")
        btn_close.setFixedSize(22, 22)
        btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_close.setToolTip("Đóng tìm kiếm (Esc)")
        btn_close.clicked.connect(self.close_search)

        s_layout.addWidget(self._search_edit, 1)
        s_layout.addWidget(self._search_count)
        s_layout.addWidget(btn_prev)
        s_layout.addWidget(btn_next)
        s_layout.addWidget(btn_close)
        layout.addWidget(self._search_bar)

        self._model = PlaylistModel(parent=self)
        self._model.playlist_modified.connect(self._on_model_modified)
        self._model.rows_reordered.connect(self._on_rows_reordered)
        self._model.tracks_added.connect(self.tracks_added)
        self._model.cross_tab_move_requested.connect(self.cross_tab_move_requested)
        self._model.playing_track_removed.connect(self.playing_track_removed)

        self._view = DragSelectTableView()
        self._view.setModel(self._model)
        self._view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._view.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        self._view.setDragEnabled(True)
        self._view.setAcceptDrops(True)
        self._view.setDropIndicatorShown(True)
        self._view.setDragDropOverwriteMode(False)
        self._view.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self._view.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._view.setAlternatingRowColors(True)
        self._view.setShowGrid(False)
        self._view.setWordWrap(False)
        self._view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._view.verticalHeader().setVisible(False)
        self._view.verticalHeader().setDefaultSectionSize(28)

        self._adjusting_columns: bool = False
        self._col_min_widths: tuple[int, int, int, int] = (30, 60, 54, 52)

        hdr = self._view.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setMinimumSectionSize(30)
        for col in range(len(HEADERS)):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        self._view.setColumnWidth(0, 36)
        self._view.setColumnWidth(2, 84)
        self._view.setColumnWidth(3, 68)
        hdr.sectionResized.connect(self._on_header_section_resized)
        self._view.viewport().installEventFilter(self)

        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._view.customContextMenuRequested.connect(self._show_context_menu)
        self._view.selectionModel().currentRowChanged.connect(self._on_current_row_changed)
        self._view.doubleClicked.connect(self._on_double_clicked)

        self._delete_shortcut = QShortcut(
            QKeySequence(Qt.Key.Key_Delete),
            self._view,
            self.remove_selected,
            context=Qt.ShortcutContext.WidgetShortcut,
        )

        layout.addWidget(self._view, 1)

    @property
    def model_id(self) -> str:
        return self._model.model_id

    def playlist(self) -> Playlist:
        return self._model.playlist

    def status_info(self) -> tuple[str, str, str]:
        base = self.file_path.name if self.file_path else "Unsaved"
        file_text = f"{base} *" if self.dirty else base
        file_tip = normalize_path(self.file_path) if self.file_path else "Unsaved playlist"
        n = len(self._model.playlist.tracks)
        count_text = f"{n} track" if n == 1 else f"{n} tracks"
        return file_text, file_tip, count_text

    def accept_mime_drop(self, data: QMimeData) -> bool:
        if data.hasFormat(ROW_MIME):
            try:
                payload = json.loads(bytes(data.data(ROW_MIME)).decode("utf-8"))
                if isinstance(payload, dict) and str(payload.get("source_id") or "") == self.model_id:
                    return False
            except (ValueError, TypeError, json.JSONDecodeError):
                return False
        return self._model.dropMimeData(data, Qt.DropAction.CopyAction, -1, -1, QModelIndex())

    def remove_rows(self, rows: list[int]) -> int:
        removed = self._model.remove_rows(rows)
        if removed > 0 and self._model.rowCount() == 0:
            self.track_selected.emit(None)
        return removed

    def load_playlist(self, playlist: Playlist) -> None:
        self._model.set_playlist(playlist)
        if self._model.rowCount() > 0:
            self.select_row(0)
            self.tracks_added.emit(list(playlist.tracks))
        else:
            self.track_selected.emit(None)

    def add_files(self, paths: list[str], row: int | None = None) -> int:
        count = self._model.add_files(paths, row=row)
        if count > 0 and self.selected_row() is None:
            self.select_row(0)
        return count

    def selected_row(self) -> int | None:
        current = self._view.currentIndex()
        if current.isValid():
            return current.row()
        rows = self.selected_rows()
        return rows[0] if rows else None

    def selected_rows(self) -> list[int]:
        sel = self._view.selectionModel()
        if sel is None:
            return []
        return sorted({idx.row() for idx in sel.selectedRows()})

    def selected_track(self) -> CueTrack | None:
        row = self.selected_row()
        return self._model.track_at(row) if row is not None else None

    def select_row(self, row: int) -> None:
        count = self._model.rowCount()
        if count == 0:
            return
        clamped = max(0, min(row, count - 1))
        idx = self._model.index(clamped, 1)
        sel = self._view.selectionModel()
        sel.setCurrentIndex(
            idx,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        self._view.scrollTo(idx)

    def select_offset(self, delta: int) -> None:
        count = self._model.rowCount()
        if count == 0:
            return
        current = self.selected_row()
        if current is None:
            target = 0 if delta >= 0 else count - 1
        else:
            target = max(0, min(current + delta, count - 1))
        self.select_row(target)

    def duplicate_selected(self) -> int:
        rows = self.selected_rows()
        if not rows:
            cur = self.selected_row()
            rows = [cur] if cur is not None else []
        new_rows = self._model.duplicate_rows(rows)
        if new_rows:
            self._on_rows_reordered(new_rows[0], len(new_rows))
        return len(new_rows)

    def clear_cue_selected(self) -> int:
        rows = self.selected_rows()
        if not rows:
            cur = self.selected_row()
            rows = [cur] if cur is not None else []
        return self._model.clear_cues(rows)

    def remove_selected(self) -> int:
        rows = self.selected_rows()
        if not rows:
            cur = self.selected_row()
            rows = [cur] if cur is not None else []
        removed = self._model.remove_rows(rows)
        if removed > 0 and self._model.rowCount() > 0:
            self.select_row(min(rows[0], self._model.rowCount() - 1))
        elif self._model.rowCount() == 0:
            self.track_selected.emit(None)
        return removed

    def set_playing(self, track_id: str | None, state: str = "playing") -> None:
        self._model.set_playing(track_id, state)

    def track_by_id(self, track_id: str) -> CueTrack | None:
        return self._model.track_by_id(track_id)

    def select_track_by_id(self, track_id: str) -> bool:
        for row, track in enumerate(self._model.playlist.tracks):
            if track.id == track_id:
                self.select_row(row)
                return True
        return False

    def next_playable_track(self, current_track_id: str, wrap: bool = False) -> CueTrack | None:
        tracks = self._model.playlist.tracks
        start_idx = -1
        for i, t in enumerate(tracks):
            if t.id == current_track_id:
                start_idx = i
                break
        if start_idx < 0:
            return None
        for t in tracks[start_idx + 1 :]:
            if t.file_exists():
                return t
        if wrap:
            for t in tracks[: start_idx + 1]:
                if t.file_exists():
                    return t
        return None

    def random_playable_track(self, exclude_track_id: str | None = None) -> CueTrack | None:
        playable = [t for t in self._model.playlist.tracks if t.file_exists()]
        if not playable:
            return None
        if exclude_track_id and len(playable) > 1:
            pool = [t for t in playable if t.id != exclude_track_id]
            if pool:
                return random.choice(pool)
        return random.choice(playable)

    def prev_playable_track(self, current_track_id: str, wrap: bool = False) -> CueTrack | None:
        tracks = self._model.playlist.tracks
        start_idx = -1
        for i, t in enumerate(tracks):
            if t.id == current_track_id:
                start_idx = i
                break
        if start_idx < 0:
            return None
        for t in reversed(tracks[:start_idx]):
            if t.file_exists():
                return t
        if wrap:
            for t in reversed(tracks[start_idx:]):
                if t.file_exists():
                    return t
        return None

    def first_playable_track(self) -> CueTrack | None:
        for t in self._model.playlist.tracks:
            if t.file_exists():
                return t
        return None

    def last_playable_track(self) -> CueTrack | None:
        for t in reversed(self._model.playlist.tracks):
            if t.file_exists():
                return t
        return None

    def row_of_track(self, track_id: str) -> int | None:
        for i, t in enumerate(self._model.playlist.tracks):
            if t.id == track_id:
                return i
        return None

    def refresh_track(self, track_id: str) -> None:
        self._model.refresh_track(track_id)

    def update_duration_for_path(
        self, file_path: str, duration: float, force: bool = False
    ) -> None:
        self._model.update_duration_for_path(file_path, duration, force=force)

    def push_undo(self) -> None:
        self._model.push_undo()

    def can_undo(self) -> bool:
        return self._model.can_undo()

    def can_redo(self) -> bool:
        return self._model.can_redo()

    def undo(self) -> bool:
        return self._model.undo()

    def redo(self) -> bool:
        return self._model.redo()

    def _fit_title_column(self) -> None:
        if self._adjusting_columns:
            return
        vp_w = self._view.viewport().width()
        if vp_w <= 0:
            return
        other = (
            self._view.columnWidth(0)
            + self._view.columnWidth(2)
            + self._view.columnWidth(3)
        )
        title_w = max(self._col_min_widths[1], vp_w - other)
        if self._view.columnWidth(1) == title_w:
            return
        self._adjusting_columns = True
        try:
            self._view.setColumnWidth(1, title_w)
        finally:
            self._adjusting_columns = False

    def _on_header_section_resized(
        self, logical_index: int, old_size: int, new_size: int
    ) -> None:
        if self._adjusting_columns or not (0 <= logical_index < len(self._col_min_widths)):
            return
        min_w = self._col_min_widths[logical_index]
        if new_size < min_w:
            self._adjusting_columns = True
            try:
                self._view.setColumnWidth(logical_index, min_w)
            finally:
                self._adjusting_columns = False
            new_size = min_w
        if old_size <= 0:
            return
        neighbor_map = {0: 1, 1: 2, 2: 3}
        if logical_index in neighbor_map:
            neighbor = neighbor_map[logical_index]
            delta = new_size - old_size
            target_w = max(
                self._col_min_widths[neighbor],
                self._view.columnWidth(neighbor) - delta,
            )
            if target_w != self._view.columnWidth(neighbor):
                self._adjusting_columns = True
                try:
                    self._view.setColumnWidth(neighbor, target_w)
                finally:
                    self._adjusting_columns = False

    def set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        self._fit_title_column()

    def open_search(self) -> None:
        self._search_bar.setVisible(True)
        self._search_edit.setFocus()
        self._search_edit.selectAll()
        self._update_search_matches(self._search_edit.text())

    def close_search(self) -> None:
        self._search_bar.setVisible(False)
        self._search_matches.clear()
        self._search_pos = -1
        self._search_count.setText("")
        self._view.setFocus()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        view = getattr(self, "_view", None)
        if view is not None and obj is view.viewport() and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
        ):
            self._fit_title_column()
            return False
        if obj is self._search_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self.close_search()
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                self._search_prev()
                return True
        return super().eventFilter(obj, event)

    def _update_search_matches(self, text: str) -> None:
        query = text.strip().lower()
        if not query:
            self._search_matches.clear()
            self._search_pos = -1
            self._search_count.setText("")
            return
        matches: list[int] = []
        for row, track in enumerate(self._model.playlist.tracks):
            fname = Path(track.file_path).name.lower()
            if query in track.title.lower() or query in fname:
                matches.append(row)
        self._search_matches = matches
        if matches:
            self._search_pos = 0
            self.select_row(matches[0])
            self._search_count.setText(f"1/{len(matches)}")
        else:
            self._search_pos = -1
            self._search_count.setText("0/0")

    def _search_next(self) -> None:
        if not self._search_matches:
            return
        self._search_pos = (self._search_pos + 1) % len(self._search_matches)
        self.select_row(self._search_matches[self._search_pos])
        self._search_count.setText(f"{self._search_pos + 1}/{len(self._search_matches)}")

    def _search_prev(self) -> None:
        if not self._search_matches:
            return
        self._search_pos = (self._search_pos - 1) % len(self._search_matches)
        self.select_row(self._search_matches[self._search_pos])
        self._search_count.setText(f"{self._search_pos + 1}/{len(self._search_matches)}")

    def _on_model_modified(self) -> None:
        self.playlist_modified.emit()

    def _on_rows_reordered(self, first_row: int, count: int) -> None:
        if count <= 0:
            return
        sel = self._view.selectionModel()
        sel.clearSelection()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for r in range(first_row, first_row + count):
            sel.select(self._model.index(r, 0), flags)
        sel.setCurrentIndex(
            self._model.index(first_row, 1),
            QItemSelectionModel.SelectionFlag.Current,
        )

    def _on_current_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        track = self._model.track_at(current.row()) if current.isValid() else None
        self.track_selected.emit(track)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        track = self._model.track_at(index.row())
        if track is not None:
            self.track_activated.emit(track)

    def _show_context_menu(self, pos) -> None:
        idx = self._view.indexAt(pos)
        if not idx.isValid():
            return
        if idx.row() not in self.selected_rows():
            self.select_row(idx.row())

        sel_count = len(self.selected_rows())
        menu = QMenu(self)
        act_settings = menu.addAction("Track Settings...")
        menu.addSeparator()
        if sel_count > 1:
            act_dup = menu.addAction(f"Duplicate {sel_count} Tracks")
            act_clear = menu.addAction(f"Clear Cue ({sel_count} tracks)")
            menu.addSeparator()
            act_remove = menu.addAction(f"Remove {sel_count} Tracks")
        else:
            act_dup = menu.addAction("Duplicate Track")
            act_clear = menu.addAction("Clear Cue")
            menu.addSeparator()
            act_remove = menu.addAction("Remove from Playlist")

        chosen = menu.exec(self._view.viewport().mapToGlobal(pos))
        if chosen is act_settings:
            track = self._model.track_at(idx.row())
            if track is not None:
                self.track_settings_requested.emit(track)
        elif chosen is act_dup:
            self.duplicate_selected()
        elif chosen is act_clear:
            self.clear_cue_selected()
        elif chosen is act_remove:
            self.remove_selected()
