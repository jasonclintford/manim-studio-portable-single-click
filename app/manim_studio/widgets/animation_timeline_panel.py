from __future__ import annotations

from collections import defaultdict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import AppliedAnimation


class AnimationTimelinePanel(QWidget):
    remove_preset_requested = pyqtSignal(str)
    remove_timeline_segment_requested = pyqtSignal(str, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self._entries: list[AppliedAnimation] = []
        self._selected_scene_name: str | None = None

        summary_row = QHBoxLayout()
        self.selected_duration_label = QLabel("Selected object duration: 0.00s")
        summary_row.addWidget(self.selected_duration_label)
        self.scene_duration_label = QLabel("Estimated scene duration: 0.00s")
        summary_row.addWidget(self.scene_duration_label)
        layout.addLayout(summary_row)

        filters_row = QHBoxLayout()
        filters_row.addWidget(QLabel("Object"))
        self.object_filter = QComboBox()
        self.object_filter.addItem("All objects")
        filters_row.addWidget(self.object_filter)
        filters_row.addWidget(QLabel("Search"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter animation label/source/code...")
        filters_row.addWidget(self.search_input)
        layout.addLayout(filters_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            [
                "Object",
                "Source",
                "Animation",
                "Start (s)",
                "Duration (s)",
                "Easing",
                "Target",
                "Code",
            ]
        )
        self.tree.setSelectionBehavior(QTreeWidget.SelectionBehavior.SelectRows)
        self.tree.itemSelectionChanged.connect(self._update_remove_button_enabled)
        layout.addWidget(self.tree)

        buttons_row = QHBoxLayout()
        self.remove_selected_button = QPushButton("Remove Selected")
        self.remove_selected_button.setEnabled(False)
        self.remove_selected_button.clicked.connect(self._emit_remove_selected)
        buttons_row.addWidget(self.remove_selected_button)
        layout.addLayout(buttons_row)

        self.object_filter.currentTextChanged.connect(lambda _value: self._rebuild_tree())
        self.search_input.textChanged.connect(lambda _value: self._rebuild_tree())

    def refresh(
        self,
        entries: list[AppliedAnimation],
        *,
        selected_scene_name: str | None,
        selected_duration_sec: float,
        scene_duration_sec: float,
    ) -> None:
        self.selected_duration_label.setText(
            f"Selected object duration: {selected_duration_sec:.2f}s"
        )
        self.scene_duration_label.setText(
            f"Estimated scene duration: {scene_duration_sec:.2f}s"
        )
        self._entries = list(entries)
        self._selected_scene_name = selected_scene_name
        self._refresh_object_filter_choices(selected_scene_name)
        self._rebuild_tree()

    def _refresh_object_filter_choices(self, selected_scene_name: str | None) -> None:
        current_choice = self.object_filter.currentText()
        object_names = sorted({entry.scene_attr_name for entry in self._entries})

        self.object_filter.blockSignals(True)
        self.object_filter.clear()
        self.object_filter.addItem("All objects")
        for object_name in object_names:
            self.object_filter.addItem(object_name)

        if current_choice and current_choice in {"All objects", *object_names}:
            target_choice = current_choice
        elif selected_scene_name and selected_scene_name in object_names:
            target_choice = selected_scene_name
        else:
            target_choice = "All objects"
        self.object_filter.setCurrentText(target_choice)
        self.object_filter.blockSignals(False)

    def _filtered_entries(self) -> list[AppliedAnimation]:
        selected_object = self.object_filter.currentText()
        query = self.search_input.text().strip().lower()

        filtered: list[AppliedAnimation] = []
        for entry in self._entries:
            if selected_object and selected_object != "All objects":
                if entry.scene_attr_name != selected_object:
                    continue

            if query:
                haystack = " ".join(
                    [
                        entry.scene_attr_name,
                        entry.source,
                        entry.animation_label,
                        entry.easing or "",
                        entry.secondary_scene_attr_name or "",
                        entry.timeline_channel or "",
                        entry.preset_code or "",
                    ]
                ).lower()
                if query not in haystack:
                    continue

            filtered.append(entry)
        return filtered

    @staticmethod
    def _truncate_code(value: str, max_len: int = 80) -> str:
        compact = " ".join(value.strip().split())
        if len(compact) <= max_len:
            return compact
        return compact[: max_len - 3].rstrip() + "..."

    def _code_preview(self, entry: AppliedAnimation) -> str:
        if entry.source == "preset":
            return self._truncate_code(entry.preset_code or "")
        channel = entry.timeline_channel or "channel"
        return f"timeline:{channel}"

    def _rebuild_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()

        groups: dict[str, list[AppliedAnimation]] = defaultdict(list)
        for entry in self._filtered_entries():
            groups[entry.scene_attr_name].append(entry)

        for scene_attr_name, grouped_entries in sorted(groups.items(), key=lambda item: item[0]):
            total_duration = sum(max(0.0, float(item.duration_sec)) for item in grouped_entries)
            parent = QTreeWidgetItem(
                [
                    scene_attr_name,
                    f"{len(grouped_entries)} animations",
                    "",
                    "",
                    f"{total_duration:.2f}",
                    "",
                    "",
                    "",
                ]
            )
            parent.setFirstColumnSpanned(False)
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.tree.addTopLevelItem(parent)
            parent.setExpanded(scene_attr_name == self._selected_scene_name)

            for entry in grouped_entries:
                target_label = (
                    entry.secondary_scene_attr_name
                    if entry.secondary_scene_attr_name
                    else entry.scene_attr_name
                )
                child = QTreeWidgetItem(
                    [
                        entry.scene_attr_name,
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
                    child.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        ("preset", entry.animation_id),
                    )
                else:
                    child.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        (
                            "timeline",
                            entry.object_id,
                            entry.timeline_channel,
                            entry.timeline_later_keyframe_id,
                        ),
                    )
                parent.addChild(child)

        self.tree.blockSignals(False)
        self._update_remove_button_enabled()

    def _selected_payload(self) -> tuple | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if payload is None:
            return None
        if isinstance(payload, tuple):
            return payload
        return None

    def _update_remove_button_enabled(self) -> None:
        payload = self._selected_payload()
        self.remove_selected_button.setEnabled(payload is not None)

    def _emit_remove_selected(self) -> None:
        payload = self._selected_payload()
        if payload is None:
            return
        source = payload[0]
        if source == "preset" and len(payload) >= 2:
            self.remove_preset_requested.emit(str(payload[1]))
            return
        if source == "timeline" and len(payload) >= 4:
            object_id = str(payload[1])
            channel = str(payload[2])
            later_keyframe_id = str(payload[3])
            self.remove_timeline_segment_requested.emit(object_id, channel, later_keyframe_id)
