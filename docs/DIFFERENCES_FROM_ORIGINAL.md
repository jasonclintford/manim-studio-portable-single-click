# Differences From Original Manim Studio

This document summarizes how this fork differs from the upstream project (`MathItYT/manim-studio`).

## Runtime And Portability

- Updated runtime compatibility for **Manim CE 0.19.2**.
- Added portable runtime discovery for bundled tools:
  - FFmpeg binary path resolution
  - TeX binary directory resolution
- Added CLI/runtime overrides:
  - `--portable-root`
  - `--ffmpeg-bin`
  - `--tex-bin-dir`
  - `MANIM_STUDIO_PORTABLE_ROOT`
  - `MANIM_STUDIO_FFMPEG_BIN`
  - `MANIM_STUDIO_TEX_BIN_DIR`

## Packaging

- Added one-click Linux packaging to **AppImage**.
- Added Windows packaging scripts for portable bundle + installer.
- Added GitHub release workflow suitable for attaching platform binaries.

## Editor And Animation Workflow

- Added scene object tree and improved object management.
- Added property inspector for post-placement transform editing.
- Added keyframe timeline panel with easing and durations.
- Added animation catalog/effects browser.
- Added dedicated animation tracking surfaces:
  - global animation timeline view
  - per-object animation tracking/removal section
  - compounded duration visibility
- Added preview/reset controls and render option controls.
- Added layered object ordering controls in the UI.
- Added persistent generated-code visibility in the editor area.

## Stability And UX Improvements

- Naming flow hardening to avoid object/scene crashes.
- Improved animation registration/removal consistency.
- Fixed plugin action binding behavior.
- Safer undo/redo and history synchronization behavior.
- Render pipeline safety checks and better progress handling.
