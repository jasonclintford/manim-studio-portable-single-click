# Optional reference spec; build scripts currently use CLI flags directly.
from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None


manimpango_datas, manimpango_binaries, manimpango_hiddenimports = collect_all('manimpango')

a = Analysis(
    ['app/manim_studio_launcher.py'],
    pathex=['app'],
    binaries=manimpango_binaries,
    datas=collect_data_files('manim') + manimpango_datas,
    hiddenimports=['manim_studio', 'manim'] + manimpango_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ManimStudioPortable',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ManimStudioPortable',
)
