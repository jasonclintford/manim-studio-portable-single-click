from __future__ import annotations

from copy import copy
from pathlib import Path
import re
from subprocess import run
import os
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import shutil

from PyQt6.QtCore import QEventLoop, QProcess, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QPixmap, QTextCursor
from PyQt6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QColorDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from manim import (
    BLACK,
    DEGREES,
    DL,
    UR,
    Camera,
    Circle,
    ImageMobject,
    Line,
    MathTex,
    Mobject,
    Scene,
    Text,
    VMobject,
    RegularPolygon,
    rgb_to_color,
    open_file,
)

from PIL import Image
from PIL.ImageQt import ImageQt

from .api import ManimStudioAPI
from .input_widgets.color_picker import ColorPicker
from .input_widgets.range_slider import RangeSlider
from .mobject_picker import MobjectPicker
from .preview import Preview
from .syntax_highlighting import PythonHighlighter
from .utils import make_camel_case
from .widgets import (
    AnimationBrowser,
    AnimationTimelinePanel,
    ObjectTreePanel,
    PropertyInspector,
    TimelinePanel,
)


FILE_CONTENT_TEMPLATE = """
from manim import *
from manim_studio import *
%s

class %s(%s):
    def construct(self):
        super().construct()
%s
        hold_on(self, locals())

    def setup_deepness(self):
        super().setup_deepness()
        self.deepness += 1
""".strip()


CONTENT_IF_IMPORTED = """
from manim_studio.utils import import_from_file

from pathlib import Path


module = import_from_file(Path(%s))
""".lstrip()


class Window(QMainWindow):
    """Primary studio window for live preview and code interactions."""

    request_image_update = pyqtSignal()
    _PERCENT_PATTERN = re.compile(r"(?<!\d)(\d{1,3})(?:\.\d+)?%")

    def __init__(self, window_size: tuple[int, int], scene: Scene):
        super().__init__(None)

        ManimStudioAPI.signals_wrapper.print_signal.connect(self.print_gui)
        ManimStudioAPI.signals_wrapper.show_error_signal.connect(self.show_error)
        ManimStudioAPI.signals_wrapper.close_window_signal.connect(self.close)

        self.setWindowTitle("Manim Studio")
        self.saved_file: str | None = None
        self.saved_scene_class_name: str | None = None
        self._last_preview_video: Path | None = None
        self.scene = scene
        self.selected_scene_name: str | None = None
        self._transform_preview_start_props: dict[str, dict[str, float]] = {}
        self._syncing_editor_text = False
        self.setMouseTracking(True)

        self.setCentralWidget(QWidget())
        layout = QHBoxLayout()
        self.centralWidget().setLayout(layout)

        left_layout = QVBoxLayout()
        right_layout = QVBoxLayout()
        layout.addLayout(left_layout)
        layout.addLayout(right_layout)

        self._build_menus()

        self.generate_python_file_button = QPushButton("Generate Python File")
        self.generate_python_file_button.clicked.connect(self.generate_python_file)
        right_layout.addWidget(self.generate_python_file_button)

        self.generate_video_file_button = QPushButton("Render Video File")
        self.generate_video_file_button.clicked.connect(self.render_video_file)
        right_layout.addWidget(self.generate_video_file_button)

        render_options_row = QHBoxLayout()
        render_options_row.addWidget(QLabel("W"))
        self.render_width_input = QSpinBox()
        self.render_width_input.setRange(320, 8192)
        self.render_width_input.setSingleStep(16)
        self.render_width_input.setValue(int(self.scene.camera.pixel_width))
        render_options_row.addWidget(self.render_width_input)

        render_options_row.addWidget(QLabel("H"))
        self.render_height_input = QSpinBox()
        self.render_height_input.setRange(180, 8192)
        self.render_height_input.setSingleStep(16)
        self.render_height_input.setValue(int(self.scene.camera.pixel_height))
        render_options_row.addWidget(self.render_height_input)

        render_options_row.addWidget(QLabel("FPS"))
        self.render_fps_input = QSpinBox()
        self.render_fps_input.setRange(1, 240)
        self.render_fps_input.setValue(int(self.scene.camera.frame_rate))
        render_options_row.addWidget(self.render_fps_input)

        render_options_row.addWidget(QLabel("Duration (s)"))
        self.render_duration_input = QDoubleSpinBox()
        self.render_duration_input.setRange(0.0, 36000.0)
        self.render_duration_input.setDecimals(2)
        self.render_duration_input.setSingleStep(0.5)
        self.render_duration_input.setSpecialValueText("Auto")
        self.render_duration_input.setValue(0.0)
        self.render_duration_input.setToolTip("0 = use scene length. Set >0 to force output duration.")
        render_options_row.addWidget(self.render_duration_input)
        right_layout.addLayout(render_options_row)

        self._default_background_rgba = self._read_scene_background_rgba()
        background_row = QHBoxLayout()
        self.background_color_button = QPushButton("Background Color")
        self.background_color_button.clicked.connect(self.choose_background_color)
        background_row.addWidget(self.background_color_button)
        self.reset_background_button = QPushButton("Reset Background")
        self.reset_background_button.clicked.connect(self.reset_background_color)
        background_row.addWidget(self.reset_background_button)
        self.background_swatch = QLabel()
        self.background_swatch.setFixedWidth(42)
        self.background_swatch.setAlignment(Qt.AlignmentFlag.AlignCenter)
        background_row.addWidget(self.background_swatch)
        right_layout.addLayout(background_row)
        self._update_background_swatch(*self._default_background_rgba)

        self.mobject_picker_combobox = QComboBox()
        self.setup_mobject_picker_combobox()
        right_layout.addWidget(self.mobject_picker_combobox)

        self.add_mobject_button = QPushButton("Add Mobject")
        self.add_mobject_button.setShortcut("Ctrl+A")
        self.add_mobject_button.clicked.connect(self.select_mobject)
        right_layout.addWidget(self.add_mobject_button)

        self.animation_picker_combobox = QComboBox()
        self.setup_animation_picker_combobox()
        right_layout.addWidget(self.animation_picker_combobox)

        self.animate_mobject_button = QPushButton("Animate Mobject")
        self.animate_mobject_button.setShortcut("Ctrl+Shift+A")
        self.animate_mobject_button.clicked.connect(self.animate_mobject)
        right_layout.addWidget(self.animate_mobject_button)

        self.right_tabs = QTabWidget()
        right_layout.addWidget(self.right_tabs, stretch=1)

        self.object_tree_panel = ObjectTreePanel()
        self.right_tabs.addTab(self.object_tree_panel, "Scene Objects")

        self.property_inspector = PropertyInspector()
        self.right_tabs.addTab(self.property_inspector, "Inspector")

        self.timeline_panel = TimelinePanel()
        self.right_tabs.addTab(self.timeline_panel, "Timeline")

        self.animation_timeline_panel = AnimationTimelinePanel()
        self.right_tabs.addTab(self.animation_timeline_panel, "Animations")

        self.animation_browser = AnimationBrowser()
        self.animation_browser.set_catalog(ManimStudioAPI.animation_catalog)
        self.right_tabs.addTab(self.animation_browser, "Effects")

        input_widgets_tab = QWidget()
        input_widgets_tab_layout = QVBoxLayout(input_widgets_tab)
        self.input_widgets_zone = QScrollArea()
        self.input_widgets_zone.setWidgetResizable(True)
        self.input_widgets_zone.setWidget(QWidget())
        self.input_widgets_zone.widget().setLayout(QVBoxLayout())
        input_widgets_tab_layout.addWidget(self.input_widgets_zone)
        self.right_tabs.addTab(input_widgets_tab, "Input Widgets")

        self.label = Preview(window_size, self.mobject_picker_combobox, scene)
        left_layout.addWidget(self.label)

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Write your code here")
        self.highlighter = PythonHighlighter(self.editor.document())
        self.editor.setFixedHeight(window_size[1] // 2 - 200)
        self.editor.setFixedWidth(window_size[0] // 2)
        self.editor.setContentsMargins(0, 0, 0, 0)
        self.editor.setStyleSheet("background-color: rgb(46, 46, 46);")
        left_layout.addWidget(self.editor)

        self.request_image_update.connect(self._update_image_safe)

        old_update_to_time = copy(scene.update_to_time)

        def update_to_time(time_value: float) -> None:
            old_update_to_time(time_value)
            self.request_image_update.emit()

        scene.update_to_time = update_to_time

        action_buttons_row = QHBoxLayout()
        self.execute_button = QPushButton("Execute")
        self.execute_button.clicked.connect(lambda: self.execute(self.editor.toPlainText()))
        self.execute_button.setShortcut("Ctrl+Return")
        action_buttons_row.addWidget(self.execute_button)

        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(self.preview_current_code)
        self.preview_button.setShortcut("Ctrl+Shift+Return")
        action_buttons_row.addWidget(self.preview_button)

        self.undo_button = QPushButton("Undo")
        self.undo_button.clicked.connect(self._undo_and_refresh)
        self.undo_button.setShortcut("Ctrl+Z")
        action_buttons_row.addWidget(self.undo_button)

        self.redo_button = QPushButton("Redo")
        self.redo_button.clicked.connect(self._redo_and_refresh)
        self.redo_button.setShortcut("Ctrl+Y")
        action_buttons_row.addWidget(self.redo_button)

        self.reset_button = QPushButton("Reset")
        self.reset_button.clicked.connect(self.reset_scene_state)
        self.reset_button.setShortcut("Ctrl+Shift+R")
        action_buttons_row.addWidget(self.reset_button)

        self.reset_preview_button = QPushButton("Reset Preview")
        self.reset_preview_button.clicked.connect(self.reset_preview_state)
        self.reset_preview_button.setShortcut("Ctrl+Alt+R")
        action_buttons_row.addWidget(self.reset_preview_button)
        left_layout.addLayout(action_buttons_row)

        plugins_menu = QMenu("Plugins", self)
        for name, module in ManimStudioAPI.plugins.items():
            plugin_menu = QAction(name, self)
            plugin_menu.triggered.connect(
                lambda _checked=False, plugin_name=name: ManimStudioAPI.run_plugin(plugin_name)
            )
            if hasattr(module, "init_widgets"):
                module.init_widgets(self)
            plugins_menu.addAction(plugin_menu)
        self.menuBar().addMenu(plugins_menu)

        self._wire_editor_signals()
        self.refresh_scene_panels()

    def _build_menus(self) -> None:
        edit_menu = QMenu("Edit", self)
        undo_action = QAction("Undo", self)
        undo_action.triggered.connect(self._undo_and_refresh)
        undo_action.setShortcut("Ctrl+Z")
        edit_menu.addAction(undo_action)

        redo_action = QAction("Redo", self)
        redo_action.triggered.connect(self._redo_and_refresh)
        redo_action.setShortcut("Ctrl+Y")
        edit_menu.addAction(redo_action)

        set_fill_color_action = QAction("Set Fill Color", self)
        set_fill_color_action.triggered.connect(self.set_fill_color)
        edit_menu.addAction(set_fill_color_action)

        set_stroke_color_action = QAction("Set Stroke Color", self)
        set_stroke_color_action.triggered.connect(self.set_stroke_color)
        edit_menu.addAction(set_stroke_color_action)

        set_stroke_width_action = QAction("Set Stroke Width", self)
        set_stroke_width_action.triggered.connect(self.set_stroke_width)
        edit_menu.addAction(set_stroke_width_action)
        self.menuBar().addMenu(edit_menu)

        input_widgets_menu = QMenu("Input Widgets", self)
        add_range_slider_action = QAction("Add Range Slider", self)
        add_range_slider_action.triggered.connect(self.add_range_slider)
        input_widgets_menu.addAction(add_range_slider_action)

        add_color_picker_action = QAction("Add Color Picker", self)
        add_color_picker_action.triggered.connect(self.add_color_picker)
        input_widgets_menu.addAction(add_color_picker_action)

        self.menuBar().addMenu(input_widgets_menu)
        self.menuBar().setNativeMenuBar(False)

    def _wire_editor_signals(self) -> None:
        ManimStudioAPI.signals_wrapper.scene_changed_signal.connect(self.on_scene_changed)
        self.label.object_selected.connect(self.on_object_selected)

        self.object_tree_panel.object_selected.connect(self.on_object_selected)
        self.object_tree_panel.delete_requested.connect(self.delete_object)
        self.object_tree_panel.rename_requested.connect(self.rename_object)
        self.object_tree_panel.visibility_toggled.connect(self.toggle_object_visibility)
        self.object_tree_panel.lock_toggled.connect(self.toggle_object_lock)
        self.object_tree_panel.layer_move_requested.connect(self.change_object_layer)
        self.object_tree_panel.remove_preset_animation_requested.connect(
            self.remove_preset_animation
        )
        self.object_tree_panel.remove_timeline_segment_requested.connect(
            self.remove_timeline_segment
        )

        self.property_inspector.apply_transform_requested.connect(self.apply_transform)
        self.property_inspector.transform_preview_started.connect(self.begin_transform_preview)
        self.property_inspector.transform_preview_changed.connect(self.update_transform_preview)
        self.property_inspector.transform_preview_committed.connect(self.commit_transform_preview)

        self.timeline_panel.add_keyframe_requested.connect(self.add_timeline_keyframe)
        self.timeline_panel.update_keyframe_requested.connect(self.update_timeline_keyframe)
        self.timeline_panel.remove_keyframe_requested.connect(self.remove_timeline_keyframe)
        self.timeline_panel.duplicate_keyframe_requested.connect(self.duplicate_timeline_keyframe)
        self.timeline_panel.play_timeline_requested.connect(self.play_timeline)

        self.animation_timeline_panel.remove_preset_requested.connect(self.remove_preset_animation)
        self.animation_timeline_panel.remove_timeline_segment_requested.connect(
            self.remove_timeline_segment
        )

        self.animation_browser.apply_animation_requested.connect(self.apply_animation_from_browser)

    def on_scene_changed(self) -> None:
        self.refresh_scene_panels(self.selected_scene_name)

    def _expected_editor_generated_code(self) -> str:
        generated_code = ManimStudioAPI.build_display_script()
        pending_code = str(getattr(self.scene, "code", "") or "").strip()
        if pending_code and (
            not ManimStudioAPI.codes or ManimStudioAPI.codes[-1].strip() != pending_code
        ):
            if generated_code.strip():
                generated_code = generated_code.rstrip() + "\n\n# Pending command\n" + pending_code
            else:
                generated_code = pending_code
        return generated_code

    def _refresh_editor_generated_code(self) -> None:
        generated_code = self._expected_editor_generated_code()
        if self.editor.toPlainText() == generated_code:
            return
        self._syncing_editor_text = True
        try:
            self.editor.setPlainText(generated_code)
            cursor = self.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.editor.setTextCursor(cursor)
        finally:
            self._syncing_editor_text = False

    def _editor_contains_custom_code(self) -> bool:
        current_code = self.editor.toPlainText().strip()
        if not current_code:
            return False
        generated_code = self._expected_editor_generated_code().strip()
        return current_code != generated_code

    def preview_current_code(self) -> None:
        if self._editor_contains_custom_code():
            self.execute(self.editor.toPlainText())
            return
        full_code = ManimStudioAPI.build_full_preview_code().strip()
        if not full_code:
            self.refresh_scene_panels(self.selected_scene_name)
            QMessageBox.information(
                self,
                "Preview",
                "No scene or animation commands were found to preview.",
            )
            return
        self._render_preview_video(full_code)

    def reset_preview_state(self) -> None:
        self.label.reset_preview_state(clear_selection=False)
        self.request_image_update.emit()

    def reset_scene_state(self) -> None:
        confirm = QMessageBox.question(
            self,
            "Reset Scene",
            "Reset scene objects, timeline, and undo/redo history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        removable_names: list[str] = [
            name
            for name, value in list(self.scene.__dict__.items())
            if isinstance(value, Mobject)
        ]
        for name in removable_names:
            mobject = getattr(self.scene, name, None)
            if isinstance(mobject, Mobject):
                try:
                    self.scene.remove(mobject)
                except Exception:
                    pass
            if hasattr(self.scene, name):
                delattr(self.scene, name)

        ManimStudioAPI.object_registry.clear()
        ManimStudioAPI.timeline_model.clear()
        ManimStudioAPI.animation_queue.clear()
        ManimStudioAPI.undo_stack.clear()
        ManimStudioAPI.redo_stack.clear()
        ManimStudioAPI.codes.clear()
        self._transform_preview_start_props.clear()
        self.selected_scene_name = None
        self.scene.code = None
        self.refresh_scene_panels()
        QMessageBox.information(self, "Reset Complete", "Scene state has been reset.")

    def execute(self, code: str) -> None:
        setattr(self.scene, "code", code)
        QTimer.singleShot(50, self.refresh_scene_panels)

    def print_gui(self, text: str) -> None:
        QMessageBox.information(self, "Manim Studio - Print GUI", text)

    def _undo_and_refresh(self) -> None:
        ManimStudioAPI.undo()
        self.refresh_scene_panels(self.selected_scene_name)

    def _redo_and_refresh(self) -> None:
        ManimStudioAPI.redo()
        self.refresh_scene_panels(self.selected_scene_name)

    def _ordered_scene_names_for_layers(self) -> list[str]:
        ordered: list[str] = []
        for record in ManimStudioAPI.object_registry.all():
            mobject = getattr(self.scene, record.scene_attr_name, None)
            if isinstance(mobject, Mobject):
                ordered.append(record.scene_attr_name)
        return ordered

    def _apply_layer_order(self, ordered_scene_names: list[str]) -> None:
        if not ordered_scene_names:
            return

        code_lines: list[str] = []
        for z_index, scene_attr_name in enumerate(ordered_scene_names):
            mobject = getattr(self.scene, scene_attr_name, None)
            if not isinstance(mobject, Mobject):
                continue
            try:
                mobject.set_z_index(z_index)
            except Exception:
                pass
            try:
                ManimStudioAPI.object_registry.set_z_index(scene_attr_name, z_index)
            except Exception:
                pass
            code_lines.append(f"self.{scene_attr_name}.set_z_index({z_index})")

        if code_lines:
            self.scene.code = "\n".join(code_lines)

    def change_object_layer(self, scene_attr_name: str, mode: str) -> None:
        ordered_scene_names = self._ordered_scene_names_for_layers()
        if scene_attr_name not in ordered_scene_names or len(ordered_scene_names) < 2:
            return

        index = ordered_scene_names.index(scene_attr_name)
        if mode == "to_front":
            if index == len(ordered_scene_names) - 1:
                return
            ordered_scene_names.pop(index)
            ordered_scene_names.append(scene_attr_name)
        elif mode == "to_back":
            if index == 0:
                return
            ordered_scene_names.pop(index)
            ordered_scene_names.insert(0, scene_attr_name)
        elif mode == "up":
            if index >= len(ordered_scene_names) - 1:
                return
            ordered_scene_names[index], ordered_scene_names[index + 1] = (
                ordered_scene_names[index + 1],
                ordered_scene_names[index],
            )
        elif mode == "down":
            if index <= 0:
                return
            ordered_scene_names[index], ordered_scene_names[index - 1] = (
                ordered_scene_names[index - 1],
                ordered_scene_names[index],
            )
        else:
            return

        self._apply_layer_order(ordered_scene_names)
        self.refresh_scene_panels(scene_attr_name)

    def refresh_scene_panels(self, selected_scene_name: str | None = None) -> None:
        ManimStudioAPI.sync_registry_from_scene()
        records = ManimStudioAPI.object_registry.all()
        record_names = {record.scene_attr_name for record in records}
        for scene_name in list(self._transform_preview_start_props):
            if scene_name not in record_names:
                self._transform_preview_start_props.pop(scene_name, None)

        if selected_scene_name is None:
            selected_scene_name = self.selected_scene_name
        if selected_scene_name is None and records:
            selected_scene_name = records[0].scene_attr_name
        self.selected_scene_name = selected_scene_name

        self.object_tree_panel.refresh(records, selected_scene_name=selected_scene_name)
        applied_animations = ManimStudioAPI.list_applied_animations()
        self.object_tree_panel.refresh_animations(
            applied_animations,
            selected_scene_name=selected_scene_name,
        )
        self.label.set_selected_object(selected_scene_name)

        selected_record = None
        if selected_scene_name:
            selected_record = ManimStudioAPI.object_registry.get_by_scene_attr_name(selected_scene_name)
        self.property_inspector.set_object(selected_record)
        self.timeline_panel.set_selected_object(selected_scene_name)

        if selected_record is None:
            self.timeline_panel.set_current_props(None)
            self.timeline_panel.set_keyframes([])
        else:
            self.timeline_panel.set_current_props(selected_record.props)
            self.timeline_panel.set_keyframes(
                ManimStudioAPI.timeline_model.list_keyframes(selected_record.object_id)
            )

        selected_duration_sec = (
            ManimStudioAPI.estimate_object_compounded_duration(selected_scene_name)
            if selected_scene_name
            else 0.0
        )
        scene_duration_sec = ManimStudioAPI.estimate_scene_animation_duration()
        self.animation_timeline_panel.refresh(
            applied_animations,
            selected_scene_name=selected_scene_name,
            selected_duration_sec=selected_duration_sec,
            scene_duration_sec=scene_duration_sec,
        )
        self._refresh_editor_generated_code()

    def on_object_selected(self, scene_name: str) -> None:
        self.selected_scene_name = scene_name
        self.refresh_scene_panels(scene_name)

    def add_range_slider(self) -> None:
        variable_name, ok = QInputDialog.getText(
            self, "Variable Name", "Enter the name of the variable"
        )
        if not ok:
            return

        minimum, ok = QInputDialog.getDouble(
            self,
            "Minimum Value",
            "Enter the minimum value",
            0.0,
            -1000000.0,
            1000000.0,
            6,
        )
        if not ok:
            return

        maximum, ok = QInputDialog.getDouble(
            self,
            "Maximum Value",
            "Enter the maximum value",
            100.0,
            -1000000.0,
            1000000.0,
            6,
        )
        if not ok:
            return

        step, ok = QInputDialog.getDouble(
            self,
            "Step",
            "Enter the step",
            1.0,
            -1000000.0,
            1000000.0,
            6,
        )
        if not ok:
            return

        value, ok = QInputDialog.getDouble(
            self,
            "Value",
            "Enter the value",
            0.0,
            -1000000.0,
            1000000.0,
            6,
        )
        if not ok:
            return

        range_slider = RangeSlider(variable_name, value, minimum, maximum, step, self.width())
        self.input_widgets_zone.widget().layout().addWidget(range_slider)

    def add_color_picker(self) -> None:
        variable_name, ok = QInputDialog.getText(
            self, "Variable Name", "Enter the name of the variable"
        )
        if not ok:
            return

        color_picker = ColorPicker(variable_name, self.width())
        self.input_widgets_zone.widget().layout().addWidget(color_picker)

    def set_fill_color(self) -> None:
        mobject_picker = MobjectPicker(self.width(), self.scene.camera, VMobject)
        selected_mobject = mobject_picker.wait_for_selection()
        if selected_mobject is None:
            return

        name, selected_mobject = selected_mobject

        color = selected_mobject.get_fill_color()
        (r, g, b), alpha = color.to_rgb(), selected_mobject.get_fill_opacity()
        initial_color = int(r * 255), int(g * 255), int(b * 255), int(alpha * 255)

        fill_color = QColorDialog.getColor(
            QColor(*initial_color),
            self,
            "Select Fill Color",
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if not fill_color.isValid():
            return

        r, g, b, alpha = fill_color.getRgbF()
        self.scene.code = f"self.{name}.set_fill(rgb_to_color(({r}, {g}, {b})), {alpha})"
        ManimStudioAPI.update_registry_transform(name, opacity=float(alpha))
        self.refresh_scene_panels(name)
        QMessageBox.information(self, "Fill Color Set", "The fill color has been set")

    def set_stroke_color(self) -> None:
        mobject_picker = MobjectPicker(self.width(), self.scene.camera, VMobject)
        selected_mobject = mobject_picker.wait_for_selection()
        if selected_mobject is None:
            return

        name, selected_mobject = selected_mobject

        color = selected_mobject.get_stroke_color()
        (r, g, b), alpha = color.to_rgb(), selected_mobject.get_stroke_opacity()
        initial_color = int(r * 255), int(g * 255), int(b * 255), int(alpha * 255)

        stroke_color = QColorDialog.getColor(
            QColor(*initial_color),
            self,
            "Select Stroke Color",
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if not stroke_color.isValid():
            return

        r, g, b, alpha = stroke_color.getRgbF()
        self.scene.code = f"self.{name}.set_stroke(rgb_to_color(({r}, {g}, {b})), opacity={alpha})"
        ManimStudioAPI.update_registry_transform(name, opacity=float(alpha))
        self.refresh_scene_panels(name)
        QMessageBox.information(self, "Stroke Color Set", "The stroke color has been set")

    def set_stroke_width(self) -> None:
        mobject_picker = MobjectPicker(self.width(), self.scene.camera, VMobject)
        selected_mobject = mobject_picker.wait_for_selection()
        if selected_mobject is None:
            return

        name, selected_mobject = selected_mobject
        stroke_width, ok = QInputDialog.getDouble(
            self,
            "Set Stroke Width",
            "Enter the stroke width",
            selected_mobject.get_stroke_width(),
            0,
            100,
            1,
        )
        if not ok:
            return

        self.scene.code = f"self.{name}.set_stroke(width={stroke_width})"
        self.refresh_scene_panels(name)
        QMessageBox.information(self, "Stroke Width Set", "The stroke width has been set")

    def _read_scene_background_rgba(self) -> tuple[float, float, float, float]:
        red, green, blue = 0.0, 0.0, 0.0
        opacity = 1.0
        color = getattr(self.scene.camera, "background_color", None)
        if color is not None:
            try:
                red, green, blue = color.to_rgb()
            except Exception:
                pass
        try:
            opacity = float(getattr(self.scene.camera, "background_opacity", 1.0))
        except Exception:
            opacity = 1.0
        return float(red), float(green), float(blue), float(opacity)

    def _update_background_swatch(
        self,
        red: float,
        green: float,
        blue: float,
        opacity: float,
    ) -> None:
        self.background_swatch.setStyleSheet(
            "border: 1px solid #505050; border-radius: 3px; "
            f"background-color: rgba({int(red * 255)}, {int(green * 255)}, {int(blue * 255)}, {int(opacity * 255)});"
        )
        self.background_swatch.setText(f"{int(opacity * 100)}%")

    def _apply_background_rgba(
        self,
        red: float,
        green: float,
        blue: float,
        opacity: float,
        *,
        persist_code: bool = True,
    ) -> None:
        red = max(0.0, min(1.0, float(red)))
        green = max(0.0, min(1.0, float(green)))
        blue = max(0.0, min(1.0, float(blue)))
        opacity = max(0.0, min(1.0, float(opacity)))

        color = rgb_to_color((red, green, blue))
        cameras = [
            getattr(self.scene, "camera", None),
            getattr(getattr(self.scene, "renderer", None), "camera", None),
        ]
        for camera in cameras:
            if camera is None:
                continue
            try:
                camera.background_color = color
            except Exception:
                pass
            try:
                camera.background_opacity = opacity
            except Exception:
                pass

        self._update_background_swatch(red, green, blue, opacity)
        if persist_code:
            self.scene.code = (
                f"self.camera.background_color = rgb_to_color(({red}, {green}, {blue}))\n"
                f"self.camera.background_opacity = {opacity}"
            )
        self.request_image_update.emit()

    def choose_background_color(self) -> None:
        current_red, current_green, current_blue, current_opacity = self._read_scene_background_rgba()
        initial = QColor(
            int(current_red * 255),
            int(current_green * 255),
            int(current_blue * 255),
            int(current_opacity * 255),
        )
        color = QColorDialog.getColor(
            initial,
            self,
            "Select Background Color",
            QColorDialog.ColorDialogOption.ShowAlphaChannel
            | QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if not color.isValid():
            return
        red, green, blue, opacity = color.getRgbF()
        self._apply_background_rgba(red, green, blue, opacity, persist_code=True)

    def reset_background_color(self) -> None:
        self._apply_background_rgba(*self._default_background_rgba, persist_code=True)

    def select_mobject(self) -> None:
        self.label.mobject_to_put = ManimStudioAPI.supported_mobjects[
            self.mobject_picker_combobox.currentText()
        ]
        self.mobject_picker_combobox.setDisabled(True)
        self.right_tabs.setCurrentIndex(0)

    def setup_mobject_picker_combobox(self) -> None:
        self.mobject_picker_combobox.clear()
        for mobject in ManimStudioAPI.supported_mobjects:
            camera = Camera(
                pixel_width=1000,
                pixel_height=1000,
                frame_width=2.25,
                frame_height=2.25,
                background_opacity=0,
            )
            if mobject == "Circle":
                icon = QIcon(QPixmap.fromImage(ImageQt(Circle(stroke_width=16).get_image(camera))))
            elif mobject == "Regular Polygon":
                icon = QIcon(
                    QPixmap.fromImage(ImageQt(RegularPolygon(6, stroke_width=16).get_image(camera)))
                )
            elif mobject == "Line":
                icon = QIcon(
                    QPixmap.fromImage(
                        ImageQt(Line(DL, UR, stroke_width=16, color=BLACK).get_image(camera))
                    )
                )
            elif mobject == "MathTex":
                icon = QIcon(
                    QPixmap.fromImage(
                        ImageQt(MathTex("x^2", color=BLACK).scale_to_fit_width(2).get_image(camera))
                    )
                )
            elif mobject == "Image":
                icon = QIcon(
                    QPixmap.fromImage(ImageQt(Text("Img", color=BLACK).scale_to_fit_width(2).get_image(camera)))
                )
            else:
                icon = QIcon(
                    QPixmap.fromImage(ImageQt(Text("T", color=BLACK).scale_to_fit_width(2).get_image(camera)))
                )

            self.mobject_picker_combobox.addItem(icon, mobject)

    def setup_animation_picker_combobox(self) -> None:
        self.animation_picker_combobox.clear()
        for animation in sorted(ManimStudioAPI.supported_animations):
            self.animation_picker_combobox.addItem(animation)

    def animate_mobject(self) -> None:
        self.apply_animation(self.animation_picker_combobox.currentText(), 1.0)

    def apply_animation_from_browser(self, animation_label: str, duration: float) -> None:
        self.apply_animation(animation_label, duration)

    def apply_animation(self, animation_label: str, run_time: float) -> None:
        if not animation_label:
            return
        if animation_label not in ManimStudioAPI.supported_animations:
            QMessageBox.critical(self, "Error", f"Unknown animation '{animation_label}'")
            return

        target_name = self.selected_scene_name
        if not target_name:
            mobject_picker = MobjectPicker(self.width(), self.scene.camera, Mobject)
            selected_mobject = mobject_picker.wait_for_selection()
            if selected_mobject is None:
                return
            target_name = selected_mobject[0]

        animation = ManimStudioAPI.supported_animations[animation_label]
        requires_second_target = animation_label in ManimStudioAPI.two_object_animation_labels

        if not requires_second_target:
            code = f"self.play({animation.__name__}(self.{target_name}), run_time={float(run_time)})"
            if not ManimStudioAPI.register_preset_animation(
                scene_attr_name=target_name,
                animation_label=animation_label,
                duration_sec=float(run_time),
                code=code,
            ):
                return
            self.refresh_scene_panels(target_name)
            QMessageBox.information(
                self,
                "Animation Added",
                "Animation added. Use the Animations tab to inspect or remove entries.",
            )
            return

        mobject_picker_2 = MobjectPicker(self.width(), self.scene.camera, Mobject)
        selected_mobject_2 = mobject_picker_2.wait_for_selection()
        if selected_mobject_2 is None:
            return

        name_2, _selected_mobject_2 = selected_mobject_2
        code = (
            f"self.play({animation.__name__}(self.{target_name}, self.{name_2}), "
            f"run_time={float(run_time)})"
        )
        if not ManimStudioAPI.register_preset_animation(
            scene_attr_name=target_name,
            animation_label=animation_label,
            duration_sec=float(run_time),
            code=code,
            secondary_scene_attr_name=name_2,
        ):
            return
        self.refresh_scene_panels(target_name)
        QMessageBox.information(self, "Animation Added", "Animation added")

    def begin_transform_preview(self, scene_attr_name: str) -> None:
        if scene_attr_name in self._transform_preview_start_props:
            return
        record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None or record.locked:
            return
        self._transform_preview_start_props[scene_attr_name] = {
            "x": float(record.props.get("x", 0.0)),
            "y": float(record.props.get("y", 0.0)),
            "scale": float(record.props.get("scale", 1.0)),
            "rotation_deg": float(record.props.get("rotation_deg", 0.0)),
            "opacity": float(record.props.get("opacity", 1.0)),
        }

    def _apply_transform_preview_internal(
        self,
        scene_attr_name: str,
        x: float,
        y: float,
        scale: float,
        rotation_deg: float,
        opacity: float,
        *,
        emit_update: bool,
    ) -> bool:
        record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None or record.locked:
            return False
        mobject = getattr(self.scene, scene_attr_name, None)
        if not isinstance(mobject, Mobject):
            return False

        current_scale = float(record.props.get("scale", 1.0))
        current_rotation = float(record.props.get("rotation_deg", 0.0))
        scale_ratio = scale if abs(current_scale) < 1e-9 else scale / current_scale
        rotation_delta = rotation_deg - current_rotation

        try:
            mobject.move_to(RIGHT * float(x) + UP * float(y))
            if abs(scale_ratio - 1.0) > 1e-9:
                mobject.scale(scale_ratio)
            if abs(rotation_delta) > 1e-9:
                mobject.rotate(rotation_delta * DEGREES)
            mobject.set_opacity(float(opacity))
        except Exception as error:
            self.show_error(error)
            return False

        ManimStudioAPI.update_registry_transform(
            scene_attr_name,
            x=float(x),
            y=float(y),
            scale=float(scale),
            rotation_deg=float(rotation_deg),
            opacity=float(opacity),
        )
        if emit_update:
            self.request_image_update.emit()
        return True

    def update_transform_preview(
        self,
        scene_attr_name: str,
        x: float,
        y: float,
        scale: float,
        rotation_deg: float,
        opacity: float,
    ) -> None:
        if scene_attr_name not in self._transform_preview_start_props:
            self.begin_transform_preview(scene_attr_name)
        self._apply_transform_preview_internal(
            scene_attr_name,
            x=x,
            y=y,
            scale=scale,
            rotation_deg=rotation_deg,
            opacity=opacity,
            emit_update=True,
        )

    @staticmethod
    def _values_close(left: float, right: float, *, tolerance: float = 1e-6) -> bool:
        return abs(float(left) - float(right)) <= tolerance

    def commit_transform_preview(
        self,
        scene_attr_name: str,
        x: float,
        y: float,
        scale: float,
        rotation_deg: float,
        opacity: float,
    ) -> None:
        start_props = self._transform_preview_start_props.pop(scene_attr_name, None)
        if start_props is None:
            self.apply_transform(
                scene_attr_name=scene_attr_name,
                x=x,
                y=y,
                scale=scale,
                rotation_deg=rotation_deg,
                opacity=opacity,
            )
            return

        if (
            self._values_close(start_props["x"], x)
            and self._values_close(start_props["y"], y)
            and self._values_close(start_props["scale"], scale)
            and self._values_close(start_props["rotation_deg"], rotation_deg)
            and self._values_close(start_props["opacity"], opacity)
        ):
            self.refresh_scene_panels(scene_attr_name)
            return

        # Revert preview-only transform first so the final apply creates a single undoable command.
        self._apply_transform_preview_internal(
            scene_attr_name,
            x=start_props["x"],
            y=start_props["y"],
            scale=start_props["scale"],
            rotation_deg=start_props["rotation_deg"],
            opacity=start_props["opacity"],
            emit_update=False,
        )
        self.apply_transform(
            scene_attr_name=scene_attr_name,
            x=x,
            y=y,
            scale=scale,
            rotation_deg=rotation_deg,
            opacity=opacity,
        )

    def apply_transform(
        self,
        scene_attr_name: str,
        x: float,
        y: float,
        scale: float,
        rotation_deg: float,
        opacity: float,
    ) -> None:
        self._transform_preview_start_props.pop(scene_attr_name, None)
        record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            QMessageBox.critical(self, "Error", f"Object '{scene_attr_name}' not found")
            return
        if record.locked:
            QMessageBox.information(self, "Locked", f"{scene_attr_name} is locked.")
            return

        current_scale = float(record.props.get("scale", 1.0))
        current_rotation = float(record.props.get("rotation_deg", 0.0))

        scale_ratio = scale if abs(current_scale) < 1e-9 else scale / current_scale
        rotation_delta = rotation_deg - current_rotation

        lines = [f"self.{scene_attr_name}.move_to(RIGHT*{x} + UP*{y})"]
        if abs(scale_ratio - 1.0) > 1e-9:
            lines.append(f"self.{scene_attr_name}.scale({scale_ratio})")
        if abs(rotation_delta) > 1e-9:
            lines.append(f"self.{scene_attr_name}.rotate({rotation_delta} * DEGREES)")
        lines.append(f"self.{scene_attr_name}.set_opacity({opacity})")

        self.scene.code = "\n".join(lines)
        ManimStudioAPI.update_registry_transform(
            scene_attr_name,
            x=x,
            y=y,
            scale=scale,
            rotation_deg=rotation_deg,
            opacity=opacity,
        )
        self.refresh_scene_panels(scene_attr_name)

    def _remove_preset_animations_for_object(self, object_id: str) -> None:
        for entry in list(ManimStudioAPI.animation_queue.list()):
            if entry.object_id != object_id and entry.secondary_object_id != object_id:
                continue
            removed = ManimStudioAPI.animation_queue.remove(entry.animation_id)
            if removed is None or not removed.preset_code:
                continue
            try:
                ManimStudioAPI.codes.remove(removed.preset_code)
            except ValueError:
                pass

    def _sync_animation_names_for_object(self, object_id: str, new_scene_attr_name: str) -> None:
        for entry in ManimStudioAPI.animation_queue.list():
            if entry.object_id == object_id:
                entry.scene_attr_name = new_scene_attr_name
            if entry.secondary_object_id == object_id:
                entry.secondary_scene_attr_name = new_scene_attr_name

    def remove_preset_animation(self, animation_id: str) -> None:
        if not ManimStudioAPI.remove_preset_animation(animation_id):
            return
        self.refresh_scene_panels(self.selected_scene_name)

    def remove_timeline_segment(self, object_id: str, channel: str, later_keyframe_id: str) -> None:
        if not ManimStudioAPI.remove_timeline_segment(
            object_id=object_id,
            channel=channel,
            later_keyframe_id=later_keyframe_id,
        ):
            return
        self.refresh_scene_panels(self.selected_scene_name)

    def delete_object(self, scene_attr_name: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Delete Object",
            f"Delete '{scene_attr_name}' from the scene?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.scene.code = f"self.remove(self.{scene_attr_name})\ndel self.{scene_attr_name}"
        self._transform_preview_start_props.pop(scene_attr_name, None)
        record = ManimStudioAPI.object_registry.remove_by_scene_attr_name(scene_attr_name)
        if record is not None:
            for keyframe in ManimStudioAPI.timeline_model.list_keyframes(record.object_id):
                ManimStudioAPI.timeline_model.remove_keyframe(keyframe.keyframe_id)
            self._remove_preset_animations_for_object(record.object_id)
        if self.selected_scene_name == scene_attr_name:
            self.selected_scene_name = None
        self.refresh_scene_panels()

    def rename_object(self, scene_attr_name: str) -> None:
        requested_name, ok = QInputDialog.getText(
            self,
            "Rename Object",
            f"Rename '{scene_attr_name}' to:",
            text=scene_attr_name,
        )
        if not ok:
            return

        new_name = ManimStudioAPI.make_safe_scene_attr_name(
            requested_name,
            scene_attr_name,
            ignore_names={scene_attr_name},
        )
        if new_name == scene_attr_name:
            return

        if requested_name and requested_name != new_name:
            QMessageBox.information(
                self,
                "Name Adjusted",
                f"Using safe name '{new_name}' for this object.",
            )

        self.scene.code = f"self.{new_name} = self.{scene_attr_name}\ndel self.{scene_attr_name}"
        existing_record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        try:
            updated = ManimStudioAPI.object_registry.rename_scene_attr_name(scene_attr_name, new_name)
        except Exception as error:
            QMessageBox.critical(self, "Error", str(error))
            return
        if existing_record is not None:
            self._sync_animation_names_for_object(existing_record.object_id, updated.scene_attr_name)
        if scene_attr_name in self._transform_preview_start_props:
            self._transform_preview_start_props[new_name] = self._transform_preview_start_props.pop(
                scene_attr_name
            )
        self.selected_scene_name = new_name
        self.refresh_scene_panels(new_name)

    def toggle_object_visibility(self, scene_attr_name: str, _unused: bool) -> None:
        record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            return

        next_visible = not record.visible
        opacity = float(record.props.get("opacity", 1.0))
        if next_visible:
            self.scene.code = f"self.{scene_attr_name}.set_opacity({opacity})"
        else:
            self.scene.code = f"self.{scene_attr_name}.set_opacity(0)"

        ManimStudioAPI.object_registry.set_visibility(scene_attr_name, next_visible)
        self.refresh_scene_panels(scene_attr_name)

    def toggle_object_lock(self, scene_attr_name: str, _unused: bool) -> None:
        record = ManimStudioAPI.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            return
        ManimStudioAPI.object_registry.set_locked(scene_attr_name, not record.locked)
        self.refresh_scene_panels(scene_attr_name)

    def add_timeline_keyframe(
        self,
        scene_attr_name: str,
        time_sec: float,
        channel: str,
        value: object,
        easing: str,
        duration_sec: float,
    ) -> None:
        if not ManimStudioAPI.register_timeline_keyframe(
            scene_attr_name=scene_attr_name,
            time_sec=time_sec,
            channel=channel,
            value=value,
            easing=easing,
            duration_sec=duration_sec,
        ):
            return
        self.refresh_scene_panels(scene_attr_name)

    def remove_timeline_keyframe(self, keyframe_id: str) -> None:
        ManimStudioAPI.remove_timeline_keyframe(keyframe_id)
        self.refresh_scene_panels(self.selected_scene_name)

    def update_timeline_keyframe(
        self,
        keyframe_id: str,
        time_sec: float,
        channel: str,
        value: object,
        easing: str,
        duration_sec: float,
    ) -> None:
        if not ManimStudioAPI.update_timeline_keyframe(
            keyframe_id=keyframe_id,
            time_sec=time_sec,
            channel=channel,
            value=value,
            easing=easing,
            duration_sec=duration_sec,
        ):
            return
        self.refresh_scene_panels(self.selected_scene_name)

    def duplicate_timeline_keyframe(self, keyframe_id: str, time_offset_sec: float) -> None:
        if not ManimStudioAPI.duplicate_timeline_keyframe(
            keyframe_id=keyframe_id,
            time_offset_sec=time_offset_sec,
        ):
            return
        self.refresh_scene_panels(self.selected_scene_name)

    def play_timeline(self) -> None:
        code = ManimStudioAPI.build_timeline_code()
        if not code.strip():
            QMessageBox.information(
                self,
                "Timeline",
                "Add at least two keyframes on one channel to play timeline animation.",
            )
            return
        self.scene.code = code
        QMessageBox.information(self, "Timeline", "Timeline playback queued in preview.")

    def show_error(self, error: Exception) -> None:
        QMessageBox.critical(
            self,
            "Error",
            "An error occurred.\n\n"
            f"{error.__class__.__name__}: {error}",
        )

    def _scene_base_class(self) -> str:
        if ManimStudioAPI.scene.__class__ == Scene:
            return "Scene"
        return f"module.{ManimStudioAPI.scene.__class__.__name__}"

    def _imported_module_block(self) -> str:
        if not ManimStudioAPI.path_to_file:
            return ""
        return CONTENT_IF_IMPORTED % repr(str(Path(ManimStudioAPI.path_to_file).absolute()))

    def _metadata_block(self) -> str:
        return (
            "\n# MANIM_STUDIO_OBJECTS_BEGIN\n"
            f"MANIM_STUDIO_OBJECTS = {repr(ManimStudioAPI.object_registry.snapshot())}\n"
            "# MANIM_STUDIO_OBJECTS_END\n"
            "# MANIM_STUDIO_TIMELINE_BEGIN\n"
            f"MANIM_STUDIO_TIMELINE = {repr(ManimStudioAPI.timeline_model.snapshot())}\n"
            "# MANIM_STUDIO_TIMELINE_END\n"
            "# MANIM_STUDIO_ANIMATION_QUEUE_BEGIN\n"
            f"MANIM_STUDIO_ANIMATION_QUEUE = {repr(ManimStudioAPI.animation_queue.snapshot())}\n"
            "# MANIM_STUDIO_ANIMATION_QUEUE_END\n"
            "# MANIM_STUDIO_ASSETS_BEGIN\n"
            f"MANIM_STUDIO_ASSETS_ROOT = {repr(str(ManimStudioAPI.assets_root))}\n"
            "# MANIM_STUDIO_ASSETS_END\n"
        )

    def _build_scene_file_content(
        self,
        *,
        scene_class_name: str,
        scene_code: str,
        include_metadata: bool,
    ) -> str:
        injected_block = self._imported_module_block()
        if include_metadata:
            injected_block += self._metadata_block()

        indented_scene_code = "\n".join(
            f"{8 * ' '}{line}" for line in scene_code.splitlines() if line.strip()
        )
        return FILE_CONTENT_TEMPLATE % (
            injected_block,
            scene_class_name,
            self._scene_base_class(),
            indented_scene_code,
        )

    def _write_scene_python_file(
        self,
        *,
        destination: Path,
        scene_class_name: str,
        scene_code: str,
        include_metadata: bool,
    ) -> None:
        destination.write_text(
            self._build_scene_file_content(
                scene_class_name=scene_class_name,
                scene_code=scene_code,
                include_metadata=include_metadata,
            ),
            encoding="utf-8",
        )

    def generate_python_file(self) -> None:
        self.scene.code = ""
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Save Python File", "", "Python Files (*.py)"
        )
        if not file_name:
            return

        scene_class_name = QInputDialog.getText(
            self, "Scene Class Name", "Enter the name of the scene class"
        )[0]
        scene_class_name = make_camel_case(
            scene_class_name,
            f"{ManimStudioAPI.scene.__class__.__name__}Generated",
        )
        self._write_scene_python_file(
            destination=Path(file_name),
            scene_class_name=scene_class_name,
            scene_code=ManimStudioAPI.build_full_preview_code(),
            include_metadata=True,
        )

        self.saved_file = file_name
        self.saved_scene_class_name = scene_class_name
        QMessageBox.information(self, "File Saved", "The file has been saved")

    def _find_rendered_video(self, media_dir: Path, stem: str) -> Path | None:
        candidates = sorted(
            media_dir.rglob(f"{stem}.mp4"),
            key=lambda path: (len(path.parts), str(path)),
        )
        return candidates[0] if candidates else None

    def _render_subprocess_command(self, render_args: list[str]) -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, "--render-cli", *render_args]
        return [sys.executable, "-m", "manim_studio", "--render-cli", *render_args]

    @staticmethod
    def _decode_process_output(payload: bytes | str | None) -> str:
        if payload is None:
            return ""
        if isinstance(payload, bytes):
            return payload.decode("utf-8", errors="replace")
        return payload

    @staticmethod
    def _truncate_text(value: str, max_chars: int = 4000) -> str:
        if len(value) <= max_chars:
            return value
        return value[:max_chars].rstrip() + "\n\n[output truncated]"

    @classmethod
    def _extract_progress_value(cls, output_chunk: str) -> int | None:
        progress_values: list[int] = []
        for match in cls._PERCENT_PATTERN.finditer(output_chunk):
            try:
                value = int(match.group(1))
            except ValueError:
                continue
            if 0 <= value <= 100:
                progress_values.append(value)
        if not progress_values:
            return None
        return progress_values[-1]

    def _run_command_with_progress(
        self,
        *,
        command: list[str],
        label_text: str,
    ) -> tuple[int, str, bool, str | None]:
        progress_dialog = QProgressDialog(label_text, "Cancel", 0, 0, self)
        progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        progress_dialog.setMinimumDuration(0)
        progress_dialog.setAutoClose(False)
        progress_dialog.setAutoReset(False)
        progress_dialog.setValue(0)

        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.setProgram(command[0])
        process.setArguments(command[1:])

        output_parts: list[str] = []
        cancelled = False
        last_progress = -1

        def consume_output() -> None:
            nonlocal last_progress
            chunk = bytes(process.readAllStandardOutput())
            if not chunk:
                return
            decoded = self._decode_process_output(chunk)
            output_parts.append(decoded)
            parsed_progress = self._extract_progress_value(decoded)
            if parsed_progress is None:
                return
            if progress_dialog.maximum() == 0:
                progress_dialog.setRange(0, 100)
            if parsed_progress > last_progress:
                last_progress = parsed_progress
                progress_dialog.setValue(parsed_progress)

        def cancel_process() -> None:
            nonlocal cancelled
            cancelled = True
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()

        process.readyReadStandardOutput.connect(consume_output)
        progress_dialog.canceled.connect(cancel_process)

        process.start()
        if not process.waitForStarted(5000):
            progress_dialog.close()
            return 127, "", False, process.errorString() or "Failed to start render command."

        progress_dialog.show()
        event_loop = QEventLoop(self)
        process.finished.connect(event_loop.quit)
        process.errorOccurred.connect(event_loop.quit)
        event_loop.exec()

        consume_output()
        if progress_dialog.maximum() == 0:
            progress_dialog.setRange(0, 100)
        if not cancelled:
            if last_progress >= 0:
                progress_dialog.setValue(min(100, last_progress))
            else:
                progress_dialog.setValue(100 if process.exitCode() == 0 else 0)
        progress_dialog.close()

        output = "".join(output_parts)
        if cancelled:
            return 1, output, True, None

        exit_code = process.exitCode()
        if process.exitStatus() != QProcess.ExitStatus.NormalExit and exit_code == 0:
            exit_code = 1
        return exit_code, output, False, None

    def _resolve_ffmpeg_binary(self) -> str | None:
        configured = os.getenv("FFMPEG_BINARY")
        if configured and Path(configured).exists():
            return configured
        return shutil.which("ffmpeg")

    def _adjust_video_duration(
        self,
        source_video: Path,
        target_duration_sec: float,
        temporary_dir: Path,
    ) -> Path | None:
        ffmpeg_binary = self._resolve_ffmpeg_binary()
        if not ffmpeg_binary:
            QMessageBox.critical(
                self,
                "Render Failed",
                "Cannot adjust render duration because ffmpeg was not found.",
            )
            return None

        adjusted_video = temporary_dir / f"{source_video.stem}__duration_adjusted.mp4"
        command = [
            ffmpeg_binary,
            "-y",
            "-i",
            str(source_video),
            "-vf",
            f"tpad=stop_mode=clone:stop_duration={target_duration_sec:.6f}",
            "-t",
            f"{target_duration_sec:.6f}",
            str(adjusted_video),
        ]
        result = run(command, check=False, capture_output=True)
        if result.returncode != 0:
            stderr = self._decode_process_output(result.stderr).strip()
            stdout = self._decode_process_output(result.stdout).strip()
            details = stderr or stdout or f"ffmpeg exited with code {result.returncode}."
            QMessageBox.critical(
                self,
                "Render Failed",
                "Rendered video was created, but duration adjustment failed.\n\n"
                + self._truncate_text(details),
            )
            return None
        if not adjusted_video.exists():
            QMessageBox.critical(
                self,
                "Render Failed",
                "Rendered video was created, but adjusted output file was not found.",
            )
            return None
        return adjusted_video

    def _build_render_args(
        self,
        *,
        scene_file: str | Path,
        scene_class_name: str,
        media_dir: Path,
        output_stem: str,
    ) -> list[str]:
        render_width = int(self.render_width_input.value())
        render_height = int(self.render_height_input.value())
        render_fps = int(self.render_fps_input.value())
        return [
            str(scene_file),
            scene_class_name,
            "--format",
            "mp4",
            "--media_dir",
            str(media_dir),
            "--output_file",
            output_stem,
            "--resolution",
            f"{render_width},{render_height}",
            "--fps",
            str(render_fps),
            "--progress_bar",
            "display",
        ]

    def _cache_preview_video(self, rendered_file: Path) -> Path:
        if self._last_preview_video is not None and self._last_preview_video.exists():
            try:
                self._last_preview_video.unlink()
            except Exception:
                pass

        with NamedTemporaryFile(
            prefix="manim-studio-preview-",
            suffix=".mp4",
            delete=False,
        ) as file_handle:
            cached_path = Path(file_handle.name)
        shutil.copy2(rendered_file, cached_path)
        self._last_preview_video = cached_path
        return cached_path

    def _render_preview_video(self, preview_code: str) -> None:
        scene_class_name = "StudioPreviewScene"
        output_stem = "studio_preview"
        with TemporaryDirectory(prefix="manim-studio-preview-") as temporary_dir:
            media_dir = Path(temporary_dir)
            scene_file = media_dir / "preview_scene.py"
            self._write_scene_python_file(
                destination=scene_file,
                scene_class_name=scene_class_name,
                scene_code=preview_code,
                include_metadata=False,
            )

            render_args = self._build_render_args(
                scene_file=scene_file,
                scene_class_name=scene_class_name,
                media_dir=media_dir,
                output_stem=output_stem,
            )
            command = self._render_subprocess_command(render_args)
            return_code, output, cancelled, start_error = self._run_command_with_progress(
                command=command,
                label_text="Rendering preview...",
            )
            if start_error:
                QMessageBox.critical(
                    self,
                    "Preview Failed",
                    f"Render helper could not start.\n\n{start_error}",
                )
                return
            if cancelled:
                QMessageBox.information(self, "Preview", "Preview rendering was cancelled.")
                return
            if return_code != 0:
                details = output.strip() or f"Render process exited with code {return_code}."
                QMessageBox.critical(
                    self,
                    "Preview Failed",
                    "Manim failed to build the preview.\n\n"
                    + self._truncate_text(details),
                )
                return

            rendered_file = self._find_rendered_video(media_dir, output_stem)
            if rendered_file is None:
                QMessageBox.critical(
                    self,
                    "Preview Failed",
                    "Preview video was not produced by Manim.",
                )
                return

            cached_preview = self._cache_preview_video(rendered_file)

        try:
            open_file(cached_preview)
        except Exception as error:
            QMessageBox.warning(
                self,
                "Preview Failed",
                f"Preview video was rendered but could not be opened.\n\n{error}",
            )

    def render_video_file(self) -> None:
        try:
            if not self.saved_file or not self.saved_scene_class_name:
                QMessageBox.critical(
                    self,
                    "Error",
                    "You must generate a Python file before rendering",
                )
                return

            file_name, _ = QFileDialog.getSaveFileName(
                self,
                "Save Video File",
                "",
                "Video Files (*.mp4)",
            )
            if not file_name:
                return

            preview = QMessageBox.question(
                self,
                "Preview",
                "Do you want to preview the video?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )

            destination_path = Path(file_name)
            if destination_path.suffix.lower() != ".mp4":
                destination_path = destination_path.with_suffix(".mp4")

            output_stem = destination_path.stem
            target_duration_sec = float(self.render_duration_input.value())

            with TemporaryDirectory(prefix="manim-studio-render-") as temporary_dir:
                media_dir = Path(temporary_dir)
                render_args = self._build_render_args(
                    scene_file=self.saved_file,
                    scene_class_name=self.saved_scene_class_name,
                    media_dir=media_dir,
                    output_stem=output_stem,
                )
                command = self._render_subprocess_command(render_args)
                return_code, output, cancelled, start_error = self._run_command_with_progress(
                    command=command,
                    label_text="Rendering video...",
                )
                if start_error:
                    QMessageBox.critical(
                        self,
                        "Render Failed",
                        f"Render helper could not start.\n\n{start_error}",
                    )
                    return
                if cancelled:
                    QMessageBox.information(self, "Render", "Video rendering was cancelled.")
                    return
                if return_code != 0:
                    details = output.strip() or f"Render process exited with code {return_code}."
                    QMessageBox.critical(
                        self,
                        "Render Failed",
                        "Manim failed to render the video.\n\n"
                        + self._truncate_text(details),
                    )
                    return

                rendered_file = self._find_rendered_video(media_dir, output_stem)
                if rendered_file is None:
                    QMessageBox.critical(
                        self,
                        "Error",
                        "Rendered video not found in Manim output directory.\n\n"
                        "If your scene has no animations, Manim may only output an image frame.",
                    )
                    return

                if target_duration_sec > 0:
                    adjusted_file = self._adjust_video_duration(
                        rendered_file,
                        target_duration_sec=target_duration_sec,
                        temporary_dir=media_dir,
                    )
                    if adjusted_file is None:
                        return
                    rendered_file = adjusted_file

                shutil.move(str(rendered_file), str(destination_path))

            if preview == QMessageBox.StandardButton.Yes:
                try:
                    open_file(destination_path)
                except Exception as error:
                    QMessageBox.warning(
                        self,
                        "Preview Failed",
                        f"Video was rendered but preview could not be opened.\n\n{error}",
                    )

            QMessageBox.information(self, "File Saved", "Video rendered successfully")
        except Exception as error:
            QMessageBox.critical(
                self,
                "Render Failed",
                "Unexpected error while rendering.\n\n"
                f"{error.__class__.__name__}: {error}",
            )

    def _update_image_safe(self) -> None:
        try:
            self.update_image()
        except Exception:
            # Scene updates can race startup/shutdown; avoid crashing the UI loop.
            return

    def update_image(self) -> None:
        frame = self.scene.renderer.get_frame()
        qimage = ImageQt(Image.fromarray(frame))
        pixmap = QPixmap.fromImage(qimage).scaled(
            self.label.width(),
            self.label.height(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.label.setPixmap(pixmap)
