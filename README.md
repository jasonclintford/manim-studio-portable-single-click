# Manim Studio Portable

Portable desktop distribution of Manim Studio with one-click packaging targets for:
- Linux AppImage
- Windows executable/installer

This fork tracks **Manim Community Edition 0.19.2** and adds modern editor and portability improvements on top of the original Manim Studio project.

## Upstream Credit

This project is based on the original **Manim Studio** by **MathItYT**:
- Upstream repository: `https://github.com/MathItYT/manim-studio`
- Upstream commit baseline: `fcd4496a64255a8dd6e91303d1000e9781ba6957`

See:
- `docs/UPSTREAM_ATTRIBUTION.md`
- `docs/DIFFERENCES_FROM_ORIGINAL.md`

## What Is Different In This Fork

Key differences from the original project include:
- Compatibility update to Manim CE `0.19.2`.
- Linux AppImage and Windows packaging workflow.
- Portable runtime resolution for external binaries (FFmpeg/TeX).
- Expanded editor workflow:
  - object tree and inspector
  - post-placement transform editing
  - keyframe/timeline controls
  - animation browser and tracking panels
  - preview and render quality-of-life controls
- Stability fixes for naming, animation registration, and render flow.

Full list: `docs/DIFFERENCES_FROM_ORIGINAL.md`.

## Repository Layout

- `app/`: application source code
- `scripts/`: local build scripts for Linux and Windows artifacts
- `packaging/`: AppImage and installer metadata/assets
- `examples/`: sample scenes/plugins
- `docs/`: release, attribution, and maintenance documentation

This repository intentionally excludes local test/build caches and generated binaries. See `docs/CLEAN_SOURCE_POLICY.md`.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
manim-studio
```

Open a specific scene:

```bash
manim-studio --file examples/hello_world.py --scene HelloWorld
```

## Portable Runtime Options

Optional runtime overrides:

```bash
manim-studio \
  --portable-root ./runtime \
  --ffmpeg-bin ./runtime/ffmpeg/bin/ffmpeg \
  --tex-bin-dir ./runtime/TinyTeX/bin/x86_64-linux
```

Equivalent environment variables:
- `MANIM_STUDIO_PORTABLE_ROOT`
- `MANIM_STUDIO_FFMPEG_BIN`
- `MANIM_STUDIO_TEX_BIN_DIR`

## Build Artifacts

Linux AppImage:

```bash
bash scripts/build_linux_appimage.sh
```

Windows bundle/installer:

```powershell
pwsh -File scripts/build_windows.ps1
```

Detailed release process: `docs/BUILD_AND_RELEASE.md`.
