from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class AnimationBrowser(QWidget):
    apply_animation_requested = pyqtSignal(str, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Search"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter animations...")
        search_row.addWidget(self.search_input)
        layout.addLayout(search_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Animation"])
        layout.addWidget(self.tree)

        bottom_row = QHBoxLayout()
        bottom_row.addWidget(QLabel("Duration"))
        self.duration_input = QDoubleSpinBox()
        self.duration_input.setRange(0.01, 120.0)
        self.duration_input.setValue(1.0)
        self.duration_input.setSingleStep(0.1)
        bottom_row.addWidget(self.duration_input)
        self.apply_button = QPushButton("Apply")
        bottom_row.addWidget(self.apply_button)
        layout.addLayout(bottom_row)

        self.search_input.textChanged.connect(self._apply_filter)
        self.apply_button.clicked.connect(self._emit_apply)

    def set_catalog(self, catalog: dict[str, list[tuple[str, type]]]) -> None:
        self.tree.clear()
        for category, entries in sorted(catalog.items(), key=lambda item: item[0]):
            parent = QTreeWidgetItem([category])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.tree.addTopLevelItem(parent)
            for label, _animation_cls in entries:
                child = QTreeWidgetItem([label])
                child.setData(0, Qt.ItemDataRole.UserRole, label)
                parent.addChild(child)
            parent.setExpanded(True)

    def selected_animation_label(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        label = item.data(0, Qt.ItemDataRole.UserRole)
        if label is None:
            return None
        return str(label)

    def _emit_apply(self) -> None:
        label = self.selected_animation_label()
        if label is None:
            return
        self.apply_animation_requested.emit(label, float(self.duration_input.value()))

    def _apply_filter(self, text: str) -> None:
        query = text.strip().lower()
        top_level_count = self.tree.topLevelItemCount()
        for index in range(top_level_count):
            parent = self.tree.topLevelItem(index)
            visible_children = 0
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                label = child.text(0).lower()
                hidden = bool(query) and query not in label
                child.setHidden(hidden)
                if not hidden:
                    visible_children += 1
            parent.setHidden(visible_children == 0)

