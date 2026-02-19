#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${REPO_ROOT}/.venv-build-linux"
PYINSTALLER_DIST="${REPO_ROOT}/dist/ManimStudioPortable"
APPDIR="${REPO_ROOT}/build/linux/AppDir"
LINUX_DIST_DIR="${REPO_ROOT}/dist/linux"
RUNTIME_BUNDLE="${REPO_ROOT}/runtime/linux"
TOOLS_DIR="${REPO_ROOT}/build/tools"

mkdir -p "${LINUX_DIST_DIR}" "${TOOLS_DIR}" "${REPO_ROOT}/build/linux"

if ! command -v pkg-config >/dev/null 2>&1; then
  echo "Missing dependency: pkg-config"
  echo "Install: sudo apt-get install -y pkg-config libcairo2-dev libpango1.0-dev pango1.0-tools"
  exit 1
fi

if ! pkg-config --exists pangocairo; then
  echo "Missing dependency: pangocairo development files"
  echo "Install: sudo apt-get install -y libcairo2-dev libpango1.0-dev pango1.0-tools"
  exit 1
fi

if [[ ! -d "${VENV_DIR}" ]]; then
  python3 -m venv "${VENV_DIR}"
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/pip" install ".[build]"

pushd "${REPO_ROOT}" >/dev/null
"${VENV_DIR}/bin/pyinstaller" \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name ManimStudioPortable \
  --paths "${REPO_ROOT}/app" \
  --collect-submodules manim \
  --collect-submodules manim_studio \
  --collect-all manimpango \
  --collect-data manim \
  --copy-metadata manim \
  --copy-metadata ManimPango \
  app/manim_studio_launcher.py
popd >/dev/null

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/lib/manim-studio" "${APPDIR}/usr/bin" "${APPDIR}/usr/share/applications"
cp -a "${PYINSTALLER_DIST}/." "${APPDIR}/usr/lib/manim-studio/"

if [[ -d "${RUNTIME_BUNDLE}" ]]; then
  cp -a "${RUNTIME_BUNDLE}" "${APPDIR}/usr/lib/manim-studio/runtime"
fi

install -m 0755 "${REPO_ROOT}/packaging/linux/AppRun" "${APPDIR}/AppRun"
install -m 0644 "${REPO_ROOT}/packaging/linux/manim-studio.desktop" "${APPDIR}/manim-studio.desktop"
if [[ -f "${REPO_ROOT}/packaging/linux/manim-studio.png" ]]; then
  install -m 0644 "${REPO_ROOT}/packaging/linux/manim-studio.png" "${APPDIR}/manim-studio.png"
  mkdir -p "${APPDIR}/usr/share/icons/hicolor/256x256/apps"
  install -m 0644 "${REPO_ROOT}/packaging/linux/manim-studio.png" "${APPDIR}/usr/share/icons/hicolor/256x256/apps/manim-studio.png"
fi
ln -sf "../lib/manim-studio/ManimStudioPortable" "${APPDIR}/usr/bin/manim-studio"

LINUXDEPLOY="${TOOLS_DIR}/linuxdeploy-x86_64.AppImage"
APPIMAGETOOL="${TOOLS_DIR}/appimagetool-x86_64.AppImage"

if [[ ! -x "${LINUXDEPLOY}" ]]; then
  curl -L -o "${LINUXDEPLOY}" "https://github.com/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage"
  chmod +x "${LINUXDEPLOY}"
fi

if [[ ! -x "${APPIMAGETOOL}" ]]; then
  curl -L -o "${APPIMAGETOOL}" "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
  chmod +x "${APPIMAGETOOL}"
fi

export ARCH=x86_64
export APPIMAGE_EXTRACT_AND_RUN=1
set +e
"${LINUXDEPLOY}" --appdir "${APPDIR}" --output appimage --desktop-file "${APPDIR}/manim-studio.desktop"
LINUXDEPLOY_EXIT=$?
set -e

if [[ ${LINUXDEPLOY_EXIT} -ne 0 ]]; then
  echo "linuxdeploy failed with exit code ${LINUXDEPLOY_EXIT}; falling back to appimagetool."
fi

APPIMAGE_CANDIDATE="${REPO_ROOT}/ManimStudioPortable-x86_64.AppImage"
if [[ ${LINUXDEPLOY_EXIT} -ne 0 || ! -f "${APPIMAGE_CANDIDATE}" ]]; then
  # Fallback to explicit appimagetool if linuxdeploy did not emit output.
  "${APPIMAGETOOL}" "${APPDIR}" "${APPIMAGE_CANDIDATE}"
fi

mv -f "${APPIMAGE_CANDIDATE}" "${LINUX_DIST_DIR}/ManimStudioPortable-x86_64.AppImage"
chmod +x "${LINUX_DIST_DIR}/ManimStudioPortable-x86_64.AppImage"

echo "Created ${LINUX_DIST_DIR}/ManimStudioPortable-x86_64.AppImage"
