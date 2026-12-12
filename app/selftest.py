"""自检：``GameTranslator.exe --selftest``。

在一台机器上快速验证打包产物 / 运行环境是否正常，结果写进日志并打印到标准输出。
不会发送任何按键、不会调用大模型；只会短暂显示译文悬浮窗和输入弹窗（各约 0.3 秒）。
"""
from __future__ import annotations

import ctypes
import json
import logging
import sys

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QSystemTrayIcon

from . import runtime
from .app import HK_CAPTURE, HK_INPUT, HK_RECAPTURE
from .capture import grab_region
from .ui.desktop_pet import ANIMATIONS, PetSprites
from .winutil import (
    exclude_from_capture,
    get_clipboard_text,
    get_foreground_window,
    get_window_title,
    integrity_level_name,
    set_clipboard_text,
)

log = logging.getLogger("translator.selftest")

_HOTKEY_IDS = {"capture": HK_CAPTURE, "input": HK_INPUT, "recapture": HK_RECAPTURE}


def _spin(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _window_bg_ratio(img: QImage) -> float:
    """抓到的图里有多少像素等于译文悬浮窗的松烟墨底色 ~(17,20,24)。被防截屏排除时应接近 0。"""
    step = max(1, min(img.width(), img.height()) // 60)
    total = hits = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            total += 1
            if abs(c.red() - 17) <= 6 and abs(c.green() - 20) <= 6 and abs(c.blue() - 24) <= 6:
                hits += 1
    return hits / total if total else 0.0


def run(controller) -> bool:
    """执行自检，返回是否全部通过。"""
    results: dict[str, object] = {}
    fg_before = get_foreground_window()

    results["platform"] = QGuiApplication.platformName()
    results["screens"] = [
        f"{s.name() or '?'}: {s.geometry().width()}x{s.geometry().height()} at {s.geometry().x()},{s.geometry().y()} dpr={s.devicePixelRatio()}"
        for s in QGuiApplication.screens()
    ]
    results["system_icu_preloaded"] = runtime.preload_system_icu()
    if sys.platform == "win32":
        results["running_as_admin"] = bool(ctypes.windll.shell32.IsUserAnAdmin())

    sprites = PetSprites()
    results["pet_assets_loaded"] = not sprites.still.isNull() and all(
        sprites.frame(name, 0).cacheKey() != sprites.still.cacheKey() for name in ANIMATIONS
    )

    registered = set(controller.hotkeys._ids)
    results["hotkeys"] = {key: f"{spec} -> {'OK' if _HOTKEY_IDS[key] in registered else 'FAILED (occupied?)'}"
                          for key, spec in controller.cfg["hotkeys"].items() if spec}
    hotkeys_ok = all(_HOTKEY_IDS[key] in registered for key, spec in controller.cfg["hotkeys"].items() if spec)

    # 译文悬浮窗：显示 → 防截屏 → 抓屏
    win = controller.result_win
    win.set_result("自检：这是译文悬浮窗\n玩家B：push mid now\n玩家C：ok，5 秒后到", "自检")
    avail = QGuiApplication.primaryScreen().availableGeometry()
    win.move(avail.right() - win.width() - 16, avail.top() + 16)
    win.show()
    _spin(400)
    results["result_window_visible"] = win.isVisible()
    results["exclude_from_capture"] = exclude_from_capture(int(win.winId()))
    img = grab_region(win.frameGeometry())
    results["screen_grab"] = f"{img.width()}x{img.height()}" if not img.isNull() else "FAILED"
    from . import capture

    results["capture_backend"] = capture.last_capture_method()  # dxgi = 能抓独占全屏/MPO 游戏画面
    ratio = _window_bg_ratio(img) if not img.isNull() else 1.0
    results["window_leaked_into_grab_ratio"] = round(ratio, 3)  # 应接近 0
    win.close()
    _spin(100)

    # 输入弹窗：短暂显示，不发送任何按键
    controller.show_input_popup()
    _spin(250)
    results["input_popup_visible"] = controller.popup.isVisible()
    results["target_window_title"] = get_window_title(fg_before)
    controller.popup.close()

    # 主窗口：构造 → 脏检查 → ✕ 关闭只是隐藏到托盘（对象仍在）
    main = controller.main_window()
    results["main_window_form_ok"] = main.form.ed_vision.text() != "" and not main.form.is_dirty()
    main.form.ed_vision.setText(main.form.ed_vision.text() + "x")
    dirty_detected = main.form.is_dirty()
    main.discard()
    results["main_window_dirty_tracking"] = dirty_detected and not main.form.is_dirty()
    main.show_and_raise()
    _spin(200)
    main.close()
    _spin(100)
    # 正常权限：隐藏到托盘；受限权限（无托盘）：最小化到任务栏。两者都不能把窗口弄丢
    results["main_window_close_hides_to_tray"] = (main.isMinimized() or not main.isVisible()) and bool(main.windowTitle())
    results["tray_available"] = QSystemTrayIcon.isSystemTrayAvailable()
    if sys.platform == "win32":
        results["integrity_level"] = integrity_level_name()
        results["tray_icon_expected_to_show"] = controller.tray_usable

    # 单实例唤起：第二个实例启动时就是投递这条消息
    import os

    from .hotkeys import IPC_WINDOW_TITLE, WM_APP_ACTIVATE
    from .winutil import find_window_by_process, post_message

    ipc_hwnd = find_window_by_process(os.getpid(), IPC_WINDOW_TITLE)
    own_hwnd = int(controller._ipc_win.winId())
    results["ipc_window_found"] = ipc_hwnd == own_hwnd and ipc_hwnd != 0
    if not results["ipc_window_found"]:
        results["ipc_debug"] = {"found": ipc_hwnd, "own": own_hwnd, "title": get_window_title(own_hwnd)}
    post_message(ipc_hwnd or own_hwnd, WM_APP_ACTIVATE)
    _spin(200)
    results["second_launch_shows_main_window"] = main.isVisible() and not main.isMinimized()
    main.hide()

    # 不抢焦点输入模式：键盘焦点能"借"到弹窗并归还
    from .winutil import FocusBinding

    fb = FocusBinding()
    controller.popup.show()
    _spin(50)
    results["no_focus_input_binding"] = fb.bind(int(controller.popup.winId()), 0)
    fb.release()
    controller.popup.close()

    # 输入弹窗：翻译结果自动复制到剪贴板，且绝不误开 Alt+T 译文悬浮窗
    orig_clip = get_clipboard_text()
    try:
        controller.result_win.hide()
        controller.popup.popup("SelftestTarget")
        _spin(60)
        controller.popup.set_auto_copy(True)
        controller.popup.set_result("こんにちは Hello 123")
        _spin(60)
        clip_after_translate = get_clipboard_text()
        controller._copy_and_close_popup("こんにちは Hello 123")
        _spin(60)
        results["auto_copy_clipboard_ok"] = (clip_after_translate == "こんにちは Hello 123"
                                             and get_clipboard_text() == "こんにちは Hello 123"
                                             and not controller.popup.isVisible()
                                             and not controller.result_win.isVisible())
    finally:
        controller.toast.hide()
        if orig_clip:
            set_clipboard_text(orig_clip)

    # 配置持久化路径 & 大模型状态（不发网络请求）
    results["config_path"] = str(controller.cfg.path)
    results["api_configured"] = bool(controller.client.api_key and controller.client.base_url)
    results["requests_loaded"] = any(getattr(m, "__name__", "") == "requests" for m in sys.modules.values())

    ok = bool(
        QGuiApplication.platformName()
        and not img.isNull()
        and ratio < 0.5
        and results["result_window_visible"]
        and results["input_popup_visible"]
        and results["main_window_form_ok"]
        and results["pet_assets_loaded"]
        and results["main_window_dirty_tracking"]
        and results["main_window_close_hides_to_tray"]
        and results["ipc_window_found"]
        and results["second_launch_shows_main_window"]
        and results["auto_copy_clipboard_ok"]
        and hotkeys_ok
    )
    results["SELFTEST"] = "OK" if ok else "FAILED"
    text = json.dumps(results, ensure_ascii=False, indent=2)
    log.info("自检结果：\n%s", text)
    try:
        print(text, flush=True)
    except Exception:  # 无控制台时 print 会失败，不影响
        pass
    return ok
