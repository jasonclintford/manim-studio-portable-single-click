from __future__ import annotations

from pathlib import Path
import shutil
from uuid import uuid4


class AssetManager:
    """Copies imported assets into a managed project directory."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.images_dir = self.root_dir / "images"
        self.images_dir.mkdir(parents=True, exist_ok=True)

    def import_image(self, source_path: Path) -> tuple[Path, Path]:
        if not source_path.exists():
            raise FileNotFoundError(source_path)

        suffix = source_path.suffix.lower() or ".png"
        safe_stem = source_path.stem.strip().replace(" ", "_") or "image"
        destination = self.images_dir / f"{safe_stem}_{uuid4().hex[:8]}{suffix}"
        shutil.copy2(source_path, destination)
        return destination, destination.relative_to(self.root_dir)

