"""桌面主窗口、翻译入口和设置导航。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_TITLE, __version__
from ..config import LANGUAGE_BY_CODE, Config
from ..winutil import exclude_from_capture, hotkey_display, is_admin
from .settings_form import SettingsForm
from .style import ACCENT, ERROR, MUTED, SUCCESS, WARNING, icon_pixmap, make_app_icon, make_app_pixmap

if TYPE_CHECKING:
    from ..app import TranslatorApp


class _TitleBar(QFrame):
    """可拖动的窗口顶栏。"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setProperty("titlebar", "true")
        self.setFixedHeight(55)
        self._offset: QPoint | None = None

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._offset = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._offset is not None:
            self.window().move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._offset = None


def _label(text: str, role: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setProperty("role", role)
    return label


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    widget.setAutoFillBackground(False)
    return area


class MainWindow(QWidget):
    hiddenToTray = Signal()
    saved = Signal()

    PAGE_HOME = 0
    PAGE_API = 1
    PAGE_HOTKEYS = 2
    PAGE_PREFS = 3
    PAGE_HELP = 4
    PAGE_PET = 5
    PAGES = (
        ("概览", "home", "在游戏中也可以直接使用下方快捷键。"),
        ("模型接口", "model", "支持 OpenAI 兼容接口。"),
        ("快捷键", "keyboard", "点击「录制」，然后按下要使用的组合键。"),
        ("翻译偏好", "settings", ""),
        ("使用说明", "help", ""),
        ("桌宠", "settings", "无边框全屏时自动隐藏，切回桌面后恢复。"),
    )

    def __init__(self, cfg: Config, controller: "TranslatorApp"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setObjectName("MainWindow")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.cfg = cfg
        self.controller = controller
        self._quitting = False
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(760, 550)
        self.resize(960, 650)

        shell = QFrame()
        shell.setObjectName("Shell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(1, 1, 1, 1)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(self._build_titlebar())

        sidebar = self._build_sidebar()
        self.form = SettingsForm(cfg, use_tabs=False)
        self.form.edited.connect(self._update_buttons)

        self._stack = QStackedWidget()
        for page in (self._build_home_page(), self.form.page_api, self.form.page_hotkeys,
                     self.form.page_prefs, self._build_help_page(), self.form.page_pet):
            self._stack.addWidget(_wrap_scroll(page))

        self.lbl_banner = QLabel("")
        self.lbl_banner.setProperty("role", "notice")
        self.lbl_banner.setWordWrap(True)
        self.lbl_banner.hide()

        self._page_title = _label("", "pageTitle")
        self._page_intro = _label("", "muted")
        self._page_intro.setWordWrap(True)
        heading = QVBoxLayout()
        heading.setSpacing(3)
        heading.addWidget(self._page_title)
        heading.addWidget(self._page_intro)

        right = QWidget()
        right.setProperty("page", "true")
        content = QVBoxLayout(right)
        content.setContentsMargins(26, 21, 26, 10)
        content.setSpacing(13)
        content.addWidget(self.lbl_banner)
        content.addLayout(heading)
        content.addWidget(self._stack, 1)
        content.addWidget(self.form.lbl_error)
        content.addLayout(self._build_footer())

        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(sidebar)
        body.addWidget(right, 1)
        shell_layout.addLayout(body, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(shell)

        self.chk_autostart.toggled.connect(self._on_autostart_toggled)
        self.refresh_status()
        self.refresh_autostart()
        self.refresh_tray_mode()
        self.switch_page(self.PAGE_HOME if self.cfg["api.api_key"] else self.PAGE_API)

    def _build_titlebar(self) -> QWidget:
        bar = _TitleBar(self)
        logo = QLabel()
        logo.setPixmap(make_app_pixmap(28))
        title = _label(APP_TITLE, "brand")

        self.btn_min = QPushButton("−")
        self.btn_min.setAccessibleName("最小化")
        self.btn_min.setProperty("winbtn", "min")
        self.btn_min.setToolTip("最小化到任务栏")
        self.btn_min.clicked.connect(self.showMinimized)
        self.btn_close = QPushButton("×")
        self.btn_close.setAccessibleName("关闭窗口")
        self.btn_close.setProperty("winbtn", "close")
        self.btn_close.clicked.connect(self.close)

        row = QHBoxLayout(bar)
        row.setContentsMargins(18, 0, 11, 0)
        row.setSpacing(9)
        row.addWidget(logo)
        row.addWidget(title)
        row.addStretch(1)
        for button in (self.btn_min, self.btn_close):
            button.setFixedSize(32, 30)
            row.addWidget(button)
        return bar

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setProperty("sidebar", "true")
        sidebar.setFixedWidth(170)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 18, 12, 14)
        layout.setSpacing(5)

        self._nav_buttons: list[QPushButton] = []
        for idx, (label, _, _) in enumerate(self.PAGES):
            button = QPushButton(label)
            button.setProperty("nav", "true")
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(40)
            button.clicked.connect(lambda _checked=False, page=idx: self.switch_page(page))
            self._nav_buttons.append(button)
            layout.addWidget(button)

        layout.addStretch(1)
        self.btn_admin = QPushButton("以管理员重启")
        self.btn_admin.clicked.connect(self._restart_as_admin)
        self.btn_quit = QPushButton("退出程序")
        self.btn_quit.clicked.connect(self.quit_app)
        layout.addWidget(self.btn_admin)
        layout.addWidget(self.btn_quit)
        version = _label(f"v{__version__}", "caption")
        version.setContentsMargins(10, 5, 0, 0)
        layout.addWidget(version)
        return sidebar

    def _build_footer(self) -> QHBoxLayout:
        self.btn_save = QPushButton("保存设置")
        self.btn_save.setProperty("accent", "true")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self.save)
        self.btn_discard = QPushButton("放弃修改")
        self.btn_discard.setCursor(Qt.PointingHandCursor)
        self.btn_discard.clicked.connect(self.discard)
        self.lbl_hint = _label("", "caption")
        self.lbl_autostart_error = _label("", "caption")
        self.lbl_autostart_error.setStyleSheet(f"color: {ERROR};")
        self.lbl_autostart_error.setWordWrap(True)

        grip = QSizeGrip(self)
        grip.setFixedSize(12, 12)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addWidget(self.lbl_hint)
        footer.addWidget(self.lbl_autostart_error, 1)
        footer.addWidget(self.btn_discard)
        footer.addWidget(self.btn_save)
        footer.addWidget(grip, 0, Qt.AlignBottom)
        return footer

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(11)

        self.btn_capture, self._cap_hk_lbl = self._make_action(
            "capture", "截图翻译", "框选游戏聊天区域，识别并翻译成中文。", self._run_capture, primary=True)
        layout.addWidget(self.btn_capture)

        self.btn_input, self._inp_hk_lbl = self._make_action(
            "text", "输入翻译", "中文翻成外语，复制后回游戏粘贴。", self._run_input)
        self.btn_refresh, self._rec_hk_lbl = self._make_action(
            "refresh", "重翻上次区域", "沿用上次选区，获取该区域的最新译文。", self._run_refresh)
        secondary = QHBoxLayout()
        secondary.setSpacing(12)
        secondary.addWidget(self.btn_input, 1)
        secondary.addWidget(self.btn_refresh, 1)
        layout.addLayout(secondary)

        model = QFrame()
        model.setProperty("surface", "true")
        model_layout = QVBoxLayout(model)
        model_layout.setContentsMargins(17, 11, 17, 14)
        model_layout.setSpacing(8)
        header = QHBoxLayout()
        header.addWidget(_label("模型配置", "sectionTitle"))
        self.lbl_status = _label("", "caption")
        self.lbl_status.setWordWrap(True)
        header.addWidget(self.lbl_status, 1)
        self.btn_goto_api = QPushButton("配置接口")
        self.btn_goto_api.setProperty("flat", "true")
        self.btn_goto_api.setCursor(Qt.PointingHandCursor)
        self.btn_goto_api.clicked.connect(lambda: self.switch_page(self.PAGE_API))
        header.addWidget(self.btn_goto_api)
        model_layout.addLayout(header)

        details = QGridLayout()
        details.setHorizontalSpacing(18)
        details.setVerticalSpacing(3)
        self._model_values: list[QLabel] = []
        for column, heading in enumerate(("视觉模型", "文字模型", "目标语言")):
            details.setColumnStretch(column, 1)
            details.addWidget(_label(heading, "caption"), 0, column)
            value = _label("", "value")
            value.setWordWrap(True)
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self._model_values.append(value)
            details.addWidget(value, 1, column)
        model_layout.addLayout(details)
        layout.addWidget(model)

        self.chk_autostart = QCheckBox("开机启动到托盘")
        self.chk_autostart.setToolTip("登录 Windows 后自动启动，并在托盘等待快捷键")
        layout.addWidget(self.chk_autostart)
        layout.addStretch(1)
        return page

    def _make_action(self, icon: str, title: str, description: str, slot, *,
                     primary: bool = False) -> tuple[QPushButton, QLabel]:
        button = QPushButton()
        button.setProperty("action", "true")
        button.setProperty("primary", "true" if primary else "false")
        button.setAccessibleName(title)
        button.setAccessibleDescription(description)
        button.setCursor(Qt.PointingHandCursor)
        button.setMinimumHeight(96 if primary else 116)
        button.clicked.connect(slot)

        glyph = QLabel()
        glyph.setPixmap(icon_pixmap(icon, 23 if primary else 21, "#ffffff" if primary else ACCENT))
        caption = _label(title, "primaryTitle" if primary else "cardTitle")
        help_text = _label(description, "primaryHelp" if primary else "caption")
        help_text.setWordWrap(True)
        shortcut = _label("", "primaryShortcut" if primary else "shortcut")

        layout = QVBoxLayout(button)
        layout.setContentsMargins(17, 12, 17, 12)
        layout.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(glyph)
        if primary:
            glyph.setAlignment(Qt.AlignCenter)
            glyph.setFixedSize(42, 42)
            glyph.setStyleSheet("background: rgba(255, 255, 255, 30); border-radius: 9px;")
            text = QVBoxLayout()
            text.setSpacing(5)
            text.addWidget(caption, 0, Qt.AlignTop)
            text.addWidget(help_text, 0, Qt.AlignTop)
            text.setAlignment(Qt.AlignVCenter)
            top.addLayout(text, 1)
            top.addWidget(shortcut, 0, Qt.AlignVCenter)
            arrow = QLabel()
            arrow.setPixmap(icon_pixmap("arrow", 18, "#ffffff"))
            top.addWidget(arrow)
            layout.addLayout(top, 1)
        else:
            top.addStretch(1)
            top.addWidget(shortcut)
            layout.addLayout(top)
            layout.addWidget(caption)
            layout.addWidget(help_text)
            layout.addStretch(1)
        for label in button.findChildren(QLabel):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        return button, shortcut

    def _build_help_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        panel = QFrame()
        panel.setProperty("surface", "true")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(18, 16, 18, 16)
        self.lbl_help_body = QLabel("")
        self.lbl_help_body.setWordWrap(True)
        self.lbl_help_body.setTextFormat(Qt.RichText)
        self.lbl_help_body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        panel_layout.addWidget(self.lbl_help_body)
        layout.addWidget(panel)
        layout.addStretch(1)
        return page

    def switch_page(self, index: int) -> None:
        index = max(0, min(index, self._stack.count() - 1))
        self._stack.setCurrentIndex(index)
        title, _, intro = self.PAGES[index]
        self._page_title.setText(title)
        self._page_intro.setText(intro)
        self._page_intro.setVisible(bool(intro))
        for i, button in enumerate(self._nav_buttons):
            active = i == index
            button.setProperty("active", "true" if active else "false")
            button.setIcon(QIcon(icon_pixmap(self.PAGES[i][1], color=ACCENT if active else MUTED)))
            button.style().unpolish(button)
            button.style().polish(button)
        self._update_buttons()

    def show_help_page(self) -> None:
        self.switch_page(self.PAGE_HELP)
        self.show_and_raise()

    @property
    def tray_mode(self) -> bool:
        return bool(self.controller.tray_usable)

    def refresh_tray_mode(self) -> None:
        self.btn_admin.setVisible(not self.tray_mode and not is_admin())
        self.btn_quit.setVisible(not self.tray_mode)
        self.btn_close.setToolTip("收起到托盘" if self.tray_mode else "隐藏窗口")
        self._refresh_banner()

    def _refresh_banner(self) -> None:
        notices = list(self.controller.hotkey_errors)
        if not self.tray_mode:
            notices.append("系统托盘不可用。收起后可再次双击程序打开窗口；也可尝试从资源管理器启动。")
        self.lbl_banner.setText("\n".join(notices))
        self.lbl_banner.setVisible(bool(notices))

    def show_and_raise(self) -> None:
        self.refresh_status()
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh_status(self) -> None:
        self._refresh_banner()
        c = self.cfg
        lang_code = c["target_language"]
        lang_zh = LANGUAGE_BY_CODE.get(lang_code, (lang_code, lang_code))[0]
        cap = hotkey_display(c["hotkeys.capture"])
        inp = hotkey_display(c["hotkeys.input"])
        rec = hotkey_display(c["hotkeys.recapture"])

        configured = bool(c["api.api_key"])
        self.lbl_status.setText("● API Key 已配置" if configured else "● 待填写 API Key")
        self.lbl_status.setStyleSheet(f"color: {SUCCESS if configured else WARNING};")
        for label, value in zip(self._model_values, (c["api.vision_model"], c["api.text_model"], lang_zh)):
            label.setText(str(value or "未设置"))
            label.setToolTip(label.text())
        for label, key in ((self._cap_hk_lbl, cap), (self._inp_hk_lbl, inp), (self._rec_hk_lbl, rec)):
            label.setText("未设置" if key == "（未设置）" else key)
            label.parentWidget().setToolTip(label.text())

        from ..app import HELP_TEXT

        self.lbl_help_body.setText(HELP_TEXT.format(cap=cap, inp=inp, rec=rec))

    def refresh_autostart(self, block: bool = True) -> None:
        from .. import autostart

        if block:
            self.chk_autostart.blockSignals(True)
        self.chk_autostart.setChecked(autostart.is_enabled())
        if block:
            self.chk_autostart.blockSignals(False)

    def _update_buttons(self) -> None:
        dirty = self.form.is_dirty()
        settings_page = self._stack.currentIndex() in (self.PAGE_API, self.PAGE_HOTKEYS, self.PAGE_PREFS, self.PAGE_PET)
        for button in (self.btn_save, self.btn_discard):
            button.setVisible(settings_page or dirty)
            button.setEnabled(dirty)
        self.lbl_hint.setText("有未保存的修改" if dirty else "")

    def save(self, *, confirm_no_key: bool = True) -> bool:
        if not self.form.save_to_cfg(confirm_no_key=confirm_no_key):
            return False
        self.controller.apply_settings()
        self.refresh_status()
        self._update_buttons()
        self.saved.emit()
        self.controller.tray.message(self.windowTitle(), "设置已保存并生效", ms=2500)
        return True

    def discard(self) -> None:
        self.form.load_from_cfg()
        self._update_buttons()

    def _run_capture(self) -> None:
        self.hide()
        self.controller.start_capture()

    def _run_refresh(self) -> None:
        self.hide()
        self.controller.refresh_last(force=True)

    def _run_input(self) -> None:
        self.hide()
        QTimer.singleShot(60, self.controller.show_input_popup)

    def _on_autostart_toggled(self, checked: bool) -> None:
        from .. import autostart

        ok, err = autostart.set_enabled(checked)
        self.lbl_autostart_error.setText("" if ok else f"开机自启失败：{err}")
        if not ok:
            self.refresh_autostart()

    def prepare_quit(self) -> None:
        self._quitting = True

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        exclude_from_capture(int(self.winId()))

    # ------------------------------------------------------------------
    # 关闭 = 最小化到托盘
    # ------------------------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        if self._quitting:
            event.accept()
            return
        if self.form.is_dirty():
            ret = QMessageBox.question(
                self, "有未保存的修改",
                "关闭前要保存这些修改吗？\n「是」保存并最小化到托盘，「否」放弃修改，「取消」留在本窗口。",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Cancel)
            if ret == QMessageBox.Cancel:
                event.ignore()
                return
            if ret == QMessageBox.Yes and not self.save():
                event.ignore()
                return
            if ret == QMessageBox.No:
                self.discard()
        event.ignore()
        self.hide()
        self.hiddenToTray.emit()

    def _restart_as_admin(self) -> None:
        if not self.controller.restart_as_admin():
            self.lbl_autostart_error.setText("已取消管理员重启或提权失败")

    def quit_app(self) -> None:
        self.controller.quit()
