# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 ``dist/presence-client.exe``。

- 控制台程序：``init`` / ``run`` / ``status`` / ``autostart`` 都靠标准输出交互；
- 托盘依赖（pystray / Pillow）缺失时 client 会自动降级，打包时一并收集；
- 本地源码包（core 与 windows）通过 collect_submodules 全量收集，避免漏掉采集器。
"""

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = (
    collect_submodules("presence_client_core")
    + collect_submodules("presence_win")
    + ["pystray._win32"]
)

a = Analysis(
    ["launcher.py"],
    pathex=[".", "../core"],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="presence-client",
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
