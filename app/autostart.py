"""开机自启动：写入当前用户的注册表 Run 项（HKCU，不需要管理员）。"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QSettings

from .config import app_dir

log = logging.getLogger("translator.autostart")

RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "GameTranslator"


def launch_command() -> str:
    """自启动时执行的命令：已打包用 exe，源码运行用 pythonw + main.py。"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{app_dir() / "main.py"}" --minimized'


def _settings() -> QSettings:
    return QSettings(RUN_KEY, QSettings.Format.NativeFormat)


def is_enabled() -> bool:
    return bool(_settings().value(VALUE_NAME, ""))


def set_enabled(enabled: bool) -> tuple[bool, str]:
    """开启 / 关闭开机自启。返回 (是否成功, 错误信息)。"""
    s = _settings()
    try:
        if enabled:
            s.setValue(VALUE_NAME, launch_command())
        else:
            s.remove(VALUE_NAME)
        s.sync()
    except Exception as e:  # noqa: BLE001
        log.exception("写入开机自启失败")
        return False, str(e)
    if s.status() != QSettings.Status.NoError:
        return False, f"写入注册表失败（status={s.status()}）"
    log.info("开机自启已%s：%s", "开启" if enabled else "关闭", launch_command() if enabled else "")
    return True, ""
