from __future__ import annotations

import math

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QColorDialog,
)

from ..models import Keyframe


class TimelinePanel(QWidget):
    add_keyframe_requested = pyqtSignal(str, float, str, object, str, float)
    update_keyframe_requested = pyqtSignal(str, float, str, object, str, float)
    remove_keyframe_requested = pyqtSignal(str)
    duplicate_keyframe_requested = pyqtSignal(str, float)
    play_timeline_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected_scene_attr_name: str | None = None
        self._selected_keyframe_id: str | None = None
        self._keyframes_by_id: dict[str, Keyframe] = {}
        self._current_props: dict[str, object] = {}
        layout = QVBoxLayout(self)

        self.selection_label = QLabel("Timeline target: none")
        layout.addWidget(self.selection_label)

        form_group = QGroupBox("Keyframe")
        form = QFormLayout(form_group)

        self.time_input = QDoubleSpinBox()
        self.time_input.setRange(0.0, 3600.0)
        self.time_input.setDecimals(3)
        self.time_input.setSingleStep(0.1)

        self.channel_input = QComboBox()
        self.channel_input.addItems(
            [
                "position",
                "x",
                "y",
                "scale",
                "rotation_deg",
                "opacity",
                "color",
                "stroke_width",
            ]
        )
        self.channel_input.currentTextChanged.connect(self._update_value_hint)

        self.value_input = QLineEdit()
        self.value_input.setPlaceholderText("0,0")
        self.pick_color_button = QPushButton("Pick")
        self.pick_color_button.clicked.connect(self._pick_color_value)

        self.easing_input = QComboBox()
        self.easing_input.addItems(
            [
                "linear",
                "smooth",
                "rush_into",
                "rush_from",
                "there_and_back",
                "ease_in_sine",
                "ease_out_sine",
                "ease_in_out_sine",
            ]
        )

        self.duration_input = QDoubleSpinBox()
        self.duration_input.setRange(0.01, 300.0)
        self.duration_input.setDecimals(3)
        self.duration_input.setSingleStep(0.1)
        self.duration_input.setValue(1.0)

        value_row = QHBoxLayout()
        value_row.addWidget(self.value_input, stretch=1)
        value_row.addWidget(self.pick_color_button)

        self.time_offset_input = QDoubleSpinBox()
        self.time_offset_input.setRange(-3600.0, 3600.0)
        self.time_offset_input.setDecimals(3)
        self.time_offset_input.setSingleStep(0.1)
        self.time_offset_input.setValue(0.5)

        form.addRow("Time (sec)", self.time_input)
        form.addRow("Channel", self.channel_input)
        form.addRow("Value", value_row)
        form.addRow("Easing", self.easing_input)
        form.addRow("Duration", self.duration_input)
        form.addRow("Duplicate +offset (sec)", self.time_offset_input)
        layout.addWidget(form_group)

        buttons = QHBoxLayout()
        self.add_keyframe_button = QPushButton("Add Keyframe")
        self.update_keyframe_button = QPushButton("Update Selected")
        self.remove_keyframe_button = QPushButton("Remove Selected")
        self.duplicate_keyframe_button = QPushButton("Duplicate Selected")
        self.load_current_button = QPushButton("Load Current Value")
        self.play_button = QPushButton("Play Timeline")
        buttons.addWidget(self.add_keyframe_button)
        buttons.addWidget(self.update_keyframe_button)
        buttons.addWidget(self.remove_keyframe_button)
        buttons.addWidget(self.duplicate_keyframe_button)
        buttons.addWidget(self.load_current_button)
        buttons.addWidget(self.play_button)
        layout.addLayout(buttons)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Id", "Time", "Channel", "Value", "Easing", "Duration"]
        )
        self.table.setColumnHidden(0, True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

        self.add_keyframe_button.clicked.connect(self._emit_add_keyframe)
        self.update_keyframe_button.clicked.connect(self._emit_update_keyframe)
        self.remove_keyframe_button.clicked.connect(self._emit_remove_keyframe)
        self.duplicate_keyframe_button.clicked.connect(self._emit_duplicate_keyframe)
        self.load_current_button.clicked.connect(self._load_value_from_current_state)
        self.play_button.clicked.connect(self.play_timeline_requested.emit)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)
        self._set_selected_keyframe_id(None)
        self._update_value_hint(self.channel_input.currentText())

    def set_selected_object(self, scene_attr_name: str | None) -> None:
        self._selected_scene_attr_name = scene_attr_name
        if scene_attr_name:
            self.selection_label.setText(f"Timeline target: {scene_attr_name}")
        else:
            self.selection_label.setText("Timeline target: none")
        self._set_selected_keyframe_id(None)

    def set_current_props(self, props: dict[str, object] | None) -> None:
        self._current_props = dict(props or {})

    def set_keyframes(self, keyframes: list[Keyframe]) -> None:
        self._keyframes_by_id = {keyframe.keyframe_id: keyframe for keyframe in keyframes}
        self.table.setRowCount(len(keyframes))
        for row, keyframe in enumerate(keyframes):
            self.table.setItem(row, 0, QTableWidgetItem(keyframe.keyframe_id))
            self.table.setItem(row, 1, QTableWidgetItem(f"{keyframe.time_sec:.3f}"))
            self.table.setItem(row, 2, QTableWidgetItem(keyframe.channel))
            self.table.setItem(row, 3, QTableWidgetItem(self._format_value_for_input(keyframe.channel, keyframe.value)))
            self.table.setItem(row, 4, QTableWidgetItem(keyframe.easing))
            self.table.setItem(row, 5, QTableWidgetItem(f"{keyframe.duration_sec:.3f}"))
        self._set_selected_keyframe_id(None)

    def _update_value_hint(self, channel: str) -> None:
        if channel == "position":
            self.value_input.setPlaceholderText("x,y")
        elif channel == "color":
            self.value_input.setPlaceholderText("r,g,b (0..1)")
        else:
            self.value_input.setPlaceholderText("numeric value")
        self.pick_color_button.setEnabled(channel == "color")

    def _format_value_for_input(self, channel: str, value: object) -> str:
        if channel == "position" and isinstance(value, dict):
            x = float(value.get("x", 0.0))
            y = float(value.get("y", 0.0))
            return f"{x:.6f},{y:.6f}"
        if channel == "color" and isinstance(value, dict):
            red = float(value.get("r", 1.0))
            green = float(value.get("g", 1.0))
            blue = float(value.get("b", 1.0))
            return f"{red:.6f},{green:.6f},{blue:.6f}"
        try:
            return f"{float(value):.6f}"
        except Exception:
            return str(value)

    def _pick_color_value(self) -> None:
        if self.channel_input.currentText() != "color":
            return
        initial_color = QColor(255, 255, 255)
        current_text = self.value_input.text().strip()
        if current_text.startswith("#"):
            candidate = QColor(current_text)
            if candidate.isValid():
                initial_color = candidate

        color = QColorDialog.getColor(
            initial_color,
            self,
            "Select Keyframe Color",
            QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if not color.isValid():
            return
        self.value_input.setText(
            f"{color.redF():.6f},{color.greenF():.6f},{color.blueF():.6f}"
        )

    def _set_selected_keyframe_id(self, keyframe_id: str | None) -> None:
        self._selected_keyframe_id = keyframe_id
        enabled = keyframe_id is not None
        self.update_keyframe_button.setEnabled(enabled)
        self.remove_keyframe_button.setEnabled(enabled)
        self.duplicate_keyframe_button.setEnabled(enabled)

    def _on_table_selection_changed(self) -> None:
        selected_row = self.table.currentRow()
        if selected_row < 0:
            self._set_selected_keyframe_id(None)
            return
        keyframe_id_item = self.table.item(selected_row, 0)
        if keyframe_id_item is None:
            self._set_selected_keyframe_id(None)
            return
        keyframe_id = keyframe_id_item.text()
        keyframe = self._keyframes_by_id.get(keyframe_id)
        if keyframe is None:
            self._set_selected_keyframe_id(None)
            return

        self._set_selected_keyframe_id(keyframe.keyframe_id)
        self.time_input.setValue(float(keyframe.time_sec))
        self.channel_input.setCurrentText(keyframe.channel)
        self.value_input.setText(self._format_value_for_input(keyframe.channel, keyframe.value))
        self.easing_input.setCurrentText(keyframe.easing)
        self.duration_input.setValue(float(keyframe.duration_sec))

    def _load_value_from_current_state(self) -> None:
        channel = self.channel_input.currentText()
        props = self._current_props
        if not props:
            QMessageBox.information(
                self,
                "Timeline",
                "Select an object in the scene tree to load its current value.",
            )
            return

        if channel == "position":
            x = float(props.get("x", 0.0))
            y = float(props.get("y", 0.0))
            self.value_input.setText(f"{x:.6f},{y:.6f}")
            return
        if channel == "x":
            self.value_input.setText(f"{float(props.get('x', 0.0)):.6f}")
            return
        if channel == "y":
            self.value_input.setText(f"{float(props.get('y', 0.0)):.6f}")
            return
        if channel == "scale":
            self.value_input.setText(f"{float(props.get('scale', 1.0)):.6f}")
            return
        if channel == "rotation_deg":
            rotation_deg = props.get("rotation_deg")
            if rotation_deg is None and "rotation_rad" in props:
                rotation_deg = float(props["rotation_rad"]) * (180.0 / math.pi)
            self.value_input.setText(f"{float(rotation_deg or 0.0):.6f}")
            return
        if channel == "opacity":
            self.value_input.setText(f"{float(props.get('opacity', 1.0)):.6f}")
            return
        if channel == "stroke_width":
            self.value_input.setText(f"{float(props.get('stroke_width', 1.0)):.6f}")
            return
        if channel == "color":
            color_payload = props.get("color")
            if isinstance(color_payload, dict):
                red = float(color_payload.get("r", 1.0))
                green = float(color_payload.get("g", 1.0))
                blue = float(color_payload.get("b", 1.0))
            else:
                red, green, blue = 1.0, 1.0, 1.0
            self.value_input.setText(f"{red:.6f},{green:.6f},{blue:.6f}")
            return

    def _parse_value(self, channel: str, raw_value: str) -> object:
        text = raw_value.strip()
        if channel == "position":
            if not text:
                return {"x": 0.0, "y": 0.0}
            parts = [part.strip() for part in text.split(",")]
            if len(parts) != 2:
                raise ValueError("Position value must have two components.")
            x_text, y_text = parts
            return {"x": float(x_text), "y": float(y_text)}
        if channel == "color":
            if not text:
                return {"r": 1.0, "g": 1.0, "b": 1.0}
            if text.startswith("#"):
                color = QColor(text)
                if not color.isValid():
                    raise ValueError("Invalid color value.")
                return {"r": color.redF(), "g": color.greenF(), "b": color.blueF()}
            parts = [part.strip() for part in text.split(",")]
            if len(parts) != 3:
                raise ValueError("Color value must have three components.")
            r_text, g_text, b_text = parts
            return {"r": float(r_text), "g": float(g_text), "b": float(b_text)}
        if not text:
            return 0.0
        return float(text)

    def _emit_add_keyframe(self) -> None:
        if self._selected_scene_attr_name is None:
            return
        channel = self.channel_input.currentText()
        try:
            value = self._parse_value(channel, self.value_input.text())
        except ValueError:
            return
        self.add_keyframe_requested.emit(
            self._selected_scene_attr_name,
            float(self.time_input.value()),
            channel,
            value,
            self.easing_input.currentText(),
            float(self.duration_input.value()),
        )

    def _emit_update_keyframe(self) -> None:
        if self._selected_keyframe_id is None:
            return
        channel = self.channel_input.currentText()
        try:
            value = self._parse_value(channel, self.value_input.text())
        except ValueError:
            return
        self.update_keyframe_requested.emit(
            self._selected_keyframe_id,
            float(self.time_input.value()),
            channel,
            value,
            self.easing_input.currentText(),
            float(self.duration_input.value()),
        )

    def _emit_remove_keyframe(self) -> None:
        if self._selected_keyframe_id is None:
            return
        self.remove_keyframe_requested.emit(self._selected_keyframe_id)

    def _emit_duplicate_keyframe(self) -> None:
        if self._selected_keyframe_id is None:
            return
        self.duplicate_keyframe_requested.emit(
            self._selected_keyframe_id,
            float(self.time_offset_input.value()),
        )
