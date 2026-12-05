# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for TFCC Studio:  pyinstaller studio.spec
# Produces a single-folder app bundle including rama_shell_v5 and the TFCC packages.

a = Analysis(
    ['studio.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('rama_shell_v5', 'rama_shell_v5'),
        ('tfcc', 'tfcc'),
        ('aikit', 'aikit'),
        ('components', 'components'),
        ('RamaVRIECanvas', 'RamaVRIECanvas'),
        ('workspaces', 'workspaces'),
        ('manas_notes', 'manas_notes'),
        ('tfcc_core.py', '.'),
    ],
    hiddenimports=[
        'youtube_transcript_api',
        'tfcc.sources.youtube',
        'tfcc.sources.ytdlp',
        'tfcc.sources.audio',
    ],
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
