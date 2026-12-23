from __future__ import annotations

from PySide6.QtCore import QEvent, QKeyCombination, Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import (
    DEFAULT_HOTKEYS,
    DEFAULT_HOTKEY_MAP,
    extract_hotkey_overrides,
    normalize_hotkey_str,
)
from ui.icons import app_icon

_MODIFIER_KEYS = {
    Qt.Key.Key_Control,
    Qt.Key.Key_Shift,
    Qt.Key.Key_Alt,
    Qt.Key.Key_Meta,
    Qt.Key.Key_unknown,
    0,
}
_MOD_MASK = (
    Qt.KeyboardModifier.ControlModifier
    | Qt.KeyboardModifier.ShiftModifier
    | Qt.KeyboardModifier.AltModifier
    | Qt.KeyboardModifier.MetaModifier
)


def key_event_to_sequence(event: QKeyEvent) -> str | None:
    key = event.key()
    if key in _MODIFIER_KEYS:
        return None
    mods = event.modifiers() & _MOD_MASK
    if key == Qt.Key.Key_Backtab:
        key = Qt.Key.Key_Tab
        mods |= Qt.KeyboardModifier.ShiftModifier
    elif key == Qt.Key.Key_Enter:
        key = Qt.Key.Key_Return
    combo = QKeyCombination(mods, Qt.Key(key))
    seq = QKeySequence(combo).toString(QKeySequence.SequenceFormat.PortableText)
    normalized = normalize_hotkey_str(seq)
    return normalized or None


class KeyCaptureButton(QPushButton):
    key_captured = Signal(str)

    def __init__(self, key_seq: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("KeyCaptureButton")
        self._key_seq = key_seq
        self._capturing = False
        self.setProperty("capturing", "false")
        self.setProperty("conflict", "false")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self.start_capture)
        self._refresh_text()

    def key_sequence(self) -> str:
        return self._key_seq

    def set_key_sequence(self, seq: str) -> None:
        self._key_seq = seq.strip()
        self._capturing = False
        self._set_prop("capturing", "false")
        self._refresh_text()

    def set_conflict(self, conflict: bool) -> None:
        self._set_prop("conflict", "true" if conflict else "false")

    def start_capture(self) -> None:
        self._capturing = True
        self._set_prop("capturing", "true")
        self.setFocus()
        self.setText("Nhấn tổ hợp phím...")

    def _stop_capture(self) -> None:
        if not self._capturing:
            return
        self._capturing = False
        self._set_prop("capturing", "false")
        self._refresh_text()

    def _set_prop(self, name: str, value: str) -> None:
        if self.property(name) != value:
            self.setProperty(name, value)
            self.style().unpolish(self)
            self.style().polish(self)

    def _refresh_text(self) -> None:
        self.setText(self._key_seq if self._key_seq else "(Chưa gán)")

    def event(self, e: QEvent) -> bool:
        if self._capturing:
            if e.type() == QEvent.Type.ShortcutOverride:
                e.accept()
                return True
            if e.type() == QEvent.Type.KeyPress and isinstance(e, QKeyEvent):
                seq = key_event_to_sequence(e)
                if seq is not None:
                    self._key_seq = seq
                    self._capturing = False
                    self._set_prop("capturing", "false")
                    self._refresh_text()
                    self.key_captured.emit(seq)
                e.accept()
                return True
        return super().event(e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        self._stop_capture()
        super().focusOutEvent(e)


class HotkeySettingsDialog(QDialog):
    def __init__(self, current_hotkeys: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Quản lý phím tắt")
        self.setWindowIcon(app_icon())
        self.resize(560, 520)

        self._rows: list[tuple[str, str, str]] = list(DEFAULT_HOTKEYS)
        self._buttons: dict[str, KeyCaptureButton] = {}
        self._row_by_id: dict[str, int] = {}

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        hint = QLabel("Bấm vào ô phím tắt (hoặc double-click dòng) rồi nhấn tổ hợp phím mới.")
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Lọc chức năng hoặc phím tắt...")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self._filter_edit)

        self._table = QTableWidget(len(self._rows), 3)
        self._table.setHorizontalHeaderLabels(["Chức năng", "Phím tắt", "Mặc định"])
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(32)
        self._table.setAlternatingRowColors(True)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(1, 165)
        self._table.setColumnWidth(2, 115)

        for row, (aid, label, default_key) in enumerate(self._rows):
            self._row_by_id[aid] = row
            item_lbl = QTableWidgetItem(label)
            item_lbl.setData(Qt.ItemDataRole.UserRole, aid)
            self._table.setItem(row, 0, item_lbl)

            btn = KeyCaptureButton(current_hotkeys.get(aid, default_key), self._table)
            btn.key_captured.connect(lambda _seq, r=row: self._on_key_changed(r))
            self._buttons[aid] = btn
            self._table.setCellWidget(row, 1, btn)

            item_def = QTableWidgetItem(default_key)
            item_def.setTextAlignment(int(Qt.AlignmentFlag.AlignCenter))
            item_def.setForeground(self.palette().placeholderText())
            self._table.setItem(row, 2, item_def)

        self._table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        layout.addWidget(self._table, 1)

        self._conflict_label = QLabel("")
        self._conflict_label.setObjectName("ConflictLabel")
        self._conflict_label.setWordWrap(True)
        self._conflict_label.setVisible(False)
        layout.addWidget(self._conflict_label)

        actions_row = QHBoxLayout()
        btn_clear = QPushButton("Xóa phím")
        btn_clear.setToolTip("Gỡ phím tắt của dòng đang chọn")
        btn_clear.clicked.connect(self._clear_selected)

        btn_reset_row = QPushButton("Mặc định dòng")
        btn_reset_row.setToolTip("Khôi phục phím mặc định cho dòng đang chọn")
        btn_reset_row.clicked.connect(self._reset_selected)

        btn_reset_all = QPushButton("Khôi phục mặc định")
        btn_reset_all.setToolTip("Đặt lại tất cả phím tắt về mặc định ban đầu")
        btn_reset_all.clicked.connect(self._reset_all)

        actions_row.addWidget(btn_clear)
        actions_row.addWidget(btn_reset_row)
        actions_row.addWidget(btn_reset_all)
        actions_row.addStretch(1)

        self._dialog_buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._dialog_buttons.accepted.connect(self.accept)
        self._dialog_buttons.rejected.connect(self.reject)
        actions_row.addWidget(self._dialog_buttons)

        layout.addLayout(actions_row)
        self._validate_conflicts()

    def _selected_action_id(self) -> str | None:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None

    def _on_cell_double_clicked(self, row: int, _col: int) -> None:
        self._table.selectRow(row)
        aid = self._selected_action_id()
        if aid and aid in self._buttons:
            self._buttons[aid].start_capture()

    def _on_key_changed(self, row: int) -> None:
        self._table.selectRow(row)
        self._validate_conflicts()

    def _clear_selected(self) -> None:
        aid = self._selected_action_id()
        if aid and aid in self._buttons:
            self._buttons[aid].set_key_sequence("")
            self._validate_conflicts()

    def _reset_selected(self) -> None:
        aid = self._selected_action_id()
        if aid and aid in self._buttons:
            self._buttons[aid].set_key_sequence(DEFAULT_HOTKEY_MAP[aid])
            self._validate_conflicts()

    def _reset_all(self) -> None:
        for aid, default_key in DEFAULT_HOTKEY_MAP.items():
            self._buttons[aid].set_key_sequence(default_key)
        self._validate_conflicts()

    def _apply_filter(self, text: str) -> None:
        query = text.strip().lower()
        for row, (aid, label, default_key) in enumerate(self._rows):
            cur = self._buttons[aid].key_sequence().lower()
            visible = (
                not query
                or query in label.lower()
                or query in cur
                or query in default_key.lower()
            )
            self._table.setRowHidden(row, not visible)

    def _validate_conflicts(self) -> bool:
        seen: dict[str, list[str]] = {}
        for aid, btn in self._buttons.items():
            seq = btn.key_sequence().strip().lower()
            if seq:
                seen.setdefault(seq, []).append(aid)

        conflicts: set[str] = set()
        dup_labels: list[str] = []
        for _seq, aids in seen.items():
            if len(aids) > 1:
                conflicts.update(aids)
                dup_labels.append(self._buttons[aids[0]].key_sequence())

        for aid, btn in self._buttons.items():
            btn.set_conflict(aid in conflicts)

        ok_btn = self._dialog_buttons.button(QDialogButtonBox.StandardButton.Ok)
        if conflicts:
            keys_text = ", ".join(sorted(set(dup_labels)))
            self._conflict_label.setText(
                f"Phím tắt bị trùng: {keys_text}. Vui lòng đổi hoặc xóa bớt để lưu."
            )
            self._conflict_label.setVisible(True)
            if ok_btn is not None:
                ok_btn.setEnabled(False)
            return False

        self._conflict_label.setVisible(False)
        if ok_btn is not None:
            ok_btn.setEnabled(True)
        return True

    def resolved_hotkeys(self) -> dict[str, str]:
        return {aid: btn.key_sequence() for aid, btn in self._buttons.items()}

    def hotkey_overrides(self) -> dict[str, str]:
        return extract_hotkey_overrides(self.resolved_hotkeys())
