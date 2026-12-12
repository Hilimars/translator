"""Win32 工具层：全局热键、前台窗口、模拟键入/粘贴、剪贴板、窗口防截屏。

全部基于 ctypes 调用系统 API，不依赖 Qt，便于单独测试。
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
from ctypes import wintypes

log = logging.getLogger("translator.winutil")

IS_WINDOWS = sys.platform == "win32"

# ---- 常量 ----
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MAPVK_VK_TO_VSC = 0x0000
SW_RESTORE = 9

VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_V = 0x56
VK_LCONTROL = 0xA2

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_PASTE = 0x0302

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ASFW_ANY = 0xFFFFFFFF

_SHELL_WINDOW_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "Progman",
    "WorkerW",
}

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
WDA_EXCLUDEFROMCAPTURE = 0x00000011

# 扫描码是扩展键的虚拟键（方向键、Ins/Del/Home/End/PgUp/PgDn、右 Ctrl/Alt、Numpad 回车等）
_EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x90, 0xA3, 0xA5}

VK_NAMES: dict[str, int] = {
    "space": 0x20, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "backspace": 0x08,
    "esc": 0x1B, "escape": 0x1B, "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "prior": 0x21, "next": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "snapshot": 0x2C, "pause": 0x13, "capslock": 0x14, "numlock": 0x90,
    "`": 0xC0, "~": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}
for _i in range(10):
    VK_NAMES[f"numpad{_i}"] = 0x60 + _i
VK_DISPLAY: dict[int, str] = {
    0x20: "Space", 0x09: "Tab", 0x0D: "Enter", 0x08: "Backspace", 0x1B: "Esc",
    0x2D: "Insert", 0x2E: "Delete", 0x24: "Home", 0x23: "End", 0x21: "PageUp", 0x22: "PageDown",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "PrtSc", 0xC0: "`", 0xBD: "-", 0xBB: "=",
    0xDB: "[", 0xDD: "]", 0xDC: "\\", 0xBA: ";", 0xDE: "'", 0xBC: ",", 0xBE: ".", 0xBF: "/",
}

_MODIFIERS = {
    "alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT,
    "win": MOD_WIN, "super": MOD_WIN, "meta": MOD_WIN,
}
_MOD_DISPLAY = [(MOD_WIN, "Win"), (MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift")]

# ---- ctypes 绑定 ----
if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = (("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR))

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = (("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR))

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = (("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD))

    class _INPUT_UNION(ctypes.Union):
        _fields_ = (("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT))

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = (("type", wintypes.DWORD), ("u", _INPUT_UNION))

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = (
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hwndActive", wintypes.HWND),
            ("hwndFocus", wintypes.HWND),
            ("hwndCapture", wintypes.HWND),
            ("hwndMenuOwner", wintypes.HWND),
            ("hwndMoveSize", wintypes.HWND),
            ("hwndCaret", wintypes.HWND),
            ("rcCaret", wintypes.RECT),
        )

    class MONITORINFO(ctypes.Structure):
        _fields_ = (("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD))


    user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.ClipCursor.argtypes = (ctypes.POINTER(wintypes.RECT),)
    user32.ClipCursor.restype = wintypes.BOOL
    user32.AllowSetForegroundWindow.argtypes = (wintypes.DWORD,)
    user32.AllowSetForegroundWindow.restype = wintypes.BOOL
    user32.IsWindow.argtypes = (wintypes.HWND,)
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetClipboardSequenceNumber.argtypes = ()
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.ShowWindow.restype = wintypes.BOOL
    user32.IsIconic.argtypes = (wintypes.HWND,)
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = (wintypes.HWND,)
    user32.IsZoomed.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(MONITORINFO))
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT)
    user32.SetWindowPos.restype = wintypes.BOOL
    dwmapi.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD,
                                            ctypes.c_void_p, wintypes.DWORD)
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    dwmapi.DwmFlush.argtypes = ()
    dwmapi.DwmFlush.restype = ctypes.c_long
    user32.BringWindowToTop.argtypes = (wintypes.HWND,)
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.FindWindowW.restype = wintypes.HWND
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.PostMessageW.restype = wintypes.BOOL
    user32.SwitchToThisWindow.argtypes = (wintypes.HWND, wintypes.BOOL)
    user32.SwitchToThisWindow.restype = None
    user32.SetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    user32.SetWindowTextW.restype = wintypes.BOOL
    user32.SetPropW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE)
    user32.SetPropW.restype = wintypes.BOOL
    user32.GetPropW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    user32.GetPropW.restype = wintypes.HANDLE
    user32.RemovePropW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    user32.RemovePropW.restype = wintypes.HANDLE
    user32.EnumWindows.argtypes = (ctypes.c_void_p, wintypes.LPARAM)
    user32.EnumWindows.restype = wintypes.BOOL
    user32.SetFocus.argtypes = (wintypes.HWND,)
    user32.SetFocus.restype = wintypes.HWND
    user32.GetFocus.restype = wintypes.HWND
    user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(GUITHREADINFO))
    user32.GetGUIThreadInfo.restype = wintypes.BOOL
    user32.OpenClipboard.argtypes = (wintypes.HWND,)
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = ()
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = ()
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = (wintypes.UINT,)
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)


# ====================== 热键 ======================
def key_to_vk(name: str) -> int:
    """把键名（q / 1 / f5 / space ...）转成虚拟键码。"""
    n = name.strip().lower()
    if n.startswith("f") and n[1:].isdigit():
        num = int(n[1:])
        if 1 <= num <= 24:
            return 0x70 + num - 1
    if len(n) == 1:
        if n.isalpha() and n.isascii():
            return ord(n.upper())
        if n.isdigit():
            return ord(n)
    if n in VK_NAMES:
        return VK_NAMES[n]
    raise ValueError(f"无法识别的按键：{name!r}")


def vk_to_spec(vk: int) -> str:
    """虚拟键码 → 配置文件里用的规范键名（能被 key_to_vk 解析回去）。"""
    if 0x41 <= vk <= 0x5A:
        return chr(vk).lower()
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x70 + 1}"
    return _VK_CANON.get(vk, f"vk_{vk:02x}")


def vk_to_display(vk: int) -> str:
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x70 + 1}"
    return VK_DISPLAY.get(vk, f"VK_{vk:02X}")


_VK_CANON: dict[int, str] = {}
for _name, _vk in VK_NAMES.items():
    _VK_CANON.setdefault(_vk, _name)
VK_NAMES.update({"vk_%02x" % vk: vk for vk in range(0x100)})  # 兜底：任意虚拟键码

_QT_KEY_TO_VK: dict[int, int] = {}
for _i in range(26):
    _QT_KEY_TO_VK[0x41 + _i] = 0x41 + _i  # Qt.Key_A = 0x41
for _i in range(10):
    _QT_KEY_TO_VK[0x30 + _i] = 0x30 + _i  # Qt.Key_0 = 0x30
for _i in range(24):
    _QT_KEY_TO_VK[0x01000030 + _i] = 0x70 + _i  # Qt.Key_F1 = 0x01000030
_QT_KEY_TO_VK.update({
    0x01000004: 0x0D,  # Enter
    0x01000005: 0x0D,  # Return
    0x01000000: 0x1B,  # Escape
    0x20: 0x20, 0x09: 0x09, 0x08: 0x08,  # Space Tab Backspace
    0x01000006: 0x2E,  # Delete
    0x01000007: 0x23, 0x01000008: 0x23,  # End
    0x01000010: 0x24, 0x01000011: 0x24,  # Home
    0x01000012: 0x21, 0x01000013: 0x22,  # PageUp / PageDown
    0x01000014: 0x2D, 0x01000015: 0x2D,  # Insert
    0x01000016: 0x25, 0x01000017: 0x26, 0x01000018: 0x27, 0x01000019: 0x28,  # ← ↑ → ↓
    0x0100001F: 0x2C,  # PrintScreen
    0x60: 0xC0, 0x2D: 0xBD, 0x3D: 0xBB, 0x5B: 0xDB, 0x5D: 0xDD, 0x5C: 0xDC,  # ` - = [ ] \
    0x3B: 0xBA, 0x27: 0xDE, 0x2C: 0xBC, 0x2E: 0xBE, 0x2F: 0xBF,  # ; ' , . /
})


def qt_key_to_vk(key: int) -> int:
    """Qt.Key → 虚拟键码（nativeVirtualKey 为空时的兜底）。"""
    return _QT_KEY_TO_VK.get(int(key), 0)


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+q' -> (修饰键掩码, 虚拟键码)。顺序无关，必须有且仅有一个主键。"""
    parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
    mods = 0
    vk: int | None = None
    for p in parts:
        if p in _MODIFIERS:
            mods |= _MODIFIERS[p]
        elif vk is None:
            vk = key_to_vk(p)
        else:
            raise ValueError(f"快捷键只能有一个主键：{spec!r}")
    if vk is None:
        raise ValueError(f"快捷键缺少主键：{spec!r}")
    return mods, vk


def hotkey_display(spec: str) -> str:
    try:
        mods, vk = parse_hotkey(spec)
    except ValueError:
        return spec or "（未设置）"
    text = " + ".join(name for mask, name in _MOD_DISPLAY if mods & mask)
    key = vk_to_display(vk)
    return f"{text} + {key}" if text else key


def hotkey_is_available(spec: str) -> bool:
    """临时注册一下，判断快捷键是否被其它程序占用（或本身不合法）。"""
    if not IS_WINDOWS:
        return True
    try:
        mods, vk = parse_hotkey(spec)
    except ValueError:
        return False
    probe_id = 0xBFFF
    ok = user32.RegisterHotKey(None, probe_id, mods | MOD_NOREPEAT, vk)
    if ok:
        user32.UnregisterHotKey(None, probe_id)
    return bool(ok)


def register_hotkey(hotkey_id: int, spec: str, hwnd: int = 0) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "仅支持 Windows"
    try:
        mods, vk = parse_hotkey(spec)
    except ValueError as e:
        return False, str(e)
    if user32.RegisterHotKey(hwnd or None, hotkey_id, mods | MOD_NOREPEAT, vk):
        return True, ""
    err = ctypes.get_last_error()
    if err == 1409:  # ERROR_HOTKEY_ALREADY_REGISTERED
        return False, f"快捷键 {hotkey_display(spec)} 已被其它程序占用，请换一个"
    return False, f"注册快捷键 {hotkey_display(spec)} 失败（错误码 {err}）"


def unregister_hotkey(hotkey_id: int, hwnd: int = 0) -> None:
    if IS_WINDOWS:
        user32.UnregisterHotKey(hwnd or None, hotkey_id)


# ====================== 前台窗口 ======================
def get_foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0) if IS_WINDOWS else 0


def release_cursor_clip() -> None:
    """框选窗口取得前台后，解除游戏可能遗留的光标范围限制。"""
    if IS_WINDOWS:
        user32.ClipCursor(None)


def is_window_valid(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and user32.IsWindow(hwnd))


def get_window_pid(hwnd: int) -> int:
    if not IS_WINDOWS or not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def is_own_window(hwnd: int) -> bool:
    return bool(hwnd) and get_window_pid(hwnd) == os.getpid()


def get_window_class(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    n = user32.GetClassNameW(hwnd, buf, len(buf))
    return buf.value[:n] if n > 0 else ""


def is_shell_window(hwnd: int) -> bool:
    return get_window_class(hwnd) in _SHELL_WINDOW_CLASSES


def covers_monitor(window: tuple[int, int, int, int], monitor: tuple[int, int, int, int],
                   work: tuple[int, int, int, int], *, maximized_with_frame: bool) -> bool:
    """几何坐标均为物理像素，允许 DWM 边缘有 1 像素的取整误差。"""
    if maximized_with_frame and all(abs(a - b) <= 1 for a, b in zip(window, work)):
        return False
    left, top, right, bottom = window
    return (left <= monitor[0] + 1 and top <= monitor[1] + 1
            and right >= monitor[2] - 1 and bottom >= monitor[3] - 1)


def window_covers_monitor(hwnd: int, monitor_window: int) -> bool:
    """用同一坐标系比较外部前台窗口和桌宠所在的显示器。"""
    if (not is_window_valid(hwnd) or user32.IsIconic(hwnd)
            or is_own_window(hwnd) or is_shell_window(hwnd)):
        return False
    monitor = user32.MonitorFromWindow(monitor_window, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    bounds = wintypes.RECT()
    # DWMWA_EXTENDED_FRAME_BOUNDS 不含普通窗口的不可见调节边缘。
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(bounds), ctypes.sizeof(bounds)) != 0:
        if not user32.GetWindowRect(hwnd, ctypes.byref(bounds)):
            return False
    style = user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
    framed = style & 0x00C00000 == 0x00C00000 or bool(style & 0x00040000)

    def edges(rect: wintypes.RECT) -> tuple[int, int, int, int]:
        return rect.left, rect.top, rect.right, rect.bottom

    return covers_monitor(edges(bounds), edges(info.rcMonitor), edges(info.rcWork),
                          maximized_with_frame=bool(framed and user32.IsZoomed(hwnd)))


def clear_window_topmost(hwnd: int) -> None:
    if IS_WINDOWS:
        # HWND_NOTOPMOST + SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0013)


def flush_desktop_composition() -> None:
    if IS_WINDOWS:
        dwmapi.DwmFlush()


def allow_set_foreground(hwnd: int) -> bool:
    if not IS_WINDOWS:
        return False
    pid = get_window_pid(hwnd) if hwnd else 0
    return bool(user32.AllowSetForegroundWindow(pid or ASFW_ANY))


def get_window_title(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def set_foreground_window(hwnd: int, restore_timeout: float = 0.8) -> bool:
    """把窗口拉回前台（用于把焦点还给目标文本框 / 游戏）。

    依次尝试：允许前台切换 + 直接切换 → 最小化时先还原并等待 → 附加输入队列再切 → SwitchToThisWindow。
    """
    if not IS_WINDOWS or not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.GetForegroundWindow() == hwnd:
        return True

    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        deadline = time.perf_counter() + restore_timeout
        while time.perf_counter() < deadline and user32.IsIconic(hwnd):
            time.sleep(0.025)

    allow_set_foreground(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    if user32.GetForegroundWindow() == hwnd:
        return True

    # 前台锁：把自己的线程输入附加到当前前台线程（和目标线程），再切一次
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    me_thread = kernel32.GetCurrentThreadId()
    attached: list[int] = []
    for tid in (fg_thread, target_thread):
        if tid and tid != me_thread and tid not in attached:
            if user32.AttachThreadInput(me_thread, tid, True):
                attached.append(tid)
    try:
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    finally:
        for tid in reversed(attached):
            user32.AttachThreadInput(me_thread, tid, False)
    if user32.GetForegroundWindow() == hwnd:
        return True

    # 最后一招（未公开但广泛使用）
    try:
        user32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.04)
    except Exception:  # pragma: no cover
        pass
    ok = user32.GetForegroundWindow() == hwnd
    if not ok:
        log.warning("无法把窗口 %s（%s）切回前台", hwnd, get_window_title(hwnd)[:40])
    return ok


def find_window_by_title(title: str) -> int:
    if not IS_WINDOWS:
        return 0
    return int(user32.FindWindowW(None, title) or 0)


def set_window_property(hwnd: int, name: str, value: int) -> None:
    if IS_WINDOWS and hwnd and not user32.SetPropW(hwnd, name, value):
        log.warning("设置窗口属性 %s 失败（错误码 %s）", name, ctypes.get_last_error())


def get_window_property(hwnd: int, name: str) -> int:
    return int(user32.GetPropW(hwnd, name) or 0) if IS_WINDOWS and hwnd else 0


def remove_window_property(hwnd: int, name: str) -> None:
    if IS_WINDOWS and hwnd:
        user32.RemovePropW(hwnd, name)


def find_window_by_process(pid: int, title_prefix: str = "") -> int:
    """在指定进程里找顶层窗口（可按标题前缀过滤）。Qt 会给标题追加" - 应用名"，所以只用前缀匹配。"""
    if not IS_WINDOWS or not pid:
        return 0
    found: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        wpid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid:
            if not title_prefix or get_window_title(hwnd).startswith(title_prefix):
                found.append(int(hwnd))
                return False
        return True

    try:
        user32.EnumWindows(callback_type(_cb), 0)
    except Exception:  # noqa: BLE001 - pragma: no cover
        pass
    return found[0] if found else 0


def post_message(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    return bool(user32.PostMessageW(hwnd, msg, wparam, lparam))


def set_window_text(hwnd: int, text: str) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    return bool(user32.SetWindowTextW(hwnd, text))


# ====================== 不抢焦点的键盘输入 ======================
class FocusBinding:
    """把键盘焦点"借"给本进程的一个窗口，但不激活它。

    用于全屏游戏里的输入弹窗：常规做法是激活弹窗（游戏失焦 → 很多游戏会最小化 / 暂停）。
    这里改为：把本线程的输入队列附加到游戏线程上，然后 SetFocus 到弹窗。
    这样前台窗口、活动窗口仍是游戏（游戏不会收到"失去激活"的通知），但按键 / 输入法流向弹窗。
    游戏若通过 Raw Input 读键盘，它仍会看到这些按键 —— 这是无法避免的代价。
    """

    def __init__(self) -> None:
        self._attached_thread = 0
        self.target = 0
        self.owner = 0

    def bind(self, target_hwnd: int, owner_hwnd: int) -> bool:
        self.release()
        if not IS_WINDOWS or not target_hwnd:
            return False
        self.target, self.owner = int(target_hwnd), int(owner_hwnd or 0)
        me = kernel32.GetCurrentThreadId()
        owner_thread = user32.GetWindowThreadProcessId(self.owner, None) if self.owner else 0
        if not owner_thread:
            fg = user32.GetForegroundWindow()
            owner_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        if owner_thread and owner_thread != me:
            if user32.AttachThreadInput(me, owner_thread, True):
                self._attached_thread = owner_thread
        user32.SetFocus(self.target)
        ok = int(user32.GetFocus() or 0) == self.target
        if not ok:
            log.warning("无法把键盘焦点交给窗口 %s", self.target)
        return ok

    def release(self) -> None:
        if not IS_WINDOWS or not self.target:
            return
        me = kernel32.GetCurrentThreadId()
        try:
            if self.owner:
                user32.SetFocus(self.owner)  # 焦点还给游戏窗口（此时队列仍附加，允许跨线程）
        finally:
            if self._attached_thread:
                user32.AttachThreadInput(me, self._attached_thread, False)
                self._attached_thread = 0
            self.target = self.owner = 0


def exclude_from_capture(hwnd: int) -> bool:
    """让窗口不出现在屏幕截图中（Win10 2004+）。旧系统返回 False，不影响其它功能。"""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    except Exception:  # pragma: no cover - 老系统没有该入口
        return False


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.WinDLL("shell32").IsUserAnAdmin())
    except Exception:  # pragma: no cover
        return False


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """用 UAC（runas）以管理员身份重新启动本程序；新进程会自动接管当前低/普通权限实例。"""
    if not IS_WINDOWS:
        return False
    import subprocess
    from pathlib import Path

    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        args = list(extra_args or [])
        workdir = str(Path(exe).parent)
    else:
        exe = str(Path(sys.executable).resolve())
        main_py = str((Path(__file__).resolve().parent.parent / "main.py").resolve())
        args = [main_py, *(extra_args or [])]
        workdir = str(Path(main_py).parent)
    params = subprocess.list2cmdline(args)
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteW.argtypes = (
            wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int,
        )
        shell32.ShellExecuteW.restype = wintypes.HINSTANCE
        ret = shell32.ShellExecuteW(None, "runas", exe, params or None, workdir, 1)
        return int(ret or 0) > 32
    except Exception:  # pragma: no cover
        log.exception("以管理员身份重启失败")
        return False


def get_focused_child(hwnd: int) -> int:
    """获取目标顶层窗口所在 GUI 线程当前真正拥有焦点的子控件句柄（失败时退回 hwnd）。"""
    if not IS_WINDOWS or not hwnd:
        return hwnd
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    if not tid:
        return hwnd
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if user32.GetGUIThreadInfo(tid, ctypes.byref(info)) and info.hwndFocus:
        return int(info.hwndFocus)
    return hwnd


# ====================== 进程完整性级别 ======================
TOKEN_QUERY = 0x0008
TokenIntegrityLevel = 25
SECURITY_MANDATORY_LOW_RID = 0x1000
SECURITY_MANDATORY_MEDIUM_RID = 0x2000
SECURITY_MANDATORY_HIGH_RID = 0x3000
_INTEGRITY_NAMES = {0x0000: "Untrusted", 0x1000: "Low", 0x2000: "Medium", 0x3000: "High", 0x4000: "System"}


def _token_integrity_level(proc_handle) -> int | None:
    """读取指定进程句柄的完整性级别；权限不足或失败返回 None。"""
    if not IS_WINDOWS or not proc_handle:
        return None

    class _SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = (("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD))

    class _TOKEN_MANDATORY_LABEL(ctypes.Structure):
        _fields_ = (("Label", _SID_AND_ATTRIBUTES),)

    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                 ctypes.POINTER(wintypes.DWORD))
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        advapi32.GetSidSubAuthorityCount.argtypes = (ctypes.c_void_p,)
        advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(wintypes.BYTE)
        advapi32.GetSidSubAuthority.argtypes = (ctypes.c_void_p, wintypes.DWORD)
        advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(proc_handle, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            size = wintypes.DWORD(0)
            advapi32.GetTokenInformation(token, TokenIntegrityLevel, None, 0, ctypes.byref(size))
            buf = ctypes.create_string_buffer(max(size.value, ctypes.sizeof(_TOKEN_MANDATORY_LABEL)))
            if not advapi32.GetTokenInformation(token, TokenIntegrityLevel, buf, len(buf), ctypes.byref(size)):
                return None
            label = _TOKEN_MANDATORY_LABEL.from_buffer(buf)
            count = advapi32.GetSidSubAuthorityCount(ctypes.c_void_p(label.Label.Sid))
            if not count or not count[0]:
                return None
            rid_ptr = advapi32.GetSidSubAuthority(ctypes.c_void_p(label.Label.Sid), count[0] - 1)
            return int(rid_ptr[0]) & 0xFFFF
        finally:
            kernel32.CloseHandle(token)
    except Exception:  # noqa: BLE001
        return None


def integrity_level() -> int:
    """当前进程的完整性级别（0x1000 低 / 0x2000 中 / 0x3000 高）。非 Windows 或失败返回 0x2000。"""
    if not IS_WINDOWS:
        return SECURITY_MANDATORY_MEDIUM_RID
    level = _token_integrity_level(kernel32.GetCurrentProcess())
    return SECURITY_MANDATORY_MEDIUM_RID if level is None else level


def process_integrity_level(pid: int) -> int | None:
    """查询其它进程的完整性级别；目标权限高于当前进程（访问被拒）或不存在时返回 None。"""
    if not IS_WINDOWS or not pid:
        return None
    if pid == os.getpid():
        return integrity_level()
    proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not proc:
        return None
    try:
        return _token_integrity_level(proc)
    finally:
        kernel32.CloseHandle(proc)


def window_integrity_level(hwnd: int) -> int | None:
    pid = get_window_pid(hwnd)
    return process_integrity_level(pid) if pid else None


def integrity_level_name(level: int | None = None) -> str:
    lvl = integrity_level() if level is None else level
    return _INTEGRITY_NAMES.get(lvl, hex(lvl))


def is_restricted_integrity() -> bool:
    """低于 Medium（例如被别的软件以沙箱 / 低完整性方式启动）。

    这种进程无法向 Explorer 注册托盘图标，也无法往更高权限的窗口发送按键。
    """
    return integrity_level() < SECURITY_MANDATORY_MEDIUM_RID


def check_send_input_privilege(hwnd: int) -> tuple[bool, str]:
    """检测 UIPI 是否会静默丢弃发往目标窗口的按键。

    只在确定会被系统拦截时返回 False；不确定的情况返回 True，不误拦正常窗口。
    """
    if not IS_WINDOWS or not hwnd or is_own_window(hwnd):
        return True, ""
    my_il = integrity_level()
    target_il = window_integrity_level(hwnd)
    if my_il < SECURITY_MANDATORY_MEDIUM_RID and (target_il is None or target_il > my_il):
        return (False,
                "当前程序以受限权限（Low）运行，Windows 会拦截自动输入。"
                "请把程序放到普通目录（如桌面 / D:\\GameTranslator）双击，或点主界面「以管理员身份重启」"
                "（译文已复制到剪贴板，可直接 Ctrl+V）。")
    if target_il is not None and target_il > my_il:
        return (False,
                "目标窗口以管理员权限运行，Windows 会拦截普通权限程序的模拟输入。"
                "请右键 GameTranslator.exe →「以管理员身份运行」（译文已复制到剪贴板，可直接 Ctrl+V）。")
    return True, ""


# ====================== 模拟键盘 ======================
def _kb_input(vk: int = 0, scan: int = 0, flags: int = 0) -> "INPUT":
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(vk, scan, flags, 0, 0))


def _send(inputs: list["INPUT"]) -> bool:
    if not inputs:
        return True
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        log.warning("SendInput 只送出了 %s/%s 个事件（目标窗口可能以管理员运行）", sent, len(inputs))
        return False
    return True


def _scan_code(vk: int) -> tuple[int, int]:
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
    flags = KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
    return scan, flags


def wait_keys_released(vks: tuple[int, ...] = (VK_CONTROL, VK_MENU, VK_SHIFT, VK_RETURN),
                       timeout: float = 0.35) -> None:
    """等待用户松开修饰键 / Enter（点击按钮触发时立即返回，不耗时）。"""
    if not IS_WINDOWS:
        return
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in vks):
            return
        time.sleep(0.01)


def press_key(vk: int, hold: float = 0.03, after: float = 0.02) -> bool:
    """按下、保持短暂时间再松开一个虚拟键（如 VK_RETURN）。

    必须把按下和松开分成两次 SendInput 并间隔 hold，否则按帧轮询键盘的游戏会漏掉这次按键。
    """
    if not IS_WINDOWS:
        return False
    scan, ext = _scan_code(vk)
    ok1 = _send([_kb_input(vk, scan, ext)])
    if hold > 0:
        time.sleep(hold)
    ok2 = _send([_kb_input(vk, scan, ext | KEYEVENTF_KEYUP)])
    if after > 0:
        time.sleep(after)
    return ok1 and ok2


def key_combo(vk: int, modifiers: tuple[int, ...], hold: float = 0.03) -> bool:
    """按下 modifiers（如 VK_CONTROL）+ vk，保持 hold 后逆序松开。"""
    if not IS_WINDOWS:
        return False
    ok = True
    for m in modifiers:
        s, e = _scan_code(m)
        ok = _send([_kb_input(m, s, e)]) and ok
    if modifiers:
        time.sleep(0.02)
    s, e = _scan_code(vk)
    ok = _send([_kb_input(vk, s, e)]) and ok
    if hold > 0:
        time.sleep(hold)
    ok = _send([_kb_input(vk, s, e | KEYEVENTF_KEYUP)]) and ok
    if modifiers:
        time.sleep(0.015)
        for m in reversed(modifiers):
            ms, me = _scan_code(m)
            ok = _send([_kb_input(m, ms, me | KEYEVENTF_KEYUP)]) and ok
    time.sleep(0.02)
    return ok


def type_unicode(text: str, delay: float = 0.002) -> bool:
    """用 KEYEVENTF_UNICODE 逐字符输入，支持任意语言（不受当前中文输入法影响）；换行转为回车。"""
    if not IS_WINDOWS or not text:
        return False
    ok = True
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            ok = press_key(VK_RETURN) and ok
            continue
        raw = ch.encode("utf-16-le")  # BMP 外的字符会拆成两个代理单元
        for i in range(0, len(raw), 2):
            code = raw[i] | (raw[i + 1] << 8)
            ok = _send([
                _kb_input(0, code, KEYEVENTF_UNICODE),
                _kb_input(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP),
            ]) and ok
        if delay > 0:
            time.sleep(delay)
    return ok


def post_unicode_text(hwnd: int, text: str, delay: float = 0.002) -> bool:
    """通过 PostMessageW(WM_CHAR) 直接向目标焦点输入框投递字符，不走全局 SendInput。"""
    if not IS_WINDOWS or not hwnd or not text:
        return False
    target = get_focused_child(hwnd) or hwnd
    ok = True
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            ok = post_message(target, WM_KEYDOWN, VK_RETURN, 0) and ok
            ok = post_message(target, WM_KEYUP, VK_RETURN, 0) and ok
            continue
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            code = raw[i] | (raw[i + 1] << 8)
            ok = post_message(target, WM_CHAR, code, 1) and ok
        if delay > 0:
            time.sleep(delay)
    return ok


# ====================== 剪贴板 ======================
def _open_clipboard(retries: int = 10, delay: float = 0.015) -> bool:
    """打开系统剪贴板（带重试：Win10/11 剪贴板历史或其它软件可能短暂占用剪贴板）。"""
    for attempt in range(max(1, retries)):
        if user32.OpenClipboard(None):
            return True
        if attempt + 1 < retries:
            time.sleep(delay)
    return False


def get_clipboard_sequence() -> int:
    return int(user32.GetClipboardSequenceNumber()) if IS_WINDOWS else 0


def set_clipboard_text(text: str) -> bool:
    if not IS_WINDOWS:
        return False
    data = (text + "\0").encode("utf-16-le")
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            return False
        p = kernel32.GlobalLock(h)
        if not p:
            kernel32.GlobalFree(h)
            return False
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            kernel32.GlobalFree(h)
            return False
        return True  # 成功后内存归系统所有，不能再释放
    finally:
        user32.CloseClipboard()


def get_clipboard_text() -> str:
    if not IS_WINDOWS:
        return ""
    if not _open_clipboard():
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ====================== 组合：把译文送进目标窗口 / 游戏 ======================
def send_text(text: str, mode: str, *, pre_enter: bool = False, auto_send: bool = False,
              restore_hwnd: int = 0, restore_clipboard: bool = False) -> tuple[bool, str]:
    """把文字快速输入到目标窗口的文本框 / 聊天框。

    mode: paste = 剪贴板粘贴（最快、支持任意语言，译文默认保留在剪贴板便于反作弊游戏手动 Ctrl+V 兜底）；
          type = 模拟键入；msg = 窗口消息 WM_CHAR；copy = 只复制。
    返回 (成功与否, 失败原因)。失败时会自动把译文保留在剪贴板，方便用户直接 Ctrl+V。
    """
    t0 = time.perf_counter()
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return True, ""
    # 聊天框一般不支持换行，用空格代替，避免误发送
    single_line = " ".join(part.strip() for part in text.split("\n") if part.strip())
    if mode == "copy":
        ok = set_clipboard_text(single_line)
        return ok, "" if ok else "写入剪贴板失败"

    wait_keys_released()

    if restore_hwnd:
        if not is_window_valid(restore_hwnd):
            set_clipboard_text(single_line)
            msg = "目标窗口已关闭，译文已复制到剪贴板"
            log.warning(msg)
            return False, msg

        priv_ok, priv_msg = check_send_input_privilege(restore_hwnd)
        if not priv_ok:
            set_clipboard_text(single_line)
            log.warning("输入被系统权限拦截（目标 hwnd=%s）：%s", restore_hwnd, priv_msg)
            return False, priv_msg

        already_fg = get_foreground_window() == restore_hwnd
        if not already_fg:
            switched = set_foreground_window(restore_hwnd)
            if not switched:
                deadline = time.perf_counter() + 0.30
                while time.perf_counter() < deadline:
                    if get_foreground_window() == restore_hwnd:
                        switched = True
                        break
                    time.sleep(0.02)
            if not switched:
                set_clipboard_text(single_line)
                title = get_window_title(restore_hwnd) or str(restore_hwnd)
                msg = (f"无法切回目标窗口「{title}」（若为管理员运行的程序或独占全屏游戏，请以管理员身份运行本工具或改无边框）。"
                       "译文已复制到剪贴板，切回窗口后按 Ctrl+V 即可。")
                log.warning(msg)
                return False, msg
            time.sleep(0.10)
        else:
            time.sleep(0.06)

    if mode == "msg":
        target = restore_hwnd or get_foreground_window()
        if pre_enter:
            focus_ctl = get_focused_child(target) or target
            post_message(focus_ctl, WM_KEYDOWN, VK_RETURN, 0)
            time.sleep(0.03)
            post_message(focus_ctl, WM_KEYUP, VK_RETURN, 0)
            time.sleep(0.09)
        ok_msg = post_unicode_text(target, single_line)
        if auto_send:
            time.sleep(0.08)
            focus_ctl = get_focused_child(target) or target
            post_message(focus_ctl, WM_KEYDOWN, VK_RETURN, 0)
            time.sleep(0.03)
            post_message(focus_ctl, WM_KEYUP, VK_RETURN, 0)
        if not ok_msg:
            set_clipboard_text(single_line)
            msg = "窗口消息投递被目标窗口拒绝，译文已复制到剪贴板，可直接 Ctrl+V 粘贴"
            log.warning(msg)
            return False, msg
    else:
        if pre_enter:
            press_key(VK_RETURN, hold=0.03, after=0.09)

        if mode == "paste":
            old = get_clipboard_text() if restore_clipboard else ""
            if not set_clipboard_text(single_line):
                log.warning("写入剪贴板失败，回退为模拟键入")
                type_unicode(single_line)
                if auto_send:
                    time.sleep(0.08)
                    press_key(VK_RETURN)
            else:
                seq = get_clipboard_sequence() if restore_clipboard else 0
                time.sleep(0.025)
                key_combo(VK_V, (VK_LCONTROL,))
                if auto_send:
                    time.sleep(0.08)
                    press_key(VK_RETURN)
                if restore_clipboard and old and old != single_line:
                    # 文本已经贴进去了，后台稍等目标窗口读完剪贴板后再静默恢复旧剪贴板
                    time.sleep(0.28)
                    if get_clipboard_sequence() == seq:
                        set_clipboard_text(old)
        else:
            type_unicode(single_line)
            if auto_send:
                time.sleep(0.08)
                press_key(VK_RETURN)

    log.info("已输入到窗口 %s（%s），方式=%s，先按Enter=%s，自动发送=%s，耗时 %.0fms",
             restore_hwnd, get_window_title(restore_hwnd)[:40] if restore_hwnd else "-",
             mode, pre_enter, auto_send, (time.perf_counter() - t0) * 1000)
    return True, ""
