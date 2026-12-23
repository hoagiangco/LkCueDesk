from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFileSystemModel,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from core.models import NAME_FILTERS, SUPPORTED_EXTS, is_supported_media, normalize_path
from ui.icons import svg_icon
from ui.selectable_views import DragSelectTreeView


class ExplorerPanel(QWidget):
    file_activated = Signal(str)
    root_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root_path = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._root_btn = QPushButton()
        self._root_btn.setObjectName("IconButton")
        self._root_btn.setIcon(svg_icon("folder", size=16))
        self._root_btn.setIconSize(QSize(16, 16))
        self._root_btn.setFixedSize(28, 28)
        self._root_btn.setToolTip("Chọn thư mục gốc chứa nhạc / video")
        self._root_btn.clicked.connect(self._choose_root_folder)
        toolbar.addWidget(self._root_btn)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filter files...")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.textChanged.connect(self._on_filter_text_changed)
        toolbar.addWidget(self._filter_edit, 1)

        layout.addLayout(toolbar)

        self._path_label = QLabel()
        self._path_label.setObjectName("MutedLabel")
        self._path_label.setContentsMargins(2, 0, 2, 0)
        self._path_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        layout.addWidget(self._path_label)

        self._model = QFileSystemModel(self)
        self._model.setFilter(
            QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot
        )
        self._model.setNameFilters(NAME_FILTERS)
        self._model.setNameFilterDisables(False)

        self._tree = DragSelectTreeView()
        self._tree.setModel(self._model)
        self._tree.setHeaderHidden(True)
        for col in (1, 2, 3):
            self._tree.hideColumn(col)
        self._tree.setDragEnabled(True)
        self._tree.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._tree.setUniformRowHeights(True)
        self._tree.setIndentation(12)
        self._tree.setIconSize(QSize(16, 16))
        self._tree.doubleClicked.connect(self._on_double_clicked)
        layout.addWidget(self._tree, 1)

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(200)
        self._filter_timer.timeout.connect(self._apply_filter)

        music_dir = Path.home() / "Music"
        initial_root = music_dir if music_dir.is_dir() else Path.home()
        self.set_root_path(str(initial_root))

    def root_path(self) -> str:
        return self._root_path

    def set_root_path(self, path: str) -> None:
        p = Path(path)
        if not p.is_dir():
            return
        norm = normalize_path(p)
        self._root_path = norm
        index = self._model.setRootPath(norm)
        self._tree.setRootIndex(index)
        self._update_path_label()
        self.root_changed.emit(norm)

    def _update_path_label(self) -> None:
        self._path_label.setToolTip(self._root_path)
        elided = self._path_label.fontMetrics().elidedText(
            self._root_path,
            Qt.TextElideMode.ElideMiddle,
            max(80, self._path_label.width()),
        )
        self._path_label.setText(elided)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._root_path:
            self._update_path_label()

    def _choose_root_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select Media Folder",
            self._root_path or str(Path.home()),
        )
        if selected:
            self.set_root_path(selected)

    def _on_filter_text_changed(self, _text: str) -> None:
        self._filter_timer.start()

    def _apply_filter(self) -> None:
        query = self._filter_edit.text().strip()
        if not query:
            self._model.setNameFilters(NAME_FILTERS)
        else:
            self._model.setNameFilters(
                [f"*{query}*{ext}" for ext in sorted(SUPPORTED_EXTS)]
            )

    def _on_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid() or self._model.isDir(index):
            return
        path = self._model.filePath(index)
        if is_supported_media(path):
            self.file_activated.emit(normalize_path(path))
