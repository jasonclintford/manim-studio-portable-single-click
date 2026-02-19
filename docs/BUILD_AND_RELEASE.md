# Build And Release

This runbook describes how to build and publish binaries for this fork.

## Prerequisites

- GitHub CLI authenticated (`gh auth status`).
- Python `3.11+` available.
- Linux builds: Ubuntu 22.04+ or compatible Debian-based host.

Linux package prerequisites:

```bash
sudo apt-get update
FUSE_PKG=libfuse2
if ! apt-cache show "${FUSE_PKG}" >/dev/null 2>&1; then
  FUSE_PKG=libfuse2t64
fi
sudo apt-get install -y ffmpeg libcairo2-dev libpango1.0-dev pkg-config pango1.0-tools "${FUSE_PKG}"
```

## Build Linux AppImage

```bash
bash scripts/build_linux_appimage.sh
```

Expected output:
- `dist/linux/ManimStudioPortable-x86_64.AppImage`

## Build Windows Bundle/Installer

```powershell
pwsh -File scripts/build_windows.ps1
```

Expected outputs:
- `dist/windows/ManimStudioPortableSetup.exe` (if Inno Setup is installed)
- `dist/windows/ManimStudioPortable.zip` (fallback portable archive)

## Publish GitHub Release With AppImage

From repository root:

```bash
TAG=v0.9.0
APPIMAGE=dist/linux/ManimStudioPortable-x86_64.AppImage

sha256sum "$APPIMAGE" > SHA256SUMS.txt
git tag "$TAG"
git push origin "$TAG"

gh release create "$TAG" \
  --title "Manim Studio Portable $TAG" \
  --notes-file docs/RELEASE_NOTES_v0.9.0.md \
  "$APPIMAGE" \
  SHA256SUMS.txt
```

Cleanup:

```bash
rm -f SHA256SUMS.txt
```
