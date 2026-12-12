"""系统托盘：菜单入口 + 热键提示。"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_TITLE
from .style import make_app_icon

if TYPE_CHECKING:
    from ..app import TranslatorApp

log = logging.getLogger("translator.tray")


class Tray:
    def __init__(self, app: "TranslatorApp"):
        self.app = app
        self.icon = QSystemTrayIcon(make_app_icon(), app.qapp)
        self.menu = QMenu()
        self.act_main = self.menu.addAction("打开主界面（设置）")
        font = self.act_main.font()
        font.setBold(True)
        self.act_main.setFont(font)
        self.menu.addSeparator()
        self.act_capture = self.menu.addAction("截图翻译（框选聊天区域）")
        self.act_input = self.menu.addAction("输入翻译（中文 → 外语）")
        self.act_refresh = self.menu.addAction("重翻上次区域")
        self.act_auto = self.menu.addAction("自动刷新上次区域")
        self.act_auto.setCheckable(True)
        self.menu.addSeparator()
        self.act_pet = self.menu.addAction("")
        self.set_pet_enabled(bool(app.cfg["pet.enabled"]))
        self.act_about = self.menu.addAction("使用说明")
        self.menu.addSeparator()
        self.act_quit = self.menu.addAction("退出")

        self.act_main.triggered.connect(app.show_main_window)
        self.act_capture.triggered.connect(app.start_capture)
        self.act_input.triggered.connect(app.show_input_popup)
        self.act_refresh.triggered.connect(app.refresh_last)
        self.act_auto.toggled.connect(lambda checked: app.set_auto_refresh(10 if checked else 0))
        self.act_pet.triggered.connect(app.toggle_pet)
        self.act_about.triggered.connect(app.show_help)
        self.act_quit.triggered.connect(app.quit)

        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)
        self.update_hotkey_labels()

    def set_auto_checked(self, checked: bool) -> None:
        """只改菜单勾选状态，不回触 set_auto_refresh。"""
        self.act_auto.blockSignals(True)
        self.act_auto.setChecked(bool(checked))
        self.act_auto.blockSignals(False)

    def set_pet_enabled(self, enabled: bool) -> None:
        self.act_pet.setText("隐藏桌宠" if enabled else "显示桌宠")

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # 左键单击 / 双击：打开（或顶起）主界面；中键：直接截图翻译
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.app.show_main_window()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.app.start_capture()

    def update_hotkey_labels(self) -> None:
        cfg = self.app.cfg
        from ..winutil import hotkey_display
        cap = hotkey_display(cfg["hotkeys.capture"])
        inp = hotkey_display(cfg["hotkeys.input"])
        rec = hotkey_display(cfg["hotkeys.recapture"])
        self.act_capture.setText(f"截图翻译（框选聊天区域）    {cap}")
        self.act_input.setText(f"输入翻译（中文 → 外语）    {inp}")
        self.act_refresh.setText(f"重翻上次区域    {rec}")
        self.set_auto_checked(int(cfg["auto_refresh"] or 0) > 0)
        tips = [
            f"截图翻译：{cap}",
            f"输入翻译：{inp}",
            f"重翻上次区域：{rec}",
            "左键托盘 = 打开主界面，右键 = 菜单",
        ]
        self.icon.setToolTip(f"{APP_TITLE}\n" + "\n".join(tips))

    def show(self) -> None:
        self.icon.show()
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("系统托盘不可用")

    def message(self, title: str, text: str,
                icon: QSystemTrayIcon.MessageIcon = QSystemTrayIcon.MessageIcon.Information,
                ms: int = 5000) -> None:
        try:
            self.icon.showMessage(title, text, icon, ms)
        except Exception:  # pragma: no cover
            log.warning("托盘消息发送失败：%s / %s", title, text)

    def hide(self) -> None:
        self.icon.hide()
