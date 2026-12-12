"""构建期专用：通过 PYTHONPATH 注入 PyInstaller 的隔离子进程。

PyInstaller 收集 Qt 插件前会在子进程里 import PySide6.QtCore 读取 Qt 库信息；
在 Anaconda/conda 创建的虚拟环境里这一步会撞上系统 ICU 被 conda 自带 ICU 遮挡的问题
（见 app/runtime.py），导致 Qt 平台插件没有被收集进 exe。
build.bat / 构建脚本把本目录加到 PYTHONPATH 即可让子进程也先预加载系统 ICU。
"""
import ctypes
import os
import sys

if sys.platform == "win32":
    try:
        _buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.kernel32.GetSystemDirectoryW(_buf, 260):
            for _name in ("icu.dll", "icuin.dll", "icuuc.dll"):
                _path = os.path.join(_buf.value, _name)
                if os.path.exists(_path):
                    ctypes.WinDLL(_path)
    except Exception:
        pass

# 让 PyInstaller 的隔离进程提前导入 dxcam / comtypes，这样 comtypes.gen 生成物能被打进包里
try:
    import dxcam  # noqa: F401,E402
    import comtypes.client  # noqa: F401,E402
    import numpy  # noqa: F401,E402
except Exception:  # noqa: BLE001
    pass
