#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PORTABLE_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

export MANIM_STUDIO_PORTABLE_ROOT="${PORTABLE_ROOT}"
exec "${PORTABLE_ROOT}/ManimStudioPortable" "$@"
