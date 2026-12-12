"""游戏翻译助手 - 截图翻译 + 中文输入翻译。

导入 ``app`` 包时先执行 ``app.runtime.preload_system_icu()``，
确保在任何子模块导入 PySide6 之前，系统自带的 ICU 已经就位（见 runtime.py 说明）。
"""
from . import runtime as _runtime

__version__ = "0.1.0"
APP_NAME = "GameTranslator"
APP_TITLE = "游戏翻译助手"

_runtime.preload_system_icu()
