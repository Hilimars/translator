"""运行环境修补：在导入 PySide6 之前处理 Windows 上的 DLL 冲突。"""
from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger("translator.runtime")

_done = False


def preload_system_icu() -> bool:
    """先按完整路径加载 Windows 自带的 ICU。

    背景：Qt 6.12+ 官方 Windows 二进制（PySide6 自带）链接的是系统 ICU
    （``System32\\icuuc.dll`` → ``icu.dll``，导出名不带版本后缀），wheel 里不再附带 ICU。
    而从 Anaconda/conda 环境创建的虚拟环境会把 ``<Anaconda>\\Library\\bin`` 注册进 DLL 搜索路径，
    且优先级高于 System32；里面那份 ICU 73 导出的是带 ``_73`` 后缀的符号，
    Qt6Core.dll 加载时就会报「DLL load failed: 找不到指定的程序」。
    先把系统那份按完整路径加载进来，加载器之后按名字找 icuuc.dll 时就会直接复用它。
    """
    global _done
    if _done or sys.platform != "win32":
        return _done
    _done = True
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(260)
        if not ctypes.windll.kernel32.GetSystemDirectoryW(buf, 260):
            return False
        loaded = False
        for name in ("icu.dll", "icuin.dll", "icuuc.dll"):
            path = os.path.join(buf.value, name)
            if os.path.exists(path):
                try:
                    ctypes.WinDLL(path)
                    loaded = True
                except OSError as e:  # pragma: no cover - 极少见
                    log.debug("预加载 %s 失败：%s", name, e)
        return loaded
    except Exception as e:  # noqa: BLE001 - 修补失败不应阻止启动
        log.debug("预加载系统 ICU 失败：%s", e)
        return False
