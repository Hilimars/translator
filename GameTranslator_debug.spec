# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 调试版（onedir + 控制台）：不需要自解压临时目录，错误直接显示在命令行。

    pyinstaller --noconfirm --clean --workpath build_debug --distpath dist_debug GameTranslator_debug.spec
"""
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve()  # noqa: F821
sys.path.insert(0, str(ROOT))
from tools.pyi_filters import filter_toc  # noqa: E402

icon = str(ROOT / "app.ico") if os.path.exists(ROOT / "app.ico") else None

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "app/assets/whale_pet/sprites"), "app/assets/whale_pet/sprites")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "unittest", "pydoc", "doctest", "test", "xmlrpc", "setuptools", "_pyrepl",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtMultimedia",
        "PySide6.QtNetwork", "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtSvg", "PySide6.QtXml",
        "PySide6.QtOpenGL", "PySide6.QtPrintSupport", "PySide6.QtDBus", "PySide6.QtDesigner",
        "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtNetworkAuth",
    ],
    noarchive=False,
)
a.pure = TOC([x for x in a.pure if x[0] != "sitecustomize"])
a.binaries = TOC(filter_toc(a.binaries))
a.datas = TOC(filter_toc(a.datas))

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GameTranslatorDebug",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
    uac_admin=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GameTranslatorDebug",
)
