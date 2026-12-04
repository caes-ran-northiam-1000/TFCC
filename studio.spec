# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for TFCC Studio:  pyinstaller studio.spec
# Produces a single-folder app bundle including rama_shell_v4 and the tfcc package.

a = Analysis(
    ['studio.py'],
    pathex=[],
    binaries=[],
    datas=[('rama_shell_v4', 'rama_shell_v4'), ('tfcc', 'tfcc'), ('tfcc_core.py', '.')],
    hiddenimports=['youtube_transcript_api', 'tfcc.sources.youtube'],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TFCC Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='TFCCStudio',
)
