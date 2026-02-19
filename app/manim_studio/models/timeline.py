from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from time import time
from typing import Any
from uuid import uuid4

from .object_registry import ObjectRegistry


@dataclass
class Keyframe:
    keyframe_id: str
    object_id: str
    time_sec: float
    channel: str
    value: Any
    easing: str = "smooth"
    duration_sec: float = 1.0
    created_at_tick: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "keyframe_id": self.keyframe_id,
            "object_id": self.object_id,
            "time_sec": self.time_sec,
            "channel": self.channel,
            "value": deepcopy(self.value),
            "easing": self.easing,
            "duration_sec": self.duration_sec,
            "created_at_tick": self.created_at_tick,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Keyframe":
        return cls(
            keyframe_id=payload["keyframe_id"],
            object_id=payload["object_id"],
            time_sec=float(payload["time_sec"]),
            channel=payload["channel"],
            value=deepcopy(payload["value"]),
            easing=payload.get("easing", "smooth"),
            duration_sec=float(payload.get("duration_sec", 1.0)),
            created_at_tick=float(payload.get("created_at_tick", time())),
        )


@dataclass
class TimelineEvent:
    object_id: str
    scene_attr_name: str
    channel: str
    start_time_sec: float
    duration_sec: float
    easing: str
    expression: str
    previous_keyframe_id: str
    later_keyframe_id: str

    @property
    def end_time_sec(self) -> float:
        return self.start_time_sec + self.duration_sec


class TimelineModel:
    SUPPORTED_CHANNELS = (
        "position",
        "x",
        "y",
        "scale",
        "rotation_deg",
        "opacity",
        "color",
        "stroke_width",
    )

    def __init__(self) -> None:
        self._keyframes: dict[str, Keyframe] = {}

    def clear(self) -> None:
        self._keyframes.clear()

    def add_keyframe(
        self,
        *,
        object_id: str,
        time_sec: float,
        channel: str,
        value: Any,
        easing: str = "smooth",
        duration_sec: float = 1.0,
    ) -> Keyframe:
        if channel not in self.SUPPORTED_CHANNELS:
            raise ValueError(f"Unsupported timeline channel: {channel}")

        keyframe = Keyframe(
            keyframe_id=str(uuid4()),
            object_id=object_id,
            time_sec=float(time_sec),
            channel=channel,
            value=deepcopy(value),
            easing=easing,
            duration_sec=max(0.01, float(duration_sec)),
            created_at_tick=time(),
        )
        self._keyframes[keyframe.keyframe_id] = keyframe
        return keyframe

    def remove_keyframe(self, keyframe_id: str) -> Keyframe | None:
        return self._keyframes.pop(keyframe_id, None)

    def get_keyframe(self, keyframe_id: str) -> Keyframe | None:
        return self._keyframes.get(keyframe_id)

    def update_keyframe(
        self,
        keyframe_id: str,
        *,
        time_sec: float | None = None,
        channel: str | None = None,
        value: Any | None = None,
        easing: str | None = None,
        duration_sec: float | None = None,
    ) -> Keyframe:
        keyframe = self._keyframes.get(keyframe_id)
        if keyframe is None:
            raise KeyError(f"Unknown keyframe id: {keyframe_id}")

        if channel is not None and channel not in self.SUPPORTED_CHANNELS:
            raise ValueError(f"Unsupported timeline channel: {channel}")

        if time_sec is not None:
            keyframe.time_sec = float(time_sec)
        if channel is not None:
            keyframe.channel = channel
        if value is not None:
            keyframe.value = deepcopy(value)
        if easing is not None:
            keyframe.easing = easing
        if duration_sec is not None:
            keyframe.duration_sec = max(0.01, float(duration_sec))
        return keyframe

    def duplicate_keyframe(
        self,
        keyframe_id: str,
        *,
        time_offset_sec: float = 0.0,
    ) -> Keyframe:
        original = self._keyframes.get(keyframe_id)
        if original is None:
            raise KeyError(f"Unknown keyframe id: {keyframe_id}")
        duplicate = Keyframe(
            keyframe_id=str(uuid4()),
            object_id=original.object_id,
            time_sec=max(0.0, float(original.time_sec + time_offset_sec)),
            channel=original.channel,
            value=deepcopy(original.value),
            easing=original.easing,
            duration_sec=max(0.01, float(original.duration_sec)),
            created_at_tick=time(),
        )
        self._keyframes[duplicate.keyframe_id] = duplicate
        return duplicate

    def list_keyframes(self, object_id: str | None = None) -> list[Keyframe]:
        keyframes = self._keyframes.values()
        if object_id is not None:
            keyframes = (kf for kf in keyframes if kf.object_id == object_id)
        return sorted(
            keyframes,
            key=lambda keyframe: (
                keyframe.time_sec,
                keyframe.object_id,
                keyframe.channel,
                keyframe.keyframe_id,
            ),
        )

    def snapshot(self) -> list[dict[str, Any]]:
        return [keyframe.to_dict() for keyframe in self.list_keyframes()]

    def load_snapshot(self, snapshot: list[dict[str, Any]]) -> None:
        self.clear()
        for payload in snapshot:
            keyframe = Keyframe.from_dict(payload)
            self._keyframes[keyframe.keyframe_id] = keyframe

    def compile_to_events(self, registry: ObjectRegistry) -> list[TimelineEvent]:
        per_track: dict[tuple[str, str], list[Keyframe]] = {}
        for keyframe in self.list_keyframes():
            per_track.setdefault((keyframe.object_id, keyframe.channel), []).append(keyframe)

        events: list[TimelineEvent] = []
        for (object_id, channel), keyframes in per_track.items():
            if len(keyframes) < 2:
                continue
            record = registry.get_by_id(object_id)
            if record is None:
                continue
            object_name = record.scene_attr_name

            previous = keyframes[0]
            for current in keyframes[1:]:
                expression = self._build_expression(channel, object_name, previous.value, current.value)
                duration = max(current.duration_sec, current.time_sec - previous.time_sec, 0.01)
                events.append(
                    TimelineEvent(
                        object_id=object_id,
                        scene_attr_name=object_name,
                        channel=channel,
                        start_time_sec=float(previous.time_sec),
                        duration_sec=float(duration),
                        easing=current.easing,
                        expression=expression,
                        previous_keyframe_id=previous.keyframe_id,
                        later_keyframe_id=current.keyframe_id,
                    )
                )
                previous = current

        events.sort(
            key=lambda event: (
                event.start_time_sec,
                event.duration_sec,
                event.scene_attr_name,
                event.channel,
                event.later_keyframe_id,
            )
        )
        return events

    def compile_to_code(self, registry: ObjectRegistry) -> str:
        events = self.compile_to_events(registry)
        if not events:
            return ""

        lines: list[str] = []
        cursor = 0.0
        for event in events:
            if event.start_time_sec > cursor + 1e-9:
                lines.append(f"self.wait({event.start_time_sec - cursor:.6f})")
                cursor = event.start_time_sec
            lines.append(
                f"self.play({event.expression}, run_time={event.duration_sec:.6f}, "
                f"rate_func={event.easing})"
            )
            cursor = max(cursor, event.end_time_sec)

        return "\n".join(lines)

    def _build_expression(
        self,
        channel: str,
        object_name: str,
        previous_value: Any,
        current_value: Any,
    ) -> str:
        if channel == "position":
            if not isinstance(current_value, dict):
                raise ValueError("Position keyframe value must be a dict with x/y")
            x = float(current_value.get("x", 0.0))
            y = float(current_value.get("y", 0.0))
            return f"self.{object_name}.animate.move_to(RIGHT*{x} + UP*{y})"

        if channel == "x":
            return f"self.{object_name}.animate.set_x({float(current_value)})"

        if channel == "y":
            return f"self.{object_name}.animate.set_y({float(current_value)})"

        if channel == "scale":
            previous_scale = float(previous_value)
            current_scale = float(current_value)
            if abs(previous_scale) < 1e-9:
                ratio = current_scale
            else:
                ratio = current_scale / previous_scale
            return f"self.{object_name}.animate.scale({ratio})"

        if channel == "rotation_deg":
            previous_deg = float(previous_value)
            current_deg = float(current_value)
            delta = current_deg - previous_deg
            return f"self.{object_name}.animate.rotate({delta} * DEGREES)"

        if channel == "opacity":
            return f"self.{object_name}.animate.set_opacity({float(current_value)})"

        if channel == "color":
            if not isinstance(current_value, dict):
                raise ValueError("Color keyframe value must be dict with r/g/b")
            r = float(current_value.get("r", 1.0))
            g = float(current_value.get("g", 1.0))
            b = float(current_value.get("b", 1.0))
            return f"self.{object_name}.animate.set_color(ManimColor(({r}, {g}, {b})))"

        if channel == "stroke_width":
            return f"self.{object_name}.animate.set_stroke(width={float(current_value)})"

        raise ValueError(f"Unsupported timeline channel: {channel}")
