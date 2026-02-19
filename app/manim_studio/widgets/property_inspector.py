from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..models import ObjectRecord


class PropertyInspector(QWidget):
    apply_transform_requested = pyqtSignal(str, float, float, float, float, float)
    transform_preview_started = pyqtSignal(str)
    transform_preview_changed = pyqtSignal(str, float, float, float, float, float)
    transform_preview_committed = pyqtSignal(str, float, float, float, float, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)

        self._syncing_controls = False
        self._preview_active = False
        self._slider_specs: dict[str, tuple[float, float, int]] = {
            "x": (-14.0, 14.0, 100),
            "y": (-8.0, 8.0, 100),
            "scale": (0.05, 10.0, 100),
        }

        self.name_label = QLabel("Selected: none")
        layout.addWidget(self.name_label)

        transform_group = QGroupBox("Transform")
        form = QFormLayout(transform_group)

        self.x_slider = self._new_slider("x")
        self.x_input = self._new_spinbox()

        self.y_slider = self._new_slider("y")
        self.y_input = self._new_spinbox()

        self.scale_slider = self._new_slider("scale")
        self.scale_input = self._new_spinbox()
        self.scale_input.setValue(1.0)
        self.scale_input.setSingleStep(0.1)

        self.rotation_deg_input = self._new_spinbox()
        self.rotation_deg_input.setRange(-3600.0, 3600.0)
        self.rotation_deg_input.setSingleStep(5.0)

        self.opacity_input = self._new_spinbox()
        self.opacity_input.setRange(0.0, 1.0)
        self.opacity_input.setSingleStep(0.05)
        self.opacity_input.setValue(1.0)

        form.addRow("X", self._stacked_control(self.x_slider, self.x_input))
        form.addRow("Y", self._stacked_control(self.y_slider, self.y_input))
        form.addRow("Scale", self._stacked_control(self.scale_slider, self.scale_input))
        form.addRow("Rotation (deg)", self.rotation_deg_input)
        form.addRow("Opacity", self.opacity_input)

        layout.addWidget(transform_group)

        buttons_row = QHBoxLayout()
        self.apply_button = QPushButton("Apply")
        buttons_row.addWidget(self.apply_button)
        layout.addLayout(buttons_row)

        self._selected_scene_attr_name: str | None = None
        self.apply_button.clicked.connect(self._emit_apply)

        self.x_slider.sliderPressed.connect(lambda: self._on_slider_pressed("x"))
        self.y_slider.sliderPressed.connect(lambda: self._on_slider_pressed("y"))
        self.scale_slider.sliderPressed.connect(lambda: self._on_slider_pressed("scale"))

        self.x_slider.valueChanged.connect(lambda value: self._on_slider_value_changed("x", value))
        self.y_slider.valueChanged.connect(lambda value: self._on_slider_value_changed("y", value))
        self.scale_slider.valueChanged.connect(
            lambda value: self._on_slider_value_changed("scale", value)
        )

        self.x_slider.sliderReleased.connect(lambda: self._on_slider_released("x"))
        self.y_slider.sliderReleased.connect(lambda: self._on_slider_released("y"))
        self.scale_slider.sliderReleased.connect(lambda: self._on_slider_released("scale"))

        self.x_input.valueChanged.connect(lambda value: self._on_spinbox_value_changed("x", value))
        self.y_input.valueChanged.connect(lambda value: self._on_spinbox_value_changed("y", value))
        self.scale_input.valueChanged.connect(
            lambda value: self._on_spinbox_value_changed("scale", value)
        )

    def set_object(self, record: ObjectRecord | None) -> None:
        self._preview_active = False
        self._selected_scene_attr_name = None
        if record is None:
            self.name_label.setText("Selected: none")
            return

        props = record.props
        self._selected_scene_attr_name = record.scene_attr_name
        self.name_label.setText(f"Selected: {record.scene_attr_name} ({record.type_name})")
        self._syncing_controls = True
        try:
            x_value = float(props.get("x", 0.0))
            y_value = float(props.get("y", 0.0))
            scale_value = float(props.get("scale", 1.0))

            self.x_input.setValue(x_value)
            self.y_input.setValue(y_value)
            self.scale_input.setValue(scale_value)
            self.rotation_deg_input.setValue(float(props.get("rotation_deg", 0.0)))
            self.opacity_input.setValue(float(props.get("opacity", 1.0)))

            self.x_slider.setValue(self._value_to_slider("x", x_value))
            self.y_slider.setValue(self._value_to_slider("y", y_value))
            self.scale_slider.setValue(self._value_to_slider("scale", scale_value))
        finally:
            self._syncing_controls = False

    def _emit_apply(self) -> None:
        if self._selected_scene_attr_name is None:
            return
        self.apply_transform_requested.emit(
            self._selected_scene_attr_name,
            float(self.x_input.value()),
            float(self.y_input.value()),
            float(self.scale_input.value()),
            float(self.rotation_deg_input.value()),
            float(self.opacity_input.value()),
        )

    def _on_slider_pressed(self, _key: str) -> None:
        if self._selected_scene_attr_name is None:
            return
        if self._preview_active:
            return
        self._preview_active = True
        self.transform_preview_started.emit(self._selected_scene_attr_name)

    def _on_slider_value_changed(self, key: str, slider_value: int) -> None:
        if self._syncing_controls:
            return

        target_value = self._slider_to_value(key, slider_value)
        self._syncing_controls = True
        try:
            if key == "x":
                self.x_input.setValue(target_value)
            elif key == "y":
                self.y_input.setValue(target_value)
            elif key == "scale":
                self.scale_input.setValue(target_value)
        finally:
            self._syncing_controls = False

        if self._preview_active:
            self._emit_preview_changed()

    def _on_slider_released(self, _key: str) -> None:
        if self._selected_scene_attr_name is None or not self._preview_active:
            return
        self._emit_preview_changed()
        self.transform_preview_committed.emit(
            self._selected_scene_attr_name,
            float(self.x_input.value()),
            float(self.y_input.value()),
            float(self.scale_input.value()),
            float(self.rotation_deg_input.value()),
            float(self.opacity_input.value()),
        )
        self._preview_active = False

    def _on_spinbox_value_changed(self, key: str, value: float) -> None:
        if self._syncing_controls:
            return
        self._syncing_controls = True
        try:
            if key == "x":
                self.x_slider.setValue(self._value_to_slider("x", value))
            elif key == "y":
                self.y_slider.setValue(self._value_to_slider("y", value))
            elif key == "scale":
                self.scale_slider.setValue(self._value_to_slider("scale", value))
        finally:
            self._syncing_controls = False

    def _emit_preview_changed(self) -> None:
        if self._selected_scene_attr_name is None:
            return
        self.transform_preview_changed.emit(
            self._selected_scene_attr_name,
            float(self.x_input.value()),
            float(self.y_input.value()),
            float(self.scale_input.value()),
            float(self.rotation_deg_input.value()),
            float(self.opacity_input.value()),
        )

    def _new_slider(self, key: str) -> QSlider:
        minimum, maximum, precision = self._slider_specs[key]
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(int(round(minimum * precision)), int(round(maximum * precision)))
        slider.setSingleStep(1)
        slider.setPageStep(max(1, precision // 10))
        return slider

    def _stacked_control(self, slider: QSlider, spinbox: QDoubleSpinBox) -> QWidget:
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(4)
        container_layout.addWidget(slider)
        container_layout.addWidget(spinbox)
        return container

    def _slider_to_value(self, key: str, slider_value: int) -> float:
        _minimum, _maximum, precision = self._slider_specs[key]
        return float(slider_value) / float(precision)

    def _value_to_slider(self, key: str, value: float) -> int:
        minimum, maximum, precision = self._slider_specs[key]
        clamped = max(minimum, min(maximum, float(value)))
        return int(round(clamped * precision))

    def _new_spinbox(self) -> QDoubleSpinBox:
        spinbox = QDoubleSpinBox()
        spinbox.setRange(-1000000.0, 1000000.0)
        spinbox.setDecimals(6)
        spinbox.setSingleStep(0.1)
        return spinbox
