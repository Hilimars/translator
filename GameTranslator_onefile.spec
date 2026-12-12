# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（单文件版 / onefile，可选）。

产物：dist\\GameTranslator.exe
注意：单文件版每次启动要先自解压到 %TEMP%\\_MEIxxxx，启动慢 1–2 秒，
而且 PyInstaller 的引导程序会拒绝在"低完整性"等受限进程里创建该目录
（表现为 "Could not create temporary directory"）。遇到这种情况请改用目录版
GameTranslator.spec，或确保是在资源管理器里正常双击运行。

    pyinstaller --noconfirm --clean --distpath dist_onefile GameTranslator_onefile.spec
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
    a.binaries,
    a.datas,
    [],
    name="GameTranslator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
    uac_admin=False,
)
