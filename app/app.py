"""应用装配：把配置、热键、截图、大模型、悬浮窗、弹窗、托盘串起来。"""
from __future__ import annotations

import hashlib
import logging

from PySide6.QtCore import QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from . import APP_TITLE, __version__
from .capture import grab_desktop, grab_region, image_to_png_base64, upscale_image
from .config import Config
from .hotkeys import IPC_VERSION, IPC_VERSION_PROPERTY, IPC_WINDOW_TITLE, HotkeyManager
from .llm import LLMClient
from .translator import Translator
from .ui.desktop_pet import DesktopPet
from .ui.input_popup import InputPopup
from .ui.main_window import MainWindow
from .ui.region_selector import RegionSelector
from .ui.result_window import ResultWindow
from .ui.toast import Toast
from .ui.tray import Tray
from .winutil import (
    allow_set_foreground,
    get_foreground_window,
    get_window_title,
    hotkey_display,
    integrity_level_name,
    is_own_window,
    is_restricted_integrity,
    is_shell_window,
    is_window_valid,
    relaunch_as_admin,
    remove_window_property,
    set_clipboard_text,
    set_foreground_window,
    set_window_property,
    set_window_text,
)
from .worker import TaskRunner

log = logging.getLogger("translator.app")

HK_CAPTURE = 1
HK_INPUT = 2
HK_RECAPTURE = 3

HELP_TEXT = """
<p><b>截图翻译</b><br>
按 <b>{cap}</b> 冻结当前画面，拖拽框选文字后松开鼠标即可翻译。按 Esc 或右键取消。按 <b>{rec}</b> 重翻上次区域，
也可在译文悬浮窗中开启自动刷新。</p>
<p><b>输入翻译</b><br>
按 <b>{inp}</b> 打开输入弹窗，选择目标语言并输入中文，按 Enter 翻译。
也可按 Ctrl+Enter 一次完成翻译、复制和关闭，再回游戏按 <b>Ctrl+V</b> 粘贴。</p>
<p><b>托盘与设置</b><br>
关闭主窗口后仍可使用快捷键。单击托盘图标或再次双击程序即可打开主窗口。
如需退出，请在托盘菜单中选择「退出」。配置文件的位置可在「模型接口」页查看。</p>
<p><b>鲸鱼娘桌宠</b><br>
拖动可移动位置，双击打开输入翻译，右键可进入桌宠设置。可勾选希望隐藏桌宠的前台应用。</p>
<p><b>游戏全屏</b><br>
如果输入弹窗让游戏失去焦点，可改用无边框窗口，或在「翻译偏好」尝试开启
「输入弹窗不抢游戏焦点」。</p>"""


class TranslatorApp(QObject):
    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.cfg = Config()
        self.client = LLMClient()
        self.translator = Translator(self.client)
        self.runner = TaskRunner()

        self.hotkeys = HotkeyManager()
        self.hotkeys.triggered.connect(self._on_hotkey)
        self.hotkeys.activateRequested.connect(self._on_activate_request)
        self.hotkeys.quitRequested.connect(self._on_quit_request)
        self.hotkeys.install()
        # 隐藏的 IPC 窗口：第二个实例启动时向它投递消息，让本实例显示主界面
        self._ipc_win = QWidget()
        self._ipc_win.setWindowTitle(IPC_WINDOW_TITLE)
        ipc_hwnd = int(self._ipc_win.winId())
        set_window_text(ipc_hwnd, IPC_WINDOW_TITLE)  # 去掉 Qt 自动追加的" - 应用名"，方便按标题精确查找
        if QGuiApplication.platformName() == "windows":
            set_window_property(ipc_hwnd, IPC_VERSION_PROPERTY, IPC_VERSION)
            self.hotkeys.set_ipc_hwnd(ipc_hwnd)

        # 受限权限（低完整性，例如从别的软件的沙箱里启动）时 Explorer 不会显示托盘图标
        self.restricted = is_restricted_integrity()
        self.tray_usable = (not self.restricted) and QSystemTrayIcon.isSystemTrayAvailable()
        if self.restricted:
            log.warning("当前进程为受限权限（%s）：托盘图标不会显示，也无法向更高权限的窗口发送按键。"
                        "请在资源管理器里双击启动本程序。", integrity_level_name())

        self.result_win = ResultWindow(int(self.cfg["font_size"]))
        self.result_win.refreshRequested.connect(lambda: self.refresh_last(force=True))
        self.result_win.autoRefreshChanged.connect(self.set_auto_refresh)
        self.result_win.closed.connect(lambda: self.set_auto_refresh(0))  # 关掉译文窗就别再自动刷新

        self._build_popup()
        self.toast = Toast()
        self.tray = Tray(self)
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self._auto_tick)
        self._main_win: MainWindow | None = None   # 第一次打开时才创建，启动更快
        self._selector: RegionSelector | None = None
        self._prev_hwnd = 0
        self._result_was_visible = False
        self._capture_busy = False
        self._capture_feedback = ""
        self._input_tasks = 0
        self._queued_capture: tuple[QRect, QImage] | None = None
        self._sending = False
        self._pending_hash: str | None = None
        self._last_image_hash: str | None = None
        self._last_failed = False
        self._focus_warned_at = 0.0
        self.pet: DesktopPet | None = None
        self._started = False

        self.apply_settings()
        qapp.aboutToQuit.connect(self._on_quit)

    def _build_popup(self) -> None:
        """按配置创建输入弹窗（"不抢焦点"是窗口标志，改设置时需要重建）。"""
        no_focus = bool(self.cfg["input_popup_no_focus"])
        old = getattr(self, "popup", None)
        if old is not None and old.no_focus == no_focus:
            return
        if old is not None:
            old.hide()
            old.deleteLater()
        self.popup = InputPopup(no_focus=no_focus)
        self.popup.translateRequested.connect(self._translate_input)
        self.popup.copyAndCloseRequested.connect(self._copy_and_close_popup)
        self.popup.closed.connect(self._on_popup_closed)
        self.popup.set_lang(self.cfg["target_language"])
        self.popup.set_auto_copy(bool(self.cfg["auto_copy"]))

    # ================================================================
    # 启动 / 退出
    # ================================================================
    def start(self, show_window: bool = True) -> None:
        self._started = True
        if self.tray_usable:
            self.tray.show()
            if self.hotkey_errors:
                self._notify_hotkey_errors()
        self._apply_pet_settings()
        if show_window and self.hotkey_errors:
            self.show_main_window()
            return
        if self.restricted and show_window:
            # 没有托盘图标可依靠：直接把主界面摆出来，并在上面说明原因
            log.info("受限权限运行，显示主界面")
            self.show_main_window()
            return
        if not self.cfg["api.api_key"]:
            log.info("未配置 API Key，打开主窗口")
            if show_window:
                self.show_main_window()
            elif self.tray_usable:
                self.tray.message(APP_TITLE, "还没有配置 API Key。左键点一下托盘图标即可打开设置。",
                                  QSystemTrayIcon.MessageIcon.Warning)
            return
        log.info("已就绪：截图翻译=%s 输入翻译=%s 重翻=%s",
                 hotkey_display(self.cfg["hotkeys.capture"]), hotkey_display(self.cfg["hotkeys.input"]),
                 hotkey_display(self.cfg["hotkeys.recapture"]))
        if show_window and self.cfg["show_tray_message"] and self.tray_usable:
            self.tray.message(APP_TITLE, "已启动\n截图翻译：{}\n输入翻译：{}\n左键托盘 = 打开主界面".format(
                hotkey_display(self.cfg["hotkeys.capture"]), hotkey_display(self.cfg["hotkeys.input"])))

    def _on_activate_request(self) -> None:
        """第二个实例启动了：把主界面顶到前面。"""
        log.info("收到另一个实例的唤起请求，显示主界面")
        if self.hotkey_errors:
            self.apply_settings()
        self.show_main_window()

    def _on_quit_request(self) -> None:
        """新实例正在接管：保存设置并退出。"""
        log.info("收到新实例的接管请求，正在退出")
        self.quit()

    def restart_as_admin(self) -> bool:
        """用 UAC 以管理员身份重启；新进程启动后会自动通知本实例退出并接管。"""
        self._save_cfg()
        ok = relaunch_as_admin(["--settings"])
        if not ok:
            log.warning("用户取消了管理员提权或启动失败")
        return ok

    def quit(self) -> None:
        if self._main_win is not None:
            self._main_win.prepare_quit()
            self._main_win.close()
        self.toast.close()
        self.hotkeys.clear()
        self.auto_timer.stop()
        self.tray.hide()
        self.cfg.save()
        self.qapp.quit()

    def _on_quit(self) -> None:
        if self.pet is not None:
            self.pet.stop()
        self.hotkeys.clear()
        if QGuiApplication.platformName() == "windows":
            remove_window_property(int(self._ipc_win.winId()), IPC_VERSION_PROPERTY)
        try:
            self.cfg.save()
        except OSError:
            log.exception("保存配置失败")

    # ================================================================
    # 设置 / 主窗口
    # ================================================================
    def apply_settings(self) -> None:
        c = self.cfg
        self._build_popup()
        self.client.configure(c["api.base_url"], c["api.api_key"], c["api.timeout"], c["api.extra_body"])
        self.hotkey_errors = self.hotkeys.apply({
            HK_CAPTURE: c["hotkeys.capture"],
            HK_INPUT: c["hotkeys.input"],
            HK_RECAPTURE: c["hotkeys.recapture"],
        })
        self.popup.set_lang(c["target_language"])
        self.popup.set_auto_copy(bool(c["auto_copy"]))
        self.result_win.set_font_size(int(c["font_size"]))
        self.set_auto_refresh(int(c["auto_refresh"] or 0), persist=False)
        self.tray.update_hotkey_labels()
        if self._started:
            self._apply_pet_settings()
        if self._main_win is not None:
            self._main_win.refresh_status()
        if self.hotkey_errors and self.tray.icon.isVisible():
            self._notify_hotkey_errors()

    def _notify_hotkey_errors(self) -> None:
        self.tray.message("有快捷键未生效", "\n".join(self.hotkey_errors),
                          QSystemTrayIcon.MessageIcon.Warning, 8000)

    def main_window(self) -> MainWindow:
        if self._main_win is None:
            self._main_win = MainWindow(self.cfg, self)
        return self._main_win

    def show_main_window(self) -> bool:
        win = self.main_window()
        win.show_and_raise()
        return True

    def open_settings(self, first_run: bool = False) -> bool:
        """兼容旧接口：打开主窗口（非模态）。"""
        return self.show_main_window()

    @property
    def main_win(self) -> MainWindow | None:
        return self._main_win

    def show_help(self) -> None:
        win = self.main_window()
        win.show_help_page()

    def show_pet_settings(self) -> None:
        win = self.main_window()
        win.switch_page(MainWindow.PAGE_PET)
        win.show_and_raise()

    def _apply_pet_settings(self) -> None:
        enabled = bool(self.cfg["pet.enabled"])
        self.tray.set_pet_enabled(enabled)
        if self.pet is None:
            if not enabled:
                return
            self.pet = DesktopPet(self)
            if self.pet.sprites.still.isNull():
                log.warning("鲸鱼娘静态立绘无法加载")
        if enabled:
            if self.pet.is_running:
                self.pet.apply_settings()
            else:
                self.pet.start()
        else:
            self.pet.stop()

    def toggle_pet(self) -> None:
        enabled = not bool(self.cfg["pet.enabled"])
        self.cfg["pet.enabled"] = enabled
        self._save_cfg()
        if self._main_win is not None:
            self._main_win.form.sync_pet_enabled(enabled)
        self._apply_pet_settings()

    def save_pet_position(self, point: QPoint) -> None:
        self.cfg["pet.position"] = [point.x(), point.y()]
        self._save_cfg()

    def pet_keeps_visibility_state(self, foreground: int) -> bool:
        if not is_own_window(foreground):
            return False
        return self._main_win is None or int(self._main_win.winId()) != foreground

    @property
    def pet_translation_busy(self) -> bool:
        return self._capture_busy or self._input_tasks > 0

    def _update_pet_translation(self, feedback: str = "") -> None:
        if self.pet is not None:
            self.pet.translation_changed(feedback)

    # ================================================================
    # 热键分发
    # ================================================================
    def _remember_foreground(self) -> int:
        """记录按热键前的目标窗口；忽略本程序自身窗口以及任务栏/桌面壳层窗口。"""
        fg = get_foreground_window()
        if fg and not is_own_window(fg) and not is_shell_window(fg):
            self._prev_hwnd = fg
        elif self._prev_hwnd and not is_window_valid(self._prev_hwnd):
            self._prev_hwnd = 0
        return self._prev_hwnd

    def _on_hotkey(self, hotkey_id: int) -> None:
        log.debug("hotkey %s", hotkey_id)
        self._remember_foreground()
        if hotkey_id == HK_CAPTURE:
            self.start_capture()
        elif hotkey_id == HK_INPUT:
            self.show_input_popup()
        elif hotkey_id == HK_RECAPTURE:
            self.refresh_last(force=True)

    # ================================================================
    # 截图翻译
    # ================================================================
    def _last_region(self) -> QRect | None:
        r = self.cfg["last_region"]
        if not r:
            return None
        try:
            x, y, w, h = (int(v) for v in r)
        except (TypeError, ValueError):
            return None
        return QRect(x, y, w, h) if w > 0 and h > 0 else None

    def start_capture(self) -> None:
        if self._selector is not None:
            return
        self._remember_foreground()
        if self.pet is not None:
            self.pet.refresh_visibility()
            self.pet.begin_capture()
        if self.popup.isVisible():
            self.popup.close()
        self._result_was_visible = self.result_win.isVisible()
        if self._result_was_visible:
            self.result_win.hide()
        try:
            snapshot = grab_desktop()
        except Exception:
            self._on_capture_cancelled()
            raise
        if not snapshot.frames:
            self._on_capture_cancelled()
            self.toast.show_message("截图失败，请重试", warning=True)
            return
        selector = RegionSelector(snapshot, self._last_region())
        selector.regionSelected.connect(self._on_region_selected)
        selector.cancelled.connect(self._on_capture_cancelled)
        self._selector = selector
        if not selector.begin():
            self.toast.show_message("无法激活截图框选窗口，可在游戏的无边框窗口模式下重试", warning=True)

    def _on_region_selected(self, rect: QRect) -> None:
        selector = self._selector
        rect = rect.normalized()
        img = selector.snapshot.crop(rect)
        if img.isNull():
            self._on_capture_cancelled()
            self.toast.show_message("所选区域没有可用的截图，请重新框选", warning=True)
            return
        self._selector = None
        self._restore_focus()
        if self.pet is not None:
            self.pet.end_capture()
        self._queued_capture = None
        self.cfg["last_region"] = [rect.x(), rect.y(), rect.width(), rect.height()]
        self._save_cfg()
        log.info("框选区域 %s", rect)
        if self._capture_busy:
            self._queued_capture = (rect, img)
        else:
            self.translate_region(rect, force=True, image=img)

    def _on_capture_cancelled(self) -> None:
        self._selector = None
        if self._result_was_visible:
            self.result_win.show_result()
        self._restore_focus()
        if self.pet is not None:
            self.pet.end_capture()
        self._translate_queued_capture()

    def translate_region(self, rect: QRect, *, force: bool = False, image: QImage | None = None) -> None:
        if self._capture_busy:
            return
        img = image
        if img is None:
            window = self.result_win
            overlap = window.isVisible() and window.frameGeometry().intersects(rect)
            if overlap:
                window.hide()
            try:
                if self.pet is None:
                    img = grab_region(rect)
                else:
                    with self.pet.hide_for_capture(rect):
                        img = grab_region(rect)
            finally:
                if overlap:
                    window.show_result()
        if img.isNull():
            self._on_screenshot_error("截图失败，请重试")
            self.result_win.show_result()
            return
        img = upscale_image(img, int(self.cfg["upscale"]))
        b64 = image_to_png_base64(img)
        if not b64:
            self._on_screenshot_error("截图编码失败")
            self.result_win.show_result()
            return
        digest = hashlib.md5(b64.encode("ascii")).hexdigest()
        if not force and digest == self._last_image_hash and not self._last_failed:
            self.result_win.set_unchanged()
            self.result_win.show_result()
            return
        self._pending_hash = digest
        self._capture_busy = True
        self._update_pet_translation()
        self._last_failed = False
        if self.result_win.region != rect:
            self.result_win.set_region(rect)
        self.result_win.set_busy(True)
        self.result_win.show_result()
        note = f"{img.width()}×{img.height()}"
        self.runner.run(self.translator.translate_screenshot, b64, self.cfg["api.vision_model"],
                        on_done=lambda text: self._on_screenshot_done(text, note),
                        on_error=self._on_screenshot_error,
                        on_finished=self._after_capture)

    def _on_screenshot_done(self, text: str, note: str = "") -> None:
        self._capture_feedback = "success"
        self._last_image_hash = self._pending_hash
        self.result_win.set_result(text, note)
        if self.result_win.isVisible():
            self.result_win.show_result()
        log.info("截图翻译完成：%s", text[:160].replace("\n", " | "))

    def _on_screenshot_error(self, message: str) -> None:
        if self._capture_busy:
            self._capture_feedback = "error"
        else:
            self._update_pet_translation("error")
        self._last_failed = True
        self.result_win.set_error(message)
        if self.result_win.isVisible():
            self.result_win.show_result()
        log.error("截图翻译失败：%s", message)

    def _after_capture(self) -> None:
        self._capture_busy = False
        feedback = self._capture_feedback
        self._capture_feedback = ""
        self._translate_queued_capture()
        self._update_pet_translation(feedback)

    def _translate_queued_capture(self) -> None:
        if self._capture_busy or self._selector is not None or self._queued_capture is None:
            return
        rect, img = self._queued_capture
        self._queued_capture = None
        self.translate_region(rect, force=True, image=img)

    def refresh_last(self, *, force: bool = False) -> None:
        if self._selector is not None:
            return
        rect = self._last_region()
        if rect is None:
            self.start_capture()
            return
        self.translate_region(rect, force=force)

    # ---- 自动刷新 ----
    def set_auto_refresh(self, seconds: int, persist: bool = True) -> None:
        seconds = int(seconds or 0)
        if persist:
            self.cfg["auto_refresh"] = seconds
            self._save_cfg()
        self.auto_timer.stop()
        if seconds > 0:
            self.auto_timer.start(seconds * 1000)
        self.result_win.set_auto_refresh(seconds)
        self.tray.set_auto_checked(seconds > 0)

    def _auto_tick(self) -> None:
        rect = self._last_region()
        if self._selector is not None or self._capture_busy or rect is None:
            return
        self.translate_region(rect)

    # ================================================================
    # 输入翻译（复制后 Ctrl+V 粘贴）
    # ================================================================
    def show_input_popup(self) -> None:
        if self._selector is not None:
            return
        if self.pet is not None:
            self.pet.refresh_visibility()
        if self.popup.isVisible():
            self.popup.raise_()
            self.popup.activateWindow()
            return
        # 记录目标窗口：忽略本程序自身窗口以及任务栏/桌面
        self._remember_foreground()
        self.popup.set_auto_copy(bool(self.cfg["auto_copy"]))
        self.popup.popup(get_window_title(self._prev_hwnd), owner_hwnd=self._prev_hwnd)

    def _translate_input(self, zh: str, lang_code: str) -> None:
        if lang_code and self.cfg["target_language"] != lang_code:
            self.cfg["target_language"] = lang_code
            self._save_cfg()
            if self._main_win is not None:
                self._main_win.refresh_status()
        self.popup.set_translating(True)
        self._input_tasks += 1
        self._update_pet_translation()
        self.runner.run(self.translator.translate_text, zh, self.cfg.language_name(lang_code),
                        self.cfg["api.text_model"],
                        on_done=self._on_input_done, on_error=self._on_input_error)

    def _on_input_done(self, text: str) -> None:
        self._input_tasks -= 1
        self._update_pet_translation("success")
        self.popup.set_translating(False)
        self.popup.set_result(text)

    def _on_input_error(self, message: str) -> None:
        self._input_tasks -= 1
        self._update_pet_translation("error")
        self.popup.set_translating(False)
        self.popup.set_error(message)

    def _copy_and_close_popup(self, text: str) -> None:
        """把译文写入剪贴板、关掉弹窗并把焦点还给游戏，用户直接 Ctrl+V 即可。"""
        self.popup.set_translating(False)
        single = " ".join(part.strip() for part in (text or "").replace("\r\n", "\n").split("\n") if part.strip())
        if single:
            if not set_clipboard_text(single):
                QApplication.clipboard().setText(single)
        target = self._prev_hwnd
        self._sending = True
        try:
            if not self.popup.no_focus and target and is_window_valid(target):
                allow_set_foreground(target)
                set_foreground_window(target)
            self.popup.close()
        finally:
            self._sending = False
        if single:
            self.toast.show_message("译文已复制，按 Ctrl+V 粘贴到聊天框", warning=False, ms=2200)

    def _on_popup_closed(self) -> None:
        if not self._sending:
            self._restore_focus()

    # ================================================================
    # 工具
    # ================================================================
    def _save_cfg(self) -> None:
        try:
            self.cfg.save()
        except OSError:
            log.exception("保存配置失败")

    def _restore_focus(self) -> None:
        """把焦点还给按热键之前的前台窗口（通常是游戏）。"""
        hwnd = self._prev_hwnd
        if hwnd and not set_foreground_window(hwnd):
            self._warn_focus()

    def _warn_focus(self) -> None:
        """切不回游戏时提示一次（最多每 60 秒一次）。"""
        import time

        now = time.monotonic()
        if now - self._focus_warned_at < 60:
            return
        self._focus_warned_at = now
        hint = "无法把焦点切回游戏。若游戏使用独占全屏，可改用无边框窗口或窗口化全屏。"
        log.warning(hint)
        if self.tray_usable:
            self.tray.message(APP_TITLE, hint, QSystemTrayIcon.MessageIcon.Warning, 8000)
        elif self._main_win is not None and self._main_win.isVisible():
            self._main_win.lbl_status.setText(hint)
