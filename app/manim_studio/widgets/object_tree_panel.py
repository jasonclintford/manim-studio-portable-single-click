from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import AppliedAnimation, ObjectRecord


class ObjectTreePanel(QWidget):
    object_selected = pyqtSignal(str)
    delete_requested = pyqtSignal(str)
    rename_requested = pyqtSignal(str)
    visibility_toggled = pyqtSignal(str, bool)
    lock_toggled = pyqtSignal(str, bool)
    layer_move_requested = pyqtSignal(str, str)
    remove_preset_animation_requested = pyqtSignal(str)
    remove_timeline_segment_requested = pyqtSignal(str, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self._selected_scene_name: str | None = None
        self._animation_entries: list[AppliedAnimation] = []

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Object", "Type", "Layer"])
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.tree)

        buttons_layout = QHBoxLayout()
        self.rename_button = QPushButton("Rename")
        self.delete_button = QPushButton("Delete")
        self.hide_show_button = QPushButton("Hide/Show")
        self.lock_button = QPushButton("Lock/Unlock")
        buttons_layout.addWidget(self.rename_button)
        buttons_layout.addWidget(self.delete_button)
        buttons_layout.addWidget(self.hide_show_button)
        buttons_layout.addWidget(self.lock_button)
        layout.addLayout(buttons_layout)

        layer_buttons_layout = QHBoxLayout()
        self.layer_back_button = QPushButton("Back")
        self.layer_down_button = QPushButton("Layer -")
        self.layer_up_button = QPushButton("Layer +")
        self.layer_front_button = QPushButton("Front")
        layer_buttons_layout.addWidget(self.layer_back_button)
        layer_buttons_layout.addWidget(self.layer_down_button)
        layer_buttons_layout.addWidget(self.layer_up_button)
        layer_buttons_layout.addWidget(self.layer_front_button)
        layout.addLayout(layer_buttons_layout)

        self.animation_summary_label = QLabel(
            "Object Animations: Select an object to view applied animations."
        )
        layout.addWidget(self.animation_summary_label)

        self.animation_tree = QTreeWidget()
        self.animation_tree.setHeaderLabels(
            ["Source", "Animation", "Start (s)", "Duration (s)", "Easing", "Target", "Code"]
        )
        self.animation_tree.setSelectionBehavior(QTreeWidget.SelectionBehavior.SelectRows)
        self.animation_tree.itemSelectionChanged.connect(self._update_remove_animation_enabled)
        self.animation_tree.setMinimumHeight(180)
        layout.addWidget(self.animation_tree)

        animation_buttons_layout = QHBoxLayout()
        self.remove_animation_button = QPushButton("Remove Selected Animation")
        self.remove_animation_button.setEnabled(False)
        self.remove_animation_button.clicked.connect(self._emit_remove_selected_animation)
        animation_buttons_layout.addWidget(self.remove_animation_button)
        layout.addLayout(animation_buttons_layout)

        self.rename_button.clicked.connect(self._emit_rename)
        self.delete_button.clicked.connect(self._emit_delete)
        self.hide_show_button.clicked.connect(self._emit_toggle_visibility)
        self.lock_button.clicked.connect(self._emit_toggle_lock)
        self.layer_back_button.clicked.connect(lambda: self._emit_layer_move("to_back"))
        self.layer_down_button.clicked.connect(lambda: self._emit_layer_move("down"))
        self.layer_up_button.clicked.connect(lambda: self._emit_layer_move("up"))
        self.layer_front_button.clicked.connect(lambda: self._emit_layer_move("to_front"))

    def refresh(self, records: list[ObjectRecord], selected_scene_name: str | None = None) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        selected_item: QTreeWidgetItem | None = None

        for record in records:
            label = record.scene_attr_name
            if record.locked:
                label += " [locked]"
            if not record.visible:
                label += " [hidden]"
            item = QTreeWidgetItem([label, record.type_name, str(record.z_index)])
            item.setData(0, Qt.ItemDataRole.UserRole, record.scene_attr_name)
            self.tree.addTopLevelItem(item)
            if selected_scene_name and selected_scene_name == record.scene_attr_name:
                selected_item = item

        if selected_item is not None:
            selected_item.setSelected(True)
            self._selected_scene_name = selected_item.data(0, Qt.ItemDataRole.UserRole)
        else:
            self._selected_scene_name = None
        self.tree.blockSignals(False)
        self._refresh_animation_tree()

    def refresh_animations(
        self,
        entries: list[AppliedAnimation],
        *,
        selected_scene_name: str | None = None,
    ) -> None:
        self._animation_entries = list(entries)
        if selected_scene_name is not None:
            self._selected_scene_name = selected_scene_name
        self._refresh_animation_tree()

    def selected_scene_name(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        return item.data(0, Qt.ItemDataRole.UserRole)

    def _on_selection_changed(self) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self._selected_scene_name = scene_name
            self.object_selected.emit(scene_name)
        else:
            self._selected_scene_name = None
        self._refresh_animation_tree()

    def _on_item_double_clicked(self, item: QTreeWidgetItem) -> None:
        scene_name = item.data(0, Qt.ItemDataRole.UserRole)
        if scene_name:
            self.rename_requested.emit(scene_name)

    def _emit_delete(self) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self.delete_requested.emit(scene_name)

    def _emit_rename(self) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self.rename_requested.emit(scene_name)

    def _emit_toggle_visibility(self) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self.visibility_toggled.emit(scene_name, True)

    def _emit_toggle_lock(self) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self.lock_toggled.emit(scene_name, True)

    def _emit_layer_move(self, mode: str) -> None:
        scene_name = self.selected_scene_name()
        if scene_name:
            self.layer_move_requested.emit(scene_name, mode)

    def _refresh_animation_tree(self) -> None:
        self.animation_tree.blockSignals(True)
        self.animation_tree.clear()

        scene_name = self._selected_scene_name
        if not scene_name:
            self.animation_summary_label.setText(
                "Object Animations: Select an object to view applied animations."
            )
            self.animation_tree.blockSignals(False)
            self._update_remove_animation_enabled()
            return

        object_entries = [
            entry for entry in self._animation_entries if entry.scene_attr_name == scene_name
        ]
        object_entries.sort(
            key=lambda entry: (
                entry.start_time_sec if entry.start_time_sec is not None else 0.0,
                entry.animation_label,
                entry.animation_id,
            )
        )
        total_duration = sum(max(0.0, float(entry.duration_sec)) for entry in object_entries)
        self.animation_summary_label.setText(
            f"Object Animations ({scene_name}): {len(object_entries)} animations, total {total_duration:.2f}s"
        )

        for entry in object_entries:
            target_label = entry.secondary_scene_attr_name or entry.scene_attr_name
            item = QTreeWidgetItem(
                [
                    entry.source,
                    entry.animation_label,
                    (
                        ""
                        if entry.start_time_sec is None
                        else f"{float(entry.start_time_sec):.2f}"
                    ),
                    f"{float(entry.duration_sec):.2f}",
                    entry.easing or "",
                    target_label,
                    self._code_preview(entry),
                ]
            )
            if entry.source == "preset":
                item.setData(0, Qt.ItemDataRole.UserRole, ("preset", entry.animation_id))
            else:
                item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    (
                        "timeline",
                        entry.object_id,
                        entry.timeline_channel,
                        entry.timeline_later_keyframe_id,
                    ),
                )
            self.animation_tree.addTopLevelItem(item)

        self.animation_tree.blockSignals(False)
        self._update_remove_animation_enabled()

    @staticmethod
    def _code_preview(entry: AppliedAnimation) -> str:
        if entry.source == "preset":
            compact = " ".join((entry.preset_code or "").strip().split())
            if len(compact) <= 80:
                return compact
            return compact[:77].rstrip() + "..."
        channel = entry.timeline_channel or "channel"
        return f"timeline:{channel}"

    def _selected_animation_payload(self) -> tuple | None:
        item = self.animation_tree.currentItem()
        if item is None:
            return None
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(payload, tuple):
            return payload
        return None

    def _update_remove_animation_enabled(self) -> None:
        self.remove_animation_button.setEnabled(self._selected_animation_payload() is not None)

    def _emit_remove_selected_animation(self) -> None:
        payload = self._selected_animation_payload()
        if payload is None:
            return
        source = payload[0]
        if source == "preset" and len(payload) >= 2:
            self.remove_preset_animation_requested.emit(str(payload[1]))
            return
        if source == "timeline" and len(payload) >= 4:
            self.remove_timeline_segment_requested.emit(
                str(payload[1]),
                str(payload[2]),
                str(payload[3]),
            )
