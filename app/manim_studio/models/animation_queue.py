from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from time import time
from typing import Any
from uuid import uuid4


@dataclass
class AppliedAnimation:
    animation_id: str
    source: str
    object_id: str
    scene_attr_name: str
    animation_label: str
    duration_sec: float
    start_time_sec: float | None = None
    easing: str | None = None
    secondary_object_id: str | None = None
    secondary_scene_attr_name: str | None = None
    preset_code: str | None = None
    timeline_channel: str | None = None
    timeline_previous_keyframe_id: str | None = None
    timeline_later_keyframe_id: str | None = None
    created_at_tick: float = 0.0
    metadata: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "animation_id": self.animation_id,
            "source": self.source,
            "object_id": self.object_id,
            "scene_attr_name": self.scene_attr_name,
            "animation_label": self.animation_label,
            "duration_sec": float(self.duration_sec),
            "start_time_sec": (
                None if self.start_time_sec is None else float(self.start_time_sec)
            ),
            "easing": self.easing,
            "secondary_object_id": self.secondary_object_id,
            "secondary_scene_attr_name": self.secondary_scene_attr_name,
            "preset_code": self.preset_code,
            "timeline_channel": self.timeline_channel,
            "timeline_previous_keyframe_id": self.timeline_previous_keyframe_id,
            "timeline_later_keyframe_id": self.timeline_later_keyframe_id,
            "created_at_tick": float(self.created_at_tick),
            "metadata": deepcopy(self.metadata or {}),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "AppliedAnimation":
        return cls(
            animation_id=str(payload["animation_id"]),
            source=str(payload["source"]),
            object_id=str(payload["object_id"]),
            scene_attr_name=str(payload["scene_attr_name"]),
            animation_label=str(payload["animation_label"]),
            duration_sec=float(payload.get("duration_sec", 0.0)),
            start_time_sec=(
                None
                if payload.get("start_time_sec") is None
                else float(payload.get("start_time_sec"))
            ),
            easing=payload.get("easing"),
            secondary_object_id=payload.get("secondary_object_id"),
            secondary_scene_attr_name=payload.get("secondary_scene_attr_name"),
            preset_code=payload.get("preset_code"),
            timeline_channel=payload.get("timeline_channel"),
            timeline_previous_keyframe_id=payload.get("timeline_previous_keyframe_id"),
            timeline_later_keyframe_id=payload.get("timeline_later_keyframe_id"),
            created_at_tick=float(payload.get("created_at_tick", time())),
            metadata=deepcopy(payload.get("metadata", {})),
        )


class AnimationQueueModel:
    """Persistent queue for preset animations applied in studio."""

    def __init__(self) -> None:
        self._entries: dict[str, AppliedAnimation] = {}
        self._order: list[str] = []

    def clear(self) -> None:
        self._entries.clear()
        self._order.clear()

    def add_preset(
        self,
        *,
        object_id: str,
        scene_attr_name: str,
        animation_label: str,
        duration_sec: float,
        easing: str | None = None,
        preset_code: str | None = None,
        secondary_object_id: str | None = None,
        secondary_scene_attr_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AppliedAnimation:
        animation = AppliedAnimation(
            animation_id=str(uuid4()),
            source="preset",
            object_id=object_id,
            scene_attr_name=scene_attr_name,
            animation_label=animation_label,
            duration_sec=max(0.01, float(duration_sec)),
            start_time_sec=None,
            easing=easing,
            secondary_object_id=secondary_object_id,
            secondary_scene_attr_name=secondary_scene_attr_name,
            preset_code=preset_code,
            created_at_tick=time(),
            metadata=deepcopy(metadata or {}),
        )
        self._entries[animation.animation_id] = animation
        self._order.append(animation.animation_id)
        return animation

    def get(self, animation_id: str) -> AppliedAnimation | None:
        return self._entries.get(animation_id)

    def remove(self, animation_id: str) -> AppliedAnimation | None:
        entry = self._entries.pop(animation_id, None)
        if entry is None:
            return None
        try:
            self._order.remove(animation_id)
        except ValueError:
            pass
        return entry

    def list(self, scene_attr_name: str | None = None) -> list[AppliedAnimation]:
        entries: list[AppliedAnimation] = []
        for animation_id in self._order:
            entry = self._entries.get(animation_id)
            if entry is None:
                continue
            if scene_attr_name is not None and entry.scene_attr_name != scene_attr_name:
                continue
            entries.append(entry)
        return entries

    def snapshot(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self.list()]

    def load_snapshot(self, snapshot: list[dict[str, Any]]) -> None:
        self.clear()
        for payload in snapshot:
            entry = AppliedAnimation.from_dict(payload)
            self._entries[entry.animation_id] = entry
            self._order.append(entry.animation_id)
