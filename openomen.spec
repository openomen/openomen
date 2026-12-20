# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['openomen'],
    pathex=['src'],
    binaries=[],
    # The daemon's systemd unit, D-Bus and polkit files: `openomen daemon install` writes them.
    datas=[('src/openomen/daemon/files', 'openomen/daemon/files')],
    # `openomen daemon` imports these inside functions; list them so they're
    # always in the binary (the release job pip-installs jeepney).
    hiddenimports=['openomen.daemon.service', 'openomen.daemon.client', 'openomen.daemon.install',
                   'jeepney.io.asyncio', 'jeepney.io.blocking'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The CLI never uses Qt. The release job installs PySide6 for the GUI build,
    # so keep it (and the GUI package) out of this binary explicitly.
    excludes=['PySide6', 'shiboken6', 'openomen.gui', 'tkinter'],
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
    name='openomen',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
