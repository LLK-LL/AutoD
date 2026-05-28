# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['clean_lsdyna_results_grid_gui_no_dynain.py'],
    pathex=[],
    binaries=[('D:\\Anaconda\\Library\\bin\\tcl86t.dll', '.'), ('D:\\Anaconda\\Library\\bin\\tk86t.dll', '.')],
    datas=[('D:\\Anaconda\\Library\\lib\\tcl8.6', 'tcl\\tcl8.6'), ('D:\\Anaconda\\Library\\lib\\tk8.6', 'tcl\\tk8.6')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AutoD',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['AutoD.ico'],
)
