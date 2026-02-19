from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QFileDialog, QLabel, QComboBox, QInputDialog, QMessageBox

from manim import (
    Scene,
    Circle,
    RegularPolygon,
    Line,
    MathTex,
    Text,
    Mobject,
    ImageMobject,
    DL,
    UR,
    VMobject,
)

import numpy as np

from .api import ManimStudioAPI
from .utils import qt_coords_to_manim_coords


class Preview(QLabel):
    object_selected = pyqtSignal(str)

    def __init__(
        self,
        window_size: tuple[int, int],
        mobject_picker_combobox: QComboBox,
        scene: Scene,
    ):
        super().__init__()
        self.saved_state = None
        self.setting_radius = None
        self.setting_line_start = None
        self.setting_line_end = None
        self.mobject_to_put = None
        self.setting_mathtex_size = None
        self.mathtex_string = None
        self.setting_text_size = None
        self.text_string = None
        self.pending_image_relative_path: str | None = None
        self.scene = scene
        self.mobject_picker_combobox = mobject_picker_combobox
        self.setMouseTracking(True)

        self.selected_object_name: str | None = None
        self.dragging_selected_object = False
        self.drag_offset = np.zeros(3)

        window_width, window_height = window_size
        max_width = window_width // 2
        max_height = window_height // 2
        pixel_width, pixel_height = scene.camera.pixel_width, scene.camera.pixel_height
        aspect_ratio = pixel_width / pixel_height

        if aspect_ratio > max_width / max_height:
            width = max_width
            height = int(max_width / aspect_ratio)
        else:
            width = int(max_height * aspect_ratio)
            height = max_height

        self.setFixedSize(width, height)

    def set_selected_object(self, scene_name: str | None) -> None:
        self.selected_object_name = scene_name

    def _to_unique_scene_name(self, raw_name: str, default_name: str) -> str:
        return ManimStudioAPI.make_safe_scene_attr_name(raw_name, default_name)

    def _select_object(self, scene_name: str) -> None:
        self.selected_object_name = scene_name
        self.object_selected.emit(scene_name)

    def _is_placement_mode(self) -> bool:
        return bool(
            self.mobject_to_put
            or self.setting_radius
            or self.setting_line_start
            or self.setting_line_end
            or self.setting_mathtex_size
            or self.setting_text_size
        )

    def _qt_event_to_frame_position(self, event: QMouseEvent) -> np.ndarray:
        # Mouse events on this label already provide local widget coordinates.
        qt_coords = event.position()
        frame_x, frame_y = qt_coords_to_manim_coords(
            self.scene,
            qt_coords.x(),
            qt_coords.y(),
            0,
            0,
            self.width(),
            self.height(),
        )
        return np.array([frame_x, frame_y, 0.0])

    def _pick_object_at(self, frame_pos: np.ndarray) -> str | None:
        candidates: list[tuple[float, str]] = []
        for record in reversed(ManimStudioAPI.object_registry.all()):
            mobject = getattr(self.scene, record.scene_attr_name, None)
            if not isinstance(mobject, Mobject):
                continue
            if getattr(mobject, "_studio_hidden", False):
                continue
            try:
                bbox = mobject.get_bounding_box()
                min_x = float(np.min(bbox[:, 0])) - 0.1
                max_x = float(np.max(bbox[:, 0])) + 0.1
                min_y = float(np.min(bbox[:, 1])) - 0.1
                max_y = float(np.max(bbox[:, 1])) + 0.1
                if min_x <= frame_pos[0] <= max_x and min_y <= frame_pos[1] <= max_y:
                    return record.scene_attr_name
            except Exception:
                center = mobject.get_center()
                distance = float(np.linalg.norm(center - frame_pos))
                candidates.append((distance, record.scene_attr_name))

        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1] if candidates[0][0] < 0.5 else None

    def _clear_temporary_preview_object(self, mobject: Mobject | None) -> None:
        if isinstance(mobject, Mobject):
            try:
                self.scene.remove(mobject)
            except Exception:
                pass
        self.saved_state = None

    def _show_preview_error(self, title: str, error: Exception) -> None:
        QMessageBox.critical(self, title, f"{error.__class__.__name__}: {error}")

    def reset_preview_state(self, *, clear_selection: bool = False) -> None:
        temporary_objects: list[Mobject] = []
        seen_object_ids: set[int] = set()

        for candidate in (
            self.setting_radius,
            self.setting_line_start,
            self.setting_line_end,
            self.setting_mathtex_size,
            self.setting_text_size,
            self.mobject_to_put,
        ):
            if not isinstance(candidate, Mobject):
                continue
            candidate_id = id(candidate)
            if candidate_id in seen_object_ids:
                continue
            seen_object_ids.add(candidate_id)
            temporary_objects.append(candidate)

        for mobject in temporary_objects:
            self._clear_temporary_preview_object(mobject)

        self.setting_radius = None
        self.setting_line_start = None
        self.setting_line_end = None
        self.setting_mathtex_size = None
        self.mathtex_string = None
        self.setting_text_size = None
        self.text_string = None
        self.mobject_to_put = None
        self.pending_image_relative_path = None
        self.dragging_selected_object = False
        self.drag_offset = np.zeros(3)
        self.saved_state = None
        if clear_selection:
            self.selected_object_name = None
        self.mobject_picker_combobox.setDisabled(False)

    def add_mobject(self, mobject: Mobject):
        if isinstance(mobject, Circle):
            self.setting_radius = mobject
            return
        if isinstance(mobject, RegularPolygon):
            number_of_sides = QInputDialog.getInt(
                self, "Set number of sides", "Enter the number of sides (default: 6)"
            )[0]
            number_of_sides = number_of_sides or 6
            side_length = QInputDialog.getDouble(
                self, "Set side length", "Enter the side length (default: 1)"
            )[0]
            side_length = side_length or 1
            # Using radius formula given the side length and number of sides.
            radius = side_length / (2 * np.sin(np.pi / number_of_sides))
            mobject = RegularPolygon(number_of_sides, radius=radius).move_to(mobject.get_center())
            name = QInputDialog.getText(
                self, "Set name", "Enter the mobject's name (default: reg_poly)"
            )[0]
            name = self._to_unique_scene_name(name, "reg_poly")
            self._clear_temporary_preview_object(mobject)
            ManimStudioAPI.scene.code = f"""
self.{name} = RegularPolygon({number_of_sides}, radius={radius}).move_to(RIGHT*{mobject.get_x()} + UP*{mobject.get_y()})
self.add(self.{name})
""".strip()
            ManimStudioAPI.object_registry.upsert(
                scene_attr_name=name,
                name=name,
                type_name="RegularPolygon",
                props={"x": mobject.get_x(), "y": mobject.get_y()},
            )
            self._select_object(name)
            self.mobject_picker_combobox.setDisabled(False)
            return
        if isinstance(mobject, Line):
            self.setting_line_start = mobject
            return
        if isinstance(mobject, MathTex):
            center = mobject.get_center()
            error = True
            while error:
                try:
                    text = QInputDialog.getText(self, "Set text", "Enter the text (default: x^2)")[0]
                    text = text or "x^2"
                    mobject.become(MathTex(text).move_to(center))
                except (ValueError, RuntimeError):
                    QMessageBox.critical(self, "Error", "Invalid LaTeX code, try again")
                else:
                    error = False
            QMessageBox.information(self, "Info", "LaTeX rendered successfully")
            self.setting_mathtex_size = mobject
            self.mathtex_string = text
            return
        if isinstance(mobject, Text):
            center = mobject.get_center()
            text = QInputDialog.getText(self, "Set text", "Enter the text (default: T)")[0]
            text = text or "T"
            try:
                mobject.become(Text(text).move_to(center))
            except Exception as error:
                self._show_preview_error("Text Error", error)
                return
            self.setting_text_size = mobject
            self.text_string = text
            return
        if isinstance(mobject, ImageMobject):
            name = QInputDialog.getText(self, "Set name", "Enter the image's name (default: image)")[0]
            name = self._to_unique_scene_name(name, "image")
            if self.pending_image_relative_path is None:
                QMessageBox.critical(self, "Error", "Image path not available.")
                self._clear_temporary_preview_object(mobject)
                self.mobject_picker_combobox.setDisabled(False)
                return
            absolute_path = ManimStudioAPI.assets_root / self.pending_image_relative_path
            self._clear_temporary_preview_object(mobject)
            ManimStudioAPI.scene.code = f"""
self.{name} = ImageMobject({repr(str(absolute_path))}).move_to(RIGHT*{mobject.get_x()} + UP*{mobject.get_y()})
self.add(self.{name})
""".strip()
            ManimStudioAPI.object_registry.upsert(
                scene_attr_name=name,
                name=name,
                type_name="ImageMobject",
                props={
                    "x": mobject.get_x(),
                    "y": mobject.get_y(),
                    "asset_relative_path": self.pending_image_relative_path,
                    "scale": 1.0,
                },
            )
            self._select_object(name)
            self.pending_image_relative_path = None
            self.mobject_picker_combobox.setDisabled(False)
            return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        try:
            super().mouseMoveEvent(event)
            frame_pos = self._qt_event_to_frame_position(event)

            if self.dragging_selected_object and self.selected_object_name:
                mobject = getattr(self.scene, self.selected_object_name, None)
                if isinstance(mobject, Mobject):
                    mobject.move_to(frame_pos + self.drag_offset)
                    ManimStudioAPI.update_registry_transform(
                        self.selected_object_name,
                        x=float(mobject.get_x()),
                        y=float(mobject.get_y()),
                    )
                return

            if not self._is_placement_mode():
                return

            if self.setting_radius:
                center = self.setting_radius.get_center()
                radius = np.linalg.norm(frame_pos - center)
                self.setting_radius.become(Circle(radius=radius).move_to(center))
                self.setting_radius.radius = radius
                return
            if self.setting_line_start:
                self.setting_line_start.put_start_and_end_on(frame_pos, self.setting_line_start.get_end())
                return
            if self.setting_line_end:
                self.setting_line_end.put_start_and_end_on(self.setting_line_end.get_start(), frame_pos)
                return
            if self.setting_mathtex_size:
                center = self.setting_mathtex_size.get_center()
                self.setting_mathtex_size.scale_to_fit_height(
                    2 * abs(frame_pos[1] - self.setting_mathtex_size.get_y())
                )
                self.setting_mathtex_size.move_to(center)
                return
            if self.setting_text_size:
                center = self.setting_text_size.get_center()
                self.setting_text_size.scale_to_fit_height(
                    2 * abs(frame_pos[1] - self.setting_text_size.get_y())
                )
                self.setting_text_size.move_to(center)
                return
            if isinstance(self.mobject_to_put, type):
                if self.mobject_to_put == Circle:
                    self.mobject_to_put = Circle()
                elif self.mobject_to_put == RegularPolygon:
                    self.mobject_to_put = RegularPolygon(6)
                elif self.mobject_to_put == Line:
                    self.mobject_to_put = Line(DL, UR)
                elif self.mobject_to_put == MathTex:
                    self.mobject_to_put = MathTex("x^2")
                elif self.mobject_to_put == Text:
                    self.mobject_to_put = Text("T")
                elif self.mobject_to_put == ImageMobject:
                    path, _ = QFileDialog.getOpenFileName(
                        self,
                        "Select image",
                        "",
                        "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
                    )
                    if not path:
                        self.mobject_to_put = None
                        self.mobject_picker_combobox.setDisabled(False)
                        return
                    destination, relative_path = ManimStudioAPI.asset_manager.import_image(Path(path))
                    self.pending_image_relative_path = str(relative_path)
                    self.mobject_to_put = ImageMobject(str(destination))
                self.scene.add(self.mobject_to_put)
            self.mobject_to_put.move_to(frame_pos)
        except Exception as error:
            self._show_preview_error("Preview Error", error)
            self.reset_preview_state(clear_selection=False)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        try:
            super().mousePressEvent(event)
            if self._is_placement_mode():
                return
            if event.button() != Qt.MouseButton.LeftButton:
                return

            frame_pos = self._qt_event_to_frame_position(event)
            selected_name = self._pick_object_at(frame_pos)
            if selected_name is None:
                return
            self.selected_object_name = selected_name
            self.object_selected.emit(selected_name)

            record = ManimStudioAPI.object_registry.get_by_scene_attr_name(selected_name)
            if record is None or record.locked:
                return
            mobject = getattr(self.scene, selected_name, None)
            if not isinstance(mobject, Mobject):
                return
            self.dragging_selected_object = True
            self.drag_offset = mobject.get_center() - frame_pos
        except Exception as error:
            self._show_preview_error("Preview Error", error)
            self.dragging_selected_object = False

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        try:
            super().mouseReleaseEvent(event)
            if self.dragging_selected_object and self.selected_object_name:
                self.dragging_selected_object = False
                mobject = getattr(self.scene, self.selected_object_name, None)
                if isinstance(mobject, Mobject):
                    x = float(mobject.get_x())
                    y = float(mobject.get_y())
                    ManimStudioAPI.update_registry_transform(self.selected_object_name, x=x, y=y)
                    ManimStudioAPI.scene.code = (
                        f"self.{self.selected_object_name}.move_to(RIGHT*{x} + UP*{y})"
                    )
                return

            if not self._is_placement_mode():
                return
            if self.setting_radius:
                circle = self.setting_radius
                self.setting_radius = None
                name = QInputDialog.getText(self, "Set name", "Enter the circle's name (default: circ)")[0]
                name = self._to_unique_scene_name(name, "circ")
                self._clear_temporary_preview_object(circle)
                ManimStudioAPI.scene.code = f"""
self.{name} = Circle(radius={circle.radius}).move_to(RIGHT*{circle.get_x()} + UP*{circle.get_y()})
self.add(self.{name})
""".strip()
                ManimStudioAPI.object_registry.upsert(
                    scene_attr_name=name,
                    name=name,
                    type_name="Circle",
                    props={"x": circle.get_x(), "y": circle.get_y(), "scale": 1.0},
                )
                self._select_object(name)
                self.mobject_picker_combobox.setDisabled(False)
                return
            if self.setting_line_start:
                self.setting_line_end = self.setting_line_start
                self.setting_line_start = None
                return
            if self.setting_line_end:
                line = self.setting_line_end
                self.setting_line_end = None
                name = QInputDialog.getText(self, "Set name", "Enter the line's name (default: line)")[0]
                name = self._to_unique_scene_name(name, "line")
                self._clear_temporary_preview_object(line)
                start_x, start_y, _ = line.get_start()
                end_x, end_y, _ = line.get_end()
                ManimStudioAPI.scene.code = f"""
self.{name} = Line(RIGHT*{start_x} + UP*{start_y}, RIGHT*{end_x} + UP*{end_y})
self.add(self.{name})
""".strip()
                ManimStudioAPI.object_registry.upsert(
                    scene_attr_name=name,
                    name=name,
                    type_name="Line",
                    props={
                        "x": float(line.get_x()),
                        "y": float(line.get_y()),
                        "start_x": float(start_x),
                        "start_y": float(start_y),
                        "end_x": float(end_x),
                        "end_y": float(end_y),
                    },
                )
                self._select_object(name)
                self.mobject_picker_combobox.setDisabled(False)
                return
            if self.setting_mathtex_size:
                mathtex = self.setting_mathtex_size
                self.setting_mathtex_size = None
                name = QInputDialog.getText(self, "Set name", "Enter the MathTex's name (default: math_tex)")[0]
                name = self._to_unique_scene_name(name, "math_tex")
                self._clear_temporary_preview_object(mathtex)
                ManimStudioAPI.scene.code = f"""
self.{name} = MathTex({repr(self.mathtex_string)}).scale_to_fit_height({mathtex.height}).move_to(RIGHT*{mathtex.get_x()} + UP*{mathtex.get_y()})
self.add(self.{name})
""".strip()
                ManimStudioAPI.object_registry.upsert(
                    scene_attr_name=name,
                    name=name,
                    type_name="MathTex",
                    props={
                        "x": mathtex.get_x(),
                        "y": mathtex.get_y(),
                        "scale": 1.0,
                        "text": self.mathtex_string,
                    },
                )
                self._select_object(name)
                self.mathtex_string = None
                self.mobject_picker_combobox.setDisabled(False)
                return
            if self.setting_text_size:
                text = self.setting_text_size
                self.setting_text_size = None
                name = QInputDialog.getText(self, "Set name", "Enter the Text's name (default: text)")[0]
                name = self._to_unique_scene_name(name, "text")
                self._clear_temporary_preview_object(text)
                ManimStudioAPI.scene.code = f"""
self.{name} = Text({repr(self.text_string)}).scale_to_fit_height({text.height}).move_to(RIGHT*{text.get_x()} + UP*{text.get_y()})
self.add(self.{name})
""".strip()
                ManimStudioAPI.object_registry.upsert(
                    scene_attr_name=name,
                    name=name,
                    type_name="Text",
                    props={"x": text.get_x(), "y": text.get_y(), "scale": 1.0, "text": self.text_string},
                )
                self._select_object(name)
                self.text_string = None
                self.mobject_picker_combobox.setDisabled(False)
                return
            mobject = self.mobject_to_put
            self.mobject_to_put = None
            if isinstance(mobject, VMobject):
                self.add_mobject(mobject)
                return
            if isinstance(mobject, ImageMobject):
                self.add_mobject(mobject)
                return
        except Exception as error:
            self._show_preview_error("Preview Error", error)
            self.reset_preview_state(clear_selection=False)
