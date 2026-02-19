from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from time import time
from typing import Any
from uuid import uuid4


@dataclass
class ObjectRecord:
    object_id: str
    name: str
    type_name: str
    scene_attr_name: str
    parent_id: str | None = None
    z_index: int = 0
    props: dict[str, Any] = field(default_factory=dict)
    created_at_tick: float = field(default_factory=time)
    updated_at_tick: float = field(default_factory=time)
    locked: bool = False
    visible: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "name": self.name,
            "type_name": self.type_name,
            "scene_attr_name": self.scene_attr_name,
            "parent_id": self.parent_id,
            "z_index": self.z_index,
            "props": deepcopy(self.props),
            "created_at_tick": self.created_at_tick,
            "updated_at_tick": self.updated_at_tick,
            "locked": self.locked,
            "visible": self.visible,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ObjectRecord":
        return cls(
            object_id=payload["object_id"],
            name=payload["name"],
            type_name=payload["type_name"],
            scene_attr_name=payload["scene_attr_name"],
            parent_id=payload.get("parent_id"),
            z_index=int(payload.get("z_index", 0)),
            props=deepcopy(payload.get("props", {})),
            created_at_tick=float(payload.get("created_at_tick", time())),
            updated_at_tick=float(payload.get("updated_at_tick", time())),
            locked=bool(payload.get("locked", False)),
            visible=bool(payload.get("visible", True)),
        )


class ObjectRegistry:
    def __init__(self) -> None:
        self._records: dict[str, ObjectRecord] = {}
        self._scene_name_to_id: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self._records)

    def clear(self) -> None:
        self._records.clear()
        self._scene_name_to_id.clear()

    def all(self) -> list[ObjectRecord]:
        return sorted(self._records.values(), key=lambda record: (record.z_index, record.name))

    def has_scene_attr_name(self, scene_attr_name: str) -> bool:
        return scene_attr_name in self._scene_name_to_id

    def get_by_id(self, object_id: str) -> ObjectRecord | None:
        return self._records.get(object_id)

    def get_by_scene_attr_name(self, scene_attr_name: str) -> ObjectRecord | None:
        object_id = self._scene_name_to_id.get(scene_attr_name)
        if object_id is None:
            return None
        return self._records.get(object_id)

    def next_unique_scene_name(self, base: str) -> str:
        if not self.has_scene_attr_name(base):
            return base

        index = 2
        while True:
            candidate = f"{base}_{index}"
            if not self.has_scene_attr_name(candidate):
                return candidate
            index += 1

    def upsert(
        self,
        *,
        scene_attr_name: str,
        name: str,
        type_name: str,
        parent_id: str | None = None,
        z_index: int | None = None,
        props: dict[str, Any] | None = None,
        object_id: str | None = None,
        locked: bool = False,
        visible: bool = True,
    ) -> ObjectRecord:
        now = time()
        existing = self.get_by_scene_attr_name(scene_attr_name)

        if existing is not None:
            existing.name = name
            existing.type_name = type_name
            existing.parent_id = parent_id
            existing.updated_at_tick = now
            existing.locked = locked
            existing.visible = visible
            if z_index is not None:
                existing.z_index = z_index
            if props is not None:
                existing.props = deepcopy(props)
            return existing

        record = ObjectRecord(
            object_id=object_id or str(uuid4()),
            name=name,
            type_name=type_name,
            scene_attr_name=scene_attr_name,
            parent_id=parent_id,
            z_index=len(self._records) if z_index is None else z_index,
            props=deepcopy(props or {}),
            created_at_tick=now,
            updated_at_tick=now,
            locked=locked,
            visible=visible,
        )
        self._records[record.object_id] = record
        self._scene_name_to_id[scene_attr_name] = record.object_id
        return record

    def remove_by_scene_attr_name(self, scene_attr_name: str) -> ObjectRecord | None:
        object_id = self._scene_name_to_id.pop(scene_attr_name, None)
        if object_id is None:
            return None
        return self._records.pop(object_id, None)

    def rename_scene_attr_name(self, old_name: str, new_name: str) -> ObjectRecord:
        record = self.get_by_scene_attr_name(old_name)
        if record is None:
            raise KeyError(f"Unknown object name: {old_name}")
        if old_name == new_name:
            return record
        if self.has_scene_attr_name(new_name):
            raise ValueError(f"Object name already exists: {new_name}")

        del self._scene_name_to_id[old_name]
        self._scene_name_to_id[new_name] = record.object_id
        record.scene_attr_name = new_name
        record.name = new_name
        record.updated_at_tick = time()
        return record

    def update_props(self, scene_attr_name: str, **props: Any) -> ObjectRecord:
        record = self.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            raise KeyError(f"Unknown object name: {scene_attr_name}")

        record.props.update(props)
        record.updated_at_tick = time()
        return record

    def set_visibility(self, scene_attr_name: str, visible: bool) -> ObjectRecord:
        record = self.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            raise KeyError(f"Unknown object name: {scene_attr_name}")

        record.visible = visible
        record.updated_at_tick = time()
        return record

    def set_locked(self, scene_attr_name: str, locked: bool) -> ObjectRecord:
        record = self.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            raise KeyError(f"Unknown object name: {scene_attr_name}")

        record.locked = locked
        record.updated_at_tick = time()
        return record

    def set_z_index(self, scene_attr_name: str, z_index: int) -> ObjectRecord:
        record = self.get_by_scene_attr_name(scene_attr_name)
        if record is None:
            raise KeyError(f"Unknown object name: {scene_attr_name}")

        record.z_index = int(z_index)
        record.updated_at_tick = time()
        return record

    def snapshot(self) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self.all()]

    def load_snapshot(self, snapshot: list[dict[str, Any]]) -> None:
        self.clear()
        for payload in snapshot:
            record = ObjectRecord.from_dict(payload)
            self._records[record.object_id] = record
            self._scene_name_to_id[record.scene_attr_name] = record.object_id
