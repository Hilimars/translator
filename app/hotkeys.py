"""全局热键：Win32 RegisterHotKey + Qt 原生事件过滤器。

同时承担"单实例唤起"：第一个实例创建一个隐藏的 IPC 窗口，第二个实例启动时找到它并投递
WM_APP_ACTIVATE，让第一个实例把主界面显示出来（不依赖托盘图标）。
"""
from __future__ import annotations

import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

from .winutil import register_hotkey, unregister_hotkey

log = logging.getLogger("translator.hotkeys")

WM_HOTKEY = 0x0312
WM_APP_ACTIVATE = 0x8001            # WM_APP + 1：让已运行的实例显示主界面
WM_APP_QUIT = 0x8002                # WM_APP + 2：更高权限的新实例接管时，通知旧实例优雅退出
IPC_WINDOW_TITLE = "GameTranslatorIPC"  # 隐藏窗口的标题，供 FindWindow 查找
IPC_VERSION_PROPERTY = "GameTranslatorIPCVersion"
IPC_VERSION = 2  # 已支持当前的 Win32 热键注册与消息分发


class HotkeyManager(QObject, QAbstractNativeEventFilter):
    triggered = Signal(int)
    activateRequested = Signal()
    quitRequested = Signal()

    def __init__(self) -> None:
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self._ids: set[int] = set()
        self._ipc_hwnd = 0

    def install(self) -> None:
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self)

    def set_ipc_hwnd(self, hwnd: int) -> None:
        self._ipc_hwnd = int(hwnd or 0)

    def apply(self, specs: dict[int, str]) -> list[str]:
        """specs: {热键 id: 'alt+t'}，空字符串表示不启用。返回错误信息列表。"""
        self.clear()
        errors: list[str] = []
        for hotkey_id, spec in specs.items():
            if not spec:
                continue
            ok, err = register_hotkey(hotkey_id, spec, self._ipc_hwnd)
            if ok:
                self._ids.add(hotkey_id)
            else:
                errors.append(err)
                log.error(err)
        return errors

    def clear(self) -> None:
        for hotkey_id in list(self._ids):
            unregister_hotkey(hotkey_id, self._ipc_hwnd)
        self._ids.clear()

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        if (eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG")
                and message is not None and sys.platform == "win32"):
            try:
                msg = wintypes.MSG.from_address(int(message))
            except Exception:  # pragma: no cover
                return False, 0
            if int(msg.hWnd or 0) != self._ipc_hwnd:
                return False, 0
            if msg.message == WM_HOTKEY:
                hotkey_id = int(msg.wParam)
                if hotkey_id in self._ids:
                    self.triggered.emit(hotkey_id)
                    return True, 0
            elif msg.message == WM_APP_ACTIVATE and self._ipc_hwnd:
                self.activateRequested.emit()
                return True, 0
            elif msg.message == WM_APP_QUIT and self._ipc_hwnd:
                self.quitRequested.emit()
                return True, 0
        return False, 0
