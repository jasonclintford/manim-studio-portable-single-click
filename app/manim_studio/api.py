from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import inspect
import keyword
from pathlib import Path
from time import time
from types import ModuleType
from typing import Any, Callable
import math

import manim
from PyQt6.QtCore import QObject, pyqtSignal

from .models import (
    AppliedAnimation,
    AnimationQueueModel,
    AssetManager,
    ObjectRegistry,
    TimelineEvent,
    TimelineModel,
)
from .utils import make_snake_case

_IMAGE_MOBJECT = getattr(manim, "ImageMobject", manim.Mobject)


@dataclass
class HistoryEntry:
    code: str
    before_state: dict[str, Any]
    after_state: dict[str, Any]
    before_codes: list[str]
    after_codes: list[str]
    before_registry: list[dict[str, Any]]
    after_registry: list[dict[str, Any]]
    before_timeline: list[dict[str, Any]]
    after_timeline: list[dict[str, Any]]
    before_animations: list[dict[str, Any]]
    after_animations: list[dict[str, Any]]


def hold_on(scene: manim.Scene, locals_dict: dict[str, Any]) -> None:
    """Wait for code from the editor and execute it while studio mode is enabled."""
    if not ManimStudioAPI.enabled:
        return

    if ManimStudioAPI.scene.deepness > 0:
        ManimStudioAPI.scene.deepness -= 1
        return

    ManimStudioAPI.scope.update(locals_dict)

    while True:
        frames_waited = 0
        time_now = time()

        while scene.code is None:
            scene.wait(1 / scene.camera.frame_rate, frozen_frame=False)

            if ManimStudioAPI.consider_studio_time:
                frames_waited += 1

            if ManimStudioAPI.timeout is not None:
                ManimStudioAPI.time_running += time() - time_now
                time_now = time()
                if ManimStudioAPI.time_running > ManimStudioAPI.timeout:
                    ManimStudioAPI.signals_wrapper.close_window_signal.emit()
                    return

        if ManimStudioAPI.consider_studio_time and frames_waited > 0:
            ManimStudioAPI.codes.append(
                f"self.wait({frames_waited / scene.camera.frame_rate})"
            )

        ManimStudioAPI.execute(scene.code)


def _copy_state(scene: manim.Scene) -> dict[str, Any]:
    return scene.__dict__.copy()


class SignalsWrapper(QObject):
    """Qt signal bridge for status and errors."""

    print_signal = pyqtSignal(str)
    show_error_signal = pyqtSignal(Exception)
    close_window_signal = pyqtSignal()
    scene_changed_signal = pyqtSignal()


class ManimStudioAPI:
    """Main API surface for Manim Studio and plugins."""

    enabled: bool = False
    supported_mobjects: dict[str, type[manim.Mobject]] = {
        "Circle": manim.Circle,
        "Regular Polygon": manim.RegularPolygon,
        "Line": manim.Line,
        "MathTex": manim.MathTex,
        "Text": manim.Text,
        "Image": _IMAGE_MOBJECT,
    }
    supported_animations: dict[str, type[manim.Animation]] = {}
    animation_catalog: dict[str, list[tuple[str, type[manim.Animation]]]] = {}
    two_object_animation_labels: set[str] = set()

    consider_studio_time: bool = False
    max_list_length: int = 50

    def __new__(
        cls,
        scene: manim.Scene,
        module: ModuleType | None,
        path_to_file: str | None,
        plugins: list[ModuleType],
        timeout: float | None,
    ) -> "ManimStudioAPI":
        if not cls.enabled:
            return super().__new__(cls)

        cls.scene = scene
        cls.undo_stack: list[HistoryEntry] = []
        cls.redo_stack: list[HistoryEntry] = []
        cls.codes: list[str] = []
        cls.signals_wrapper = SignalsWrapper()
        cls.plugins: dict[str, ModuleType] = {}
        cls.scope = globals().copy()
        cls.scope["self"] = scene
        cls.path_to_file = path_to_file
        cls.timeout = timeout
        cls.time_running = 0.0
        cls.object_registry = ObjectRegistry()
        cls.timeline_model = TimelineModel()
        cls.animation_queue = AnimationQueueModel()
        cls.assets_root = cls._resolve_assets_root(path_to_file)
        cls.asset_manager = AssetManager(cls.assets_root)

        cls.update_scope_with_module(manim)
        cls._build_animation_catalog()

        if type(scene) == manim.Scene:

            def new_construct() -> None:
                hold_on(scene, {})

            scene.construct = new_construct

            def setup_deepness() -> None:
                scene.deepness = 0

            scene.setup_deepness = setup_deepness

        if module is not None:
            cls.update_scope_with_module(module)

        cls.sync_registry_from_scene()

        for plugin in plugins:
            cls.add_plugin(plugin)

        return super().__new__(cls)

    @classmethod
    def print(cls, *args: object) -> None:
        if cls.enabled:
            cls.signals_wrapper.print_signal.emit(" ".join(map(str, args)))
        print(*args)

    @classmethod
    def _resolve_assets_root(cls, path_to_file: str | Path | None) -> Path:
        if path_to_file:
            return Path(path_to_file).expanduser().resolve().parent / "assets"
        return Path.cwd() / "assets"

    @classmethod
    def _build_animation_catalog(cls) -> None:
        grouped: dict[str, list[tuple[str, type[manim.Animation]]]] = {}
        flattened: dict[str, type[manim.Animation]] = {}
        two_object_labels: set[str] = set()

        for name in sorted(dir(manim)):
            value = getattr(manim, name, None)
            if not isinstance(value, type):
                continue
            if not issubclass(value, manim.Animation):
                continue
            if value is manim.Animation:
                continue
            if name.startswith("_"):
                continue
            mode = cls._resolve_animation_application_mode(value)
            if mode is None:
                continue
            if not cls._can_construct_animation(value, mode):
                continue

            label = cls._humanize_camel_case(name)
            category = cls._categorize_animation_name(name)
            grouped.setdefault(category, []).append((label, value))
            flattened[label] = value
            if mode == "double":
                two_object_labels.add(label)

        # Keep a deterministic fallback if introspection failed.
        if not flattened:
            flattened = {
                "Fade In": manim.FadeIn,
                "Fade Out": manim.FadeOut,
                "Create": manim.Create,
                "Transform": manim.Transform,
            }
            grouped = {"General": list(flattened.items())}
            two_object_labels = {"Transform"}

        cls.animation_catalog = grouped
        cls.supported_animations = flattened
        cls.two_object_animation_labels = two_object_labels

    @staticmethod
    def _humanize_camel_case(name: str) -> str:
        output: list[str] = []
        for index, character in enumerate(name):
            if index and character.isupper() and (not name[index - 1].isupper()):
                output.append(" ")
            output.append(character)
        return "".join(output)

    @staticmethod
    def _categorize_animation_name(name: str) -> str:
        lowered = name.lower()
        if any(token in lowered for token in ("fade", "grow", "shrink", "create", "write")):
            return "Entrances/Exits"
        if any(token in lowered for token in ("transform", "replace", "move")):
            return "Transforms"
        if any(token in lowered for token in ("rotate", "flash", "indicate", "wiggle")):
            return "Emphasis"
        if any(token in lowered for token in ("path", "along")):
            return "Path/Movement"
        if "text" in lowered:
            return "Text"
        return "Other"

    @classmethod
    def _scene_attr_is_available(
        cls,
        name: str,
        *,
        ignore_names: set[str] | None = None,
    ) -> bool:
        ignored = ignore_names or set()
        if name in ignored:
            return True
        if keyword.iskeyword(name):
            return False
        cls._ensure_models()
        if cls.object_registry.has_scene_attr_name(name):
            return False
        if hasattr(cls, "scene") and hasattr(cls.scene, name):
            return False
        return True

    @classmethod
    def make_safe_scene_attr_name(
        cls,
        raw_name: str,
        default_name: str,
        *,
        ignore_names: set[str] | None = None,
    ) -> str:
        base_name = make_snake_case(raw_name) or make_snake_case(default_name) or "obj"
        if keyword.iskeyword(base_name):
            base_name = f"{base_name}_obj"

        ignored = ignore_names or set()
        candidate = base_name
        suffix = 2
        while not cls._scene_attr_is_available(candidate, ignore_names=ignored):
            candidate = f"{base_name}_{suffix}"
            suffix += 1
        return candidate

    @staticmethod
    def _resolve_animation_application_mode(
        animation_cls: type[manim.Animation],
    ) -> str | None:
        # The editor supports one-target and two-target animation presets.
        # Keep this allowlist broad but constrained to constructors we can
        # provide safely from the UI.
        first_param_names = {
            "mobject",
            "mobjects",
            "mob",
            "vmobject",
            "group",
            "text",
            "text_mobject",
            "shapes",
            "arrow",
        }
        second_target_param_names = {"target_mobject", "path", "tracked_mobject"}

        try:
            signature = inspect.signature(animation_cls.__init__)
        except (TypeError, ValueError):
            return None

        parameters = list(signature.parameters.values())
        if len(parameters) < 2:
            return None

        # Drop `self`
        parameters = parameters[1:]
        first = parameters[0]
        if first.kind is inspect.Parameter.VAR_KEYWORD:
            return None
        if first.name not in first_param_names:
            return None

        second_param = parameters[1] if len(parameters) > 1 else None
        has_target_second_param = (
            second_param is not None
            and second_param.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
            and second_param.name in second_target_param_names
        )

        required_after_first: list[inspect.Parameter] = []
        for parameter in parameters[1:]:
            if parameter.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            if parameter.default is inspect.Parameter.empty:
                required_after_first.append(parameter)

        # Constructor only needs the first object argument.
        if not required_after_first:
            return "double" if has_target_second_param else "single"

        # Constructor needs exactly one more object-like target argument.
        if (
            len(required_after_first) == 1
            and required_after_first[0].name in second_target_param_names
        ):
            return "double"

        return None

    @staticmethod
    def _can_construct_animation(
        animation_cls: type[manim.Animation],
        mode: str,
    ) -> bool:
        try:
            source = manim.Circle()
            if mode == "double":
                target = manim.Square()
                animation = animation_cls(source, target)
            else:
                animation = animation_cls(source)
        except Exception:
            return False
        return isinstance(getattr(animation, "mobject", None), manim.Mobject)

    @classmethod
    def _snapshot_registry(cls) -> list[dict[str, Any]]:
        cls._ensure_models()
        return cls.object_registry.snapshot()

    @classmethod
    def _snapshot_timeline(cls) -> list[dict[str, Any]]:
        cls._ensure_models()
        return cls.timeline_model.snapshot()

    @classmethod
    def _snapshot_animation_queue(cls) -> list[dict[str, Any]]:
        cls._ensure_models()
        return cls.animation_queue.snapshot()

    @classmethod
    def _ensure_models(cls) -> None:
        if not hasattr(cls, "object_registry"):
            cls.object_registry = ObjectRegistry()
        if not hasattr(cls, "timeline_model"):
            cls.timeline_model = TimelineModel()
        if not hasattr(cls, "animation_queue"):
            cls.animation_queue = AnimationQueueModel()
        if not hasattr(cls, "assets_root"):
            cls.assets_root = Path.cwd() / "assets"
        if not hasattr(cls, "asset_manager"):
            cls.asset_manager = AssetManager(cls.assets_root)

    @classmethod
    def _emit_scene_changed(cls) -> None:
        if hasattr(cls, "signals_wrapper") and hasattr(cls.signals_wrapper, "scene_changed_signal"):
            cls.signals_wrapper.scene_changed_signal.emit()

    @classmethod
    def _append_history_entry(
        cls,
        *,
        code: str,
        before_state: dict[str, Any],
        after_state: dict[str, Any],
        before_codes: list[str],
        after_codes: list[str],
        before_registry: list[dict[str, Any]],
        after_registry: list[dict[str, Any]],
        before_timeline: list[dict[str, Any]],
        after_timeline: list[dict[str, Any]],
        before_animations: list[dict[str, Any]],
        after_animations: list[dict[str, Any]],
    ) -> None:
        entry = HistoryEntry(
            code=code,
            before_state=before_state,
            after_state=after_state,
            before_codes=before_codes,
            after_codes=after_codes,
            before_registry=before_registry,
            after_registry=after_registry,
            before_timeline=before_timeline,
            after_timeline=after_timeline,
            before_animations=before_animations,
            after_animations=after_animations,
        )
        cls.undo_stack.append(entry)
        cls.redo_stack.clear()
        if len(cls.undo_stack) > cls.max_list_length:
            cls.undo_stack.pop(0)
        cls._emit_scene_changed()

    @classmethod
    def apply_operation(
        cls,
        *,
        code: str = "",
        mutation: Callable[[], None] | None = None,
    ) -> bool:
        """Apply a scene/model operation as a single undoable command."""
        cls._ensure_models()
        cls.scene.code = None
        before_state = _copy_state(cls.scene)
        before_codes = deepcopy(cls.codes)
        before_registry = cls._snapshot_registry()
        before_timeline = cls._snapshot_timeline()
        before_animations = cls._snapshot_animation_queue()

        try:
            if code:
                exec(code, cls.scope)
            if mutation is not None:
                mutation()
            if code:
                cls.codes.append(code)
        except Exception as error:
            cls.scene.__dict__ = before_state
            cls.codes = deepcopy(before_codes)
            cls.object_registry.load_snapshot(before_registry)
            cls.timeline_model.load_snapshot(before_timeline)
            cls.animation_queue.load_snapshot(before_animations)
            cls.signals_wrapper.show_error_signal.emit(error)
            return False

        after_state = _copy_state(cls.scene)
        after_codes = deepcopy(cls.codes)
        after_registry = cls._snapshot_registry()
        after_timeline = cls._snapshot_timeline()
        after_animations = cls._snapshot_animation_queue()
        cls._append_history_entry(
            code=code,
            before_state=before_state,
            after_state=after_state,
            before_codes=before_codes,
            after_codes=after_codes,
            before_registry=before_registry,
            after_registry=after_registry,
            before_timeline=before_timeline,
            after_timeline=after_timeline,
            before_animations=before_animations,
            after_animations=after_animations,
        )
        return True

    @classmethod
    def execute(cls, code: str) -> bool:
        """Execute code in scene scope while preserving undo history."""
        return cls.apply_operation(code=code)

    @classmethod
    def sync_registry_from_scene(cls) -> None:
        """Rebuild/update registry entries from current scene objects."""
        cls._ensure_models()
        scene_mobject_positions = {
            id(mobject): index
            for index, mobject in enumerate(getattr(cls.scene, "mobjects", []))
            if isinstance(mobject, manim.Mobject)
        }

        sortable_entries: list[tuple[float, int, str, manim.Mobject]] = []
        fallback_position = len(scene_mobject_positions)

        for attr_name, value in cls.scene.__dict__.items():
            if not isinstance(value, manim.Mobject):
                continue
            try:
                layer_value = float(getattr(value, "z_index", 0.0))
            except Exception:
                layer_value = 0.0
            position_value = scene_mobject_positions.get(id(value), fallback_position)
            fallback_position += 1
            sortable_entries.append((layer_value, position_value, attr_name, value))

        sortable_entries.sort(key=lambda item: (item[0], item[1], item[2]))

        seen: set[str] = set()
        for z_index, (_layer_value, _position_value, attr_name, value) in enumerate(sortable_entries):
            seen.add(attr_name)
            props = cls._extract_mobject_props(value)
            cls.object_registry.upsert(
                scene_attr_name=attr_name,
                name=attr_name,
                type_name=value.__class__.__name__,
                z_index=z_index,
                props=props,
                locked=bool(getattr(value, "_studio_locked", False)),
                visible=not bool(getattr(value, "_studio_hidden", False)),
            )

        for record in list(cls.object_registry.all()):
            if record.scene_attr_name not in seen:
                cls.object_registry.remove_by_scene_attr_name(record.scene_attr_name)

    @classmethod
    def _extract_mobject_props(cls, mobject: manim.Mobject) -> dict[str, Any]:
        def _safe_float(value: Any, fallback: float) -> float:
            try:
                return float(value)
            except Exception:
                return fallback

        props: dict[str, Any] = {
            "x": _safe_float(mobject.get_x(), 0.0),
            "y": _safe_float(mobject.get_y(), 0.0),
            "width": _safe_float(getattr(mobject, "width", 1.0), 1.0),
            "height": _safe_float(getattr(mobject, "height", 1.0), 1.0),
        }

        try:
            rotation_rad = float(mobject.get_angle())
            props["rotation_rad"] = rotation_rad
            props["rotation_deg"] = float(math.degrees(rotation_rad))
        except Exception:
            pass

        try:
            props["opacity"] = float(mobject.get_fill_opacity())
        except Exception:
            try:
                props["opacity"] = float(mobject.get_stroke_opacity())
            except Exception:
                pass

        try:
            props["stroke_width"] = float(mobject.get_stroke_width())
        except Exception:
            pass

        color_candidates = []
        try:
            color_candidates.append(mobject.get_fill_color())
        except Exception:
            pass
        try:
            color_candidates.append(mobject.get_stroke_color())
        except Exception:
            pass
        for candidate in color_candidates:
            try:
                red, green, blue = candidate.to_rgb()
                props["color"] = {
                    "r": float(red),
                    "g": float(green),
                    "b": float(blue),
                }
                break
            except Exception:
                continue
        return props

    @classmethod
    def update_registry_transform(
        cls,
        scene_attr_name: str,
        *,
        x: float | None = None,
        y: float | None = None,
        scale: float | None = None,
        rotation_deg: float | None = None,
        opacity: float | None = None,
    ) -> None:
        cls._ensure_models()
        update_payload: dict[str, Any] = {}
        if x is not None:
            update_payload["x"] = float(x)
        if y is not None:
            update_payload["y"] = float(y)
        if scale is not None:
            update_payload["scale"] = float(scale)
        if rotation_deg is not None:
            update_payload["rotation_deg"] = float(rotation_deg)
        if opacity is not None:
            update_payload["opacity"] = float(opacity)
        if update_payload:
            cls.object_registry.update_props(scene_attr_name, **update_payload)

    @classmethod
    def register_preset_animation(
        cls,
        *,
        scene_attr_name: str,
        animation_label: str,
        duration_sec: float,
        code: str,
        easing: str | None = None,
        secondary_scene_attr_name: str | None = None,
    ) -> bool:
        cls._ensure_models()
        record = cls.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            cls.signals_wrapper.show_error_signal.emit(
                ValueError(f"Unknown object '{scene_attr_name}'")
            )
            return False

        secondary_record = None
        if secondary_scene_attr_name:
            secondary_record = cls.object_registry.get_by_scene_attr_name(secondary_scene_attr_name)
            if secondary_record is None:
                cls.signals_wrapper.show_error_signal.emit(
                    ValueError(f"Unknown object '{secondary_scene_attr_name}'")
                )
                return False

        return cls.apply_operation(
            code=code,
            mutation=lambda: cls.animation_queue.add_preset(
                object_id=record.object_id,
                scene_attr_name=record.scene_attr_name,
                animation_label=animation_label,
                duration_sec=duration_sec,
                easing=easing,
                preset_code=code,
                secondary_object_id=(
                    secondary_record.object_id if secondary_record is not None else None
                ),
                secondary_scene_attr_name=(
                    secondary_record.scene_attr_name if secondary_record is not None else None
                ),
            ),
        )

    @classmethod
    def remove_preset_animation(cls, animation_id: str) -> bool:
        cls._ensure_models()

        def mutation() -> None:
            removed = cls.animation_queue.remove(animation_id)
            if removed is None:
                raise KeyError(f"Unknown animation id: {animation_id}")
            if removed.preset_code and removed.preset_code in cls.codes:
                cls.codes.remove(removed.preset_code)

        return cls.apply_operation(mutation=mutation)

    @classmethod
    def remove_timeline_segment(
        cls,
        *,
        object_id: str,
        channel: str,
        later_keyframe_id: str,
    ) -> bool:
        cls._ensure_models()

        keyframe = cls.timeline_model.get_keyframe(later_keyframe_id)
        if keyframe is None:
            cls.signals_wrapper.show_error_signal.emit(
                KeyError(f"Unknown keyframe id '{later_keyframe_id}'")
            )
            return False
        if keyframe.object_id != object_id or keyframe.channel != channel:
            cls.signals_wrapper.show_error_signal.emit(
                ValueError("Timeline segment keyframe metadata mismatch.")
            )
            return False

        return cls.apply_operation(
            mutation=lambda: cls.timeline_model.remove_keyframe(later_keyframe_id)
        )

    @classmethod
    def register_timeline_keyframe(
        cls,
        *,
        scene_attr_name: str,
        time_sec: float,
        channel: str,
        value: Any,
        easing: str,
        duration_sec: float,
    ) -> bool:
        cls._ensure_models()
        record = cls.object_registry.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            cls.signals_wrapper.show_error_signal.emit(
                ValueError(f"Unknown object '{scene_attr_name}'")
            )
            return False

        return cls.apply_operation(
            mutation=lambda: cls.timeline_model.add_keyframe(
                object_id=record.object_id,
                time_sec=time_sec,
                channel=channel,
                value=deepcopy(value),
                easing=easing,
                duration_sec=duration_sec,
            )
        )

    @classmethod
    def remove_timeline_keyframe(cls, keyframe_id: str) -> bool:
        cls._ensure_models()
        return cls.apply_operation(mutation=lambda: cls.timeline_model.remove_keyframe(keyframe_id))

    @classmethod
    def update_timeline_keyframe(
        cls,
        *,
        keyframe_id: str,
        time_sec: float,
        channel: str,
        value: Any,
        easing: str,
        duration_sec: float,
    ) -> bool:
        cls._ensure_models()
        return cls.apply_operation(
            mutation=lambda: cls.timeline_model.update_keyframe(
                keyframe_id,
                time_sec=time_sec,
                channel=channel,
                value=deepcopy(value),
                easing=easing,
                duration_sec=duration_sec,
            )
        )

    @classmethod
    def duplicate_timeline_keyframe(
        cls,
        *,
        keyframe_id: str,
        time_offset_sec: float,
    ) -> bool:
        cls._ensure_models()
        return cls.apply_operation(
            mutation=lambda: cls.timeline_model.duplicate_keyframe(
                keyframe_id,
                time_offset_sec=time_offset_sec,
            )
        )

    @classmethod
    def build_timeline_code(cls) -> str:
        cls._ensure_models()
        return cls.timeline_model.compile_to_code(cls.object_registry)

    @classmethod
    def _scheduled_preset_animations(cls) -> tuple[list[AppliedAnimation], float]:
        cls._ensure_models()
        scheduled: list[AppliedAnimation] = []
        cursor = 0.0
        for entry in cls.animation_queue.list():
            current = AppliedAnimation.from_dict(entry.to_dict())

            record = cls.object_registry.get_by_id(current.object_id)
            if record is None:
                continue
            current.scene_attr_name = record.scene_attr_name

            if current.secondary_object_id:
                secondary_record = cls.object_registry.get_by_id(current.secondary_object_id)
                if secondary_record is None:
                    continue
                current.secondary_scene_attr_name = secondary_record.scene_attr_name

            current.start_time_sec = cursor
            current.duration_sec = max(0.01, float(current.duration_sec))

            scheduled.append(current)
            cursor += current.duration_sec
        return scheduled, cursor

    @classmethod
    def _timeline_events_as_applied(
        cls,
        *,
        start_offset_sec: float,
    ) -> list[AppliedAnimation]:
        cls._ensure_models()
        entries: list[AppliedAnimation] = []
        for event in cls.timeline_model.compile_to_events(cls.object_registry):
            entries.append(
                AppliedAnimation(
                    animation_id=f"timeline:{event.later_keyframe_id}",
                    source="timeline",
                    object_id=event.object_id,
                    scene_attr_name=event.scene_attr_name,
                    animation_label=f"Timeline {event.channel}",
                    duration_sec=float(event.duration_sec),
                    start_time_sec=float(start_offset_sec + event.start_time_sec),
                    easing=event.easing,
                    timeline_channel=event.channel,
                    timeline_previous_keyframe_id=event.previous_keyframe_id,
                    timeline_later_keyframe_id=event.later_keyframe_id,
                )
            )
        return entries

    @classmethod
    def list_applied_animations(
        cls,
        scene_attr_name: str | None = None,
    ) -> list[AppliedAnimation]:
        cls._ensure_models()
        preset_entries, preset_total = cls._scheduled_preset_animations()
        timeline_entries = cls._timeline_events_as_applied(start_offset_sec=preset_total)
        combined = [*preset_entries, *timeline_entries]
        if scene_attr_name is not None:
            combined = [
                animation
                for animation in combined
                if animation.scene_attr_name == scene_attr_name
            ]
        combined.sort(
            key=lambda animation: (
                animation.scene_attr_name,
                animation.start_time_sec if animation.start_time_sec is not None else 0.0,
                animation.animation_label,
                animation.animation_id,
            )
        )
        return combined

    @classmethod
    def estimate_object_compounded_duration(cls, scene_attr_name: str) -> float:
        return sum(
            max(0.0, float(animation.duration_sec))
            for animation in cls.list_applied_animations(scene_attr_name)
        )

    @classmethod
    def estimate_scene_animation_duration(cls) -> float:
        cls._ensure_models()
        preset_entries, preset_total = cls._scheduled_preset_animations()
        _ = preset_entries
        timeline_events = cls.timeline_model.compile_to_events(cls.object_registry)
        if not timeline_events:
            return float(preset_total)
        timeline_end = max(event.end_time_sec for event in timeline_events)
        return float(preset_total + timeline_end)

    @classmethod
    def build_display_script(cls) -> str:
        cls._ensure_models()
        sections: list[str] = []
        full_history = cls.get_all_code().strip()
        if full_history:
            sections.append(full_history)

        timeline_code = cls.build_timeline_code().strip()
        if timeline_code:
            sections.append("# Timeline generated\n" + timeline_code)

        return "\n\n".join(section for section in sections if section.strip()).strip()

    @classmethod
    def build_full_preview_code(cls) -> str:
        cls._ensure_models()
        lines: list[str] = []
        for code in cls.codes:
            lines.extend(code.split("\n"))
        timeline_code = cls.build_timeline_code()
        if timeline_code.strip():
            lines.extend(timeline_code.split("\n"))
        return "\n".join(line for line in lines if line.strip())

    @classmethod
    def undo(cls) -> None:
        cls._ensure_models()
        if not cls.undo_stack:
            return

        entry = cls.undo_stack.pop()
        cls.scene.__dict__ = entry.before_state
        cls.codes = deepcopy(entry.before_codes)
        cls.object_registry.load_snapshot(entry.before_registry)
        cls.timeline_model.load_snapshot(entry.before_timeline)
        cls.animation_queue.load_snapshot(entry.before_animations)
        cls.redo_stack.append(entry)

        if len(cls.redo_stack) > cls.max_list_length:
            cls.redo_stack.pop(0)
        cls._emit_scene_changed()

    @classmethod
    def redo(cls) -> None:
        cls._ensure_models()
        if not cls.redo_stack:
            return

        entry = cls.redo_stack.pop()
        cls.scene.__dict__ = entry.after_state
        cls.codes = deepcopy(entry.after_codes)
        cls.object_registry.load_snapshot(entry.after_registry)
        cls.timeline_model.load_snapshot(entry.after_timeline)
        cls.animation_queue.load_snapshot(entry.after_animations)
        cls.undo_stack.append(entry)

        if len(cls.undo_stack) > cls.max_list_length:
            cls.undo_stack.pop(0)
        cls._emit_scene_changed()

    @classmethod
    def update_scope_with_module(cls, module: ModuleType) -> None:
        cls.scope.update(module.__dict__)

    @classmethod
    def is_in_scope(cls, name: str) -> bool:
        return name in cls.scope

    @classmethod
    def add_plugin(cls, plugin: ModuleType) -> None:
        if not hasattr(plugin, "main"):
            raise ValueError("The plugin must have a 'main' function")
        if not callable(plugin.main):
            raise ValueError("The 'main' function of the plugin must be callable")
        if plugin.main.__code__.co_argcount != 1:
            raise ValueError("The 'main' function of the plugin must take exactly one argument")

        cls.plugins[plugin.__name__] = plugin

    @classmethod
    def run_plugin(cls, plugin_name: str) -> None:
        if plugin_name not in cls.plugins:
            raise ValueError(f"The plugin '{plugin_name}' does not exist")

        try:
            cls.plugins[plugin_name].main(cls)
        except Exception as error:
            cls.signals_wrapper.show_error_signal.emit(error)

    @classmethod
    def get_all_code(cls) -> str:
        return "\n".join(cls.codes)
