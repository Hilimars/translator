"""PyInstaller 打包时的产物过滤（供各个 .spec 共用）。

本程序只用到 PySide6 的 QtCore / QtGui / QtWidgets 以及少量插件，但 PyInstaller 的 Qt 钩子
会把 Quick / Qml / Network / Pdf / 软件 OpenGL 等一大堆用不到的 DLL 和插件收进来（多出约 50MB）。
这里按"白名单 + 明确的黑名单"过滤。被剔除的模块都经过导入表核对，不是 Core/Gui/Widgets 的依赖。

TOC 里的目标路径形如 ``PySide6\\plugins\\platforms\\qwindows.dll``（Windows 反斜杠、混合大小写），
比较前统一归一化成小写 + 正斜杠。
"""
from __future__ import annotations


def _norm(dest: str) -> str:
    return dest.replace("\\", "/").lower()


# 允许打包的 PySide6 扩展模块（小写）
_KEEP_PYSIDE_PYD = {"qtcore.pyd", "qtgui.pyd", "qtwidgets.pyd"}

# 明确不需要的 Qt 模块 DLL（按文件名前缀，小写）
_DROP_QT_PREFIXES = tuple(p.lower() for p in (
    "Qt6Quick", "Qt6Qml", "Qt6Network", "Qt6OpenGL", "Qt6Pdf", "Qt6Sql", "Qt6Svg", "Qt6Xml",
    "Qt6VirtualKeyboard", "Qt6DBus", "Qt6Designer", "Qt6PrintSupport", "Qt6Concurrent", "Qt6Multimedia",
    "Qt6WebEngine", "Qt6RemoteObjects", "Qt6Scxml", "Qt6Sensors", "Qt6SerialPort", "Qt6Test", "Qt6Positioning",
    "Qt6Location", "Qt6Bluetooth", "Qt6Nfc", "Qt6WebSockets", "Qt6WebChannel", "Qt6HttpServer", "Qt6SpatialAudio",
    "Qt6StateMachine", "Qt6UiTools", "Qt6Help", "Qt6Charts", "Qt6DataVisualization", "Qt6NetworkAuth",
    "Qt6Asyncio", "Qt6Labs", "Qt6UiPlugin", "Qt6ShaderTools", "Qt6SparseMatrix", "Qt6HxCore",
    "Qt6Quick3D", "Qt6QuickWidgets", "Qt6QuickEffects", "Qt6QuickLayouts", "Qt6QuickTemplates", "Qt6QuickControls2",
))
_DROP_FILES = {"opengl32sw.dll", "qtnetwork.dll", "pyside6qml.abi3.dll", "qt6pdf.dll"}

# 不需要的插件目录 / 资源目录（相对 _internal）
_DROP_DIR_PREFIXES = tuple(p.lower() for p in (
    "PySide6/plugins/networkinformation/", "PySide6/plugins/tls/", "PySide6/plugins/qmltooling/",
    "PySide6/plugins/position/", "PySide6/plugins/multimedia/", "PySide6/plugins/sceneparsers/",
    "PySide6/plugins/sensors/", "PySide6/plugins/sqldrivers/", "PySide6/plugins/webview/",
    "PySide6/plugins/virtualkeyboard/", "PySide6/plugins/canbus/", "PySide6/plugins/gamepads/",
    "PySide6/plugins/grpc/", "PySide6/plugins/texttospeech/", "PySide6/plugins/geometryloaders/",
    "PySide6/plugins/renderplugins/", "PySide6/plugins/scenegraph/", "PySide6/plugins/accessiblebridge/",
    "PySide6/plugins/egldeviceintegrations/",
    # Windows 上的输入法由 qwindows 平台插件内置的 TSF 上下文处理；这里的插件是 IBus/Fcitx/虚拟键盘用的
    "PySide6/plugins/platforminputcontexts/",
    "PySide6/qml/", "PySide6/include/", "PySide6/glue/",
    "PySide6/typesystems/", "PySide6/metatypes/", "PySide6/scripts/", "PySide6/resources/", "PySide6/Qt/",
    "PySide6/lib/",
))
_DROP_PLUGIN_FILES = {
    "qpdf.dll",                   # imageformats，依赖 Qt6Pdf
    "qsvg.dll", "qsvgicon.dll",   # 依赖 Qt6Svg
    "qminimal.dll", "qminimalwgl.dll", "qoffscreen.dll", "qvnc.dll",  # 非 Windows 原生平台插件
}

# Qt 自带翻译只保留简体中文（QMessageBox 的按钮等会用到）
_KEEP_TRANSLATIONS = {"qtbase_zh_cn.qm", "qt_zh_cn.qm"}


def keep_entry(dest_name: str) -> bool:
    """PySide6 下的 TOC 条目是否保留。"""
    name = _norm(dest_name)
    folder, _, base = name.rpartition("/")
    folder = folder + "/" if folder else ""

    if base in _DROP_FILES:
        return False
    if base.startswith(_DROP_QT_PREFIXES):
        return False
    if any(name.startswith(p) for p in _DROP_DIR_PREFIXES):
        return False
    if folder.startswith("pyside6/plugins/") and base in _DROP_PLUGIN_FILES:
        return False
    if folder == "pyside6/" and base.endswith(".pyd") and base not in _KEEP_PYSIDE_PYD:
        return False
    if folder == "pyside6/translations/" and base.endswith(".qm") and base not in _KEEP_TRANSLATIONS:
        return False
    return True


_ICU = ("icu.dll", "icuin.dll", "icuuc.dll", "icudt.dll")


def keep_bin(dest_name: str) -> bool:
    """任意 TOC 条目（目标相对路径）是否保留。"""
    low = _norm(dest_name)
    if low.rsplit("/", 1)[-1] in _ICU:
        return False  # Qt 6.12+ 链接系统 ICU；conda 环境里那份符号不兼容，必须剔除
    if low.startswith("pyside6/") and not keep_entry(dest_name):
        return False
    return True


def filter_toc(toc):
    """过滤 PyInstaller 的 a.binaries / a.datas（TOC 为 (dest, src, kind) 三元组序列）。"""
    return [entry for entry in toc if keep_bin(entry[0])]
