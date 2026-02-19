from __future__ import annotations

import argparse
import sys
from pathlib import Path
from threading import Thread
from types import ModuleType

from .runtime import configure_runtime_paths, describe_missing_dependencies


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", help="The file to open")
    parser.add_argument("--scene", help="The scene to open")
    parser.add_argument("--plugins", nargs="*", help="The plugins to load")
    parser.add_argument("--timeout", type=float, help="The timeout in seconds")
    parser.add_argument(
        "--consider_studio_time",
        action="store_true",
        help="Whether to include studio wait time in generated code",
    )
    parser.add_argument(
        "--portable-root",
        help="Root directory with bundled runtime dependencies",
    )
    parser.add_argument(
        "--ffmpeg-bin",
        help="Explicit path to ffmpeg executable",
    )
    parser.add_argument(
        "--tex-bin-dir",
        help="Directory containing latex/pdflatex executables",
    )
    parser.add_argument(
        "--render-cli",
        nargs=argparse.REMAINDER,
        help=argparse.SUPPRESS,
    )
    return parser


def _run_render_cli(render_args: list[str]) -> int:
    from manim.cli.render.commands import render as manim_render_command

    try:
        manim_render_command.main(args=render_args, standalone_mode=False)
    except SystemExit as error:
        return int(error.code or 0)
    except Exception as error:
        print(
            f"Manim CLI render failed: {error.__class__.__name__}: {error}",
            file=sys.stderr,
        )
        return 1
    return 0


def _show_missing_dependencies_warning(missing: list[str], message_box_cls) -> None:
    if not missing:
        return

    dependency_list = "\n".join(f"- {name}" for name in missing)
    message_box_cls.warning(
        None,
        "Manim Studio Dependencies",
        "Some dependencies were not found. Certain features may fail.\n\n"
        f"Missing:\n{dependency_list}\n\n"
        "Fix by setting --portable-root/--ffmpeg-bin/--tex-bin-dir or the matching "
        "MANIM_STUDIO_* environment variables.",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    runtime_paths = configure_runtime_paths(
        cli_portable_root=args.portable_root,
        cli_ffmpeg_bin=args.ffmpeg_bin,
        cli_tex_bin_dir=args.tex_bin_dir,
    )

    if args.render_cli:
        return _run_render_cli(args.render_cli)

    from PyQt6.QtWidgets import QApplication, QMessageBox
    from manim import Scene, config

    from .api import ManimStudioAPI
    from .utils import import_from_file, import_module_by_name_or_path
    from .window import Window

    if args.scene and not args.file:
        raise ValueError("You must provide --file when using --scene")

    if args.consider_studio_time:
        ManimStudioAPI.consider_studio_time = True

    path_to_file = Path(args.file) if args.file else None
    module = import_from_file(path_to_file) if path_to_file else None

    scene_class: type[Scene] = getattr(module, args.scene) if module else Scene

    plugins = args.plugins or []
    plugin_modules: list[ModuleType] = [
        import_module_by_name_or_path(plugin) for plugin in plugins
    ]

    config.write_to_movie = False

    app = QApplication([])
    missing_dependencies = describe_missing_dependencies(runtime_paths)
    _show_missing_dependencies_warning(missing_dependencies, QMessageBox)

    screen = app.primaryScreen()
    if screen is None:
        window_size_as_tuple = (1280, 720)
    else:
        window_size = screen.size()
        window_size_as_tuple = (window_size.width(), window_size.height())

    ManimStudioAPI.enabled = True
    scene = scene_class()
    ManimStudioAPI(scene, module, path_to_file, plugin_modules, args.timeout)

    window = Window(window_size_as_tuple, ManimStudioAPI.scene)
    scene.code = None

    if hasattr(scene, "setup_deepness"):
        scene.setup_deepness()

    thread = Thread(target=scene.render, daemon=True)
    thread.start()

    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
