from __future__ import annotations

from PySide6.QtWidgets import QAbstractItemView, QTableView, QTreeView


class _DragSelectMixin:
    """Mouse multi-select like Windows Explorer / foobar2000.

    - Press on an already-selected row and drag  -> drag & drop the selection.
    - Press on an unselected row / empty area and drag -> rubber-band select rows.
    - Ctrl+Click / Shift+Click keep working (ExtendedSelection).
    """

    def _init_drag_select(self) -> None:
        self._drag_wanted = True
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

    def setDragEnabled(self, enable: bool) -> None:  # noqa: N802
        self._drag_wanted = bool(enable)
        super().setDragEnabled(enable)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        idx = self.indexAt(event.position().toPoint())
        sel = self.selectionModel()
        on_selected = idx.isValid() and sel is not None and sel.isSelected(idx)
        QAbstractItemView.setDragEnabled(self, self._drag_wanted and on_selected)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        QAbstractItemView.setDragEnabled(self, self._drag_wanted)


class DragSelectTableView(_DragSelectMixin, QTableView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._init_drag_select()


class DragSelectTreeView(_DragSelectMixin, QTreeView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._init_drag_select()
