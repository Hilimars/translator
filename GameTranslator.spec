# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（目录版 / onedir，推荐）。

产物：dist\\GameTranslator\\GameTranslator.exe + 同目录下的 _internal\\
把整个 GameTranslator 文件夹拷走即可；启动不需要自解压临时目录，秒开。

    pyinstaller --noconfirm --clean GameTranslator.spec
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
    hiddenimports=["dxcam", "comtypes", "comtypes.client", "comtypes.gen", "numpy"],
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

# 构建期通过 PYTHONPATH 注入的 sitecustomize 不能进包
a.pure = TOC([x for x in a.pure if x[0] != "sitecustomize"])
# 剔除用不到的 Qt 模块 / 插件 / conda 的 ICU（见 tools/pyi_filters.py）
a.binaries = TOC(filter_toc(a.binaries))
a.datas = TOC(filter_toc(a.datas))

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GameTranslator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # 不弹黑窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
    uac_admin=False,        # 游戏以管理员运行时，可手动右键「以管理员身份运行」
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GameTranslator",
)
