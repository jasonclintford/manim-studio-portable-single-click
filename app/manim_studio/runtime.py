from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

PORTABLE_ROOT_ENV = "MANIM_STUDIO_PORTABLE_ROOT"
FFMPEG_BIN_ENV = "MANIM_STUDIO_FFMPEG_BIN"
TEX_BIN_DIR_ENV = "MANIM_STUDIO_TEX_BIN_DIR"


@dataclass(frozen=True)
class RuntimePaths:
    portable_root: Path | None
    ffmpeg_bin: Path | None
    tex_bin_dir: Path | None
    path_prefixes: tuple[Path, ...]


def _is_windows() -> bool:
    return os.name == "nt"


def _candidate_roots(portable_root: Path | None) -> list[Path]:
    if portable_root is None:
        return []
    return [
        portable_root,
        portable_root / "runtime",
        portable_root / "resources",
        portable_root / "bin",
    ]


def _find_first_existing(paths: Iterable[Path]) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return None


def _resolve_portable_root(cli_portable_root: str | None) -> Path | None:
    candidates: list[Path] = []
    if cli_portable_root:
        candidates.append(Path(cli_portable_root).expanduser().resolve())

    env_root = os.getenv(PORTABLE_ROOT_ENV)
    if env_root:
        candidates.append(Path(env_root).expanduser().resolve())

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)

    return _find_first_existing(candidates)


def _resolve_ffmpeg_bin(
    cli_ffmpeg_bin: str | None,
    portable_root: Path | None,
) -> Path | None:
    executable = "ffmpeg.exe" if _is_windows() else "ffmpeg"

    candidates: list[Path] = []
    if cli_ffmpeg_bin:
        candidates.append(Path(cli_ffmpeg_bin).expanduser().resolve())

    env_bin = os.getenv(FFMPEG_BIN_ENV)
    if env_bin:
        candidates.append(Path(env_bin).expanduser().resolve())

    for root in _candidate_roots(portable_root):
        candidates.extend(
            [
                root / "ffmpeg" / executable,
                root / "ffmpeg" / "bin" / executable,
                root / "ffmpeg" / "usr" / "bin" / executable,
                root / "bin" / executable,
                root / executable,
            ]
        )

    resolved = _find_first_existing(candidates)
    if resolved:
        return resolved

    system_ffmpeg = shutil.which("ffmpeg")
    return Path(system_ffmpeg).resolve() if system_ffmpeg else None


def _contains_tex_binary(directory: Path) -> bool:
    if not directory.exists() or not directory.is_dir():
        return False

    names = ["latex", "pdflatex"]
    if _is_windows():
        names = [f"{name}.exe" for name in names]

    return any((directory / name).exists() for name in names)


def _resolve_tex_bin_dir(
    cli_tex_bin_dir: str | None,
    portable_root: Path | None,
) -> Path | None:
    candidates: list[Path] = []
    if cli_tex_bin_dir:
        candidates.append(Path(cli_tex_bin_dir).expanduser().resolve())

    env_dir = os.getenv(TEX_BIN_DIR_ENV)
    if env_dir:
        candidates.append(Path(env_dir).expanduser().resolve())

    for root in _candidate_roots(portable_root):
        candidates.extend(
            [
                root / "tex" / "bin",
                root / "tinytex" / "bin",
                root / "TinyTeX" / "bin",
                root / "miktex" / "miktex" / "bin",
                root / "miktex" / "bin",
            ]
        )

        for pattern in (
            "tex/bin/**",
            "tinytex/bin/**",
            "TinyTeX/bin/**",
            "miktex/**/bin",
        ):
            candidates.extend(path for path in root.glob(pattern) if path.is_dir())

    for candidate in candidates:
        if _contains_tex_binary(candidate):
            return candidate

    for executable in ("latex", "pdflatex"):
        found = shutil.which(executable)
        if found:
            return Path(found).resolve().parent

    return None


def configure_runtime_paths(
    cli_portable_root: str | None = None,
    cli_ffmpeg_bin: str | None = None,
    cli_tex_bin_dir: str | None = None,
) -> RuntimePaths:
    portable_root = _resolve_portable_root(cli_portable_root)
    ffmpeg_bin = _resolve_ffmpeg_bin(cli_ffmpeg_bin, portable_root)
    tex_bin_dir = _resolve_tex_bin_dir(cli_tex_bin_dir, portable_root)

    path_prefixes: list[Path] = []

    if ffmpeg_bin:
        os.environ.setdefault("FFMPEG_BINARY", str(ffmpeg_bin))
        path_prefixes.append(ffmpeg_bin.parent)

    if tex_bin_dir:
        path_prefixes.append(tex_bin_dir)

    if path_prefixes:
        current = os.environ.get("PATH", "")
        merged = os.pathsep.join([*(str(path) for path in path_prefixes), current])
        os.environ["PATH"] = merged

    return RuntimePaths(
        portable_root=portable_root,
        ffmpeg_bin=ffmpeg_bin,
        tex_bin_dir=tex_bin_dir,
        path_prefixes=tuple(path_prefixes),
    )


def describe_missing_dependencies(runtime_paths: RuntimePaths) -> list[str]:
    missing: list[str] = []
    if runtime_paths.ffmpeg_bin is None:
        missing.append("ffmpeg")
    if runtime_paths.tex_bin_dir is None:
        missing.append("latex/pdflatex")
    return missing
