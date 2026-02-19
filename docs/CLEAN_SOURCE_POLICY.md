# Clean Source Policy

This repository is maintained as a clean source distribution.

## Excluded From Version Control

- Local virtual environments (`.venv`, `venv`)
- Test suites and local test artifacts
- Generated caches (`__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`)
- Local render outputs and media
- Local build outputs (`build/`, `dist/`)
- Packaged binaries (`*.AppImage`, installer outputs, zip archives)

## Included In Version Control

- Application source (`app/`)
- Packaging metadata/scripts (`packaging/`, `scripts/`)
- Release and attribution documentation (`docs/`)
- Minimal examples (`examples/`)

## Rationale

The repository should remain:
- easy to clone
- deterministic to build
- transparent about upstream origin and fork deltas
- free of machine-local or iterative artifacts
