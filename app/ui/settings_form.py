"""模型接口、快捷键与翻译偏好设置。"""
from __future__ import annotations

import base64
import json
import logging
import ntpath
import os
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QSignalBlocker, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import config as cfgmod
from ..config import LANGUAGES, PET_SIZES, Config, pet_hidden_apps
from ..llm import LLMClient
from ..winutil import hotkey_display, hotkey_is_available, list_running_window_apps, qt_key_to_vk, vk_to_spec
from .style import ACCENT, ERROR, MUTED, SUCCESS

log = logging.getLogger("translator.settings")

_MOD_KEYS = {Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta, Qt.Key_AltGr}


def _make_card(title: str, header_action: QWidget | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setProperty("surface", "true")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(17, 13, 17, 14)
    lay.setSpacing(10)
    lbl = QLabel(title)
    lbl.setProperty("role", "sectionTitle")
    if header_action is None:
        lay.addWidget(lbl)
    else:
        header = QHBoxLayout()
        header.addWidget(lbl)
        header.addStretch(1)
        header.addWidget(header_action)
        lay.addLayout(header)
    return card, lay


class HotkeyEdit(QWidget):
    """键帽风格快捷键显示 + 录制控件。"""

    changed = Signal(str)
    recordingChanged = Signal(bool)

    def __init__(self, spec: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._spec = spec or ""
        self._recording = False
        self.display = QLineEdit()
        self.display.setReadOnly(True)
        self.display.setAlignment(Qt.AlignCenter)
        self.display.setMinimumWidth(156)
        self.btn_rec = QPushButton("录制")
        self.btn_rec.setToolTip("点击后直接按下想要的组合键，例如 Alt + T")
        self.btn_clear = QPushButton("清除")
        self.btn_clear.setToolTip("不启用这个快捷键（仍可从托盘菜单或主界面触发）")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.display, 1)
        lay.addWidget(self.btn_rec)
        lay.addWidget(self.btn_clear)
        self.btn_rec.clicked.connect(self.start_recording)
        self.btn_clear.clicked.connect(lambda: self.set_spec(""))
        self._refresh()

    @property
    def spec(self) -> str:
        return self._spec

    def set_spec(self, spec: str) -> None:
        self._spec = (spec or "").strip().lower()
        self._refresh()
        self.changed.emit(self._spec)

    def _refresh(self) -> None:
        if self._recording:
            self.display.setText("请按下组合键…  (Esc 取消)")
            self.display.setStyleSheet(f"font-weight: 600; color: {ACCENT}; border-color: {ACCENT};")
        else:
            self.display.setText(hotkey_display(self._spec) if self._spec else "（未设置）")
            self.display.setStyleSheet("font-weight: 600;" if self._spec else f"color: {MUTED};")
        self.btn_rec.setText("录制中…" if self._recording else "录制")
        self.btn_rec.setProperty("toggle", "on" if self._recording else "off")
        self.btn_rec.style().unpolish(self.btn_rec)
        self.btn_rec.style().polish(self.btn_rec)

    def start_recording(self) -> None:
        if self._recording:
            return
        self._recording = True
        self.grabKeyboard()
        self.recordingChanged.emit(True)
        self._refresh()

    def stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.releaseKeyboard()
        self.recordingChanged.emit(False)
        self._refresh()

    def keyPressEvent(self, event):  # noqa: N802
        if not self._recording:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key_Escape:
            self.stop_recording()
            return
        if key in _MOD_KEYS:
            return
        vk = int(event.nativeVirtualKey() or 0) or qt_key_to_vk(key)
        if not vk:
            return
        parts: list[str] = []
        mods = event.modifiers()
        if mods & Qt.ControlModifier:
            parts.append("ctrl")
        if mods & Qt.AltModifier:
            parts.append("alt")
        if mods & Qt.ShiftModifier:
            parts.append("shift")
        if mods & Qt.MetaModifier:
            parts.append("win")
        parts.append(vk_to_spec(vk))
        self.stop_recording()
        self.set_spec("+".join(parts))


class _TestThread(QThread):
    done = Signal(bool, str)

    def __init__(self, client: LLMClient, model: str, image_b64: str, parent: QWidget | None):
        super().__init__(parent)
        self.client, self.model, self.image_b64 = client, model, image_b64

    def run(self) -> None:  # noqa: D401
        ok, msg = self.client.ping(self.model, with_image=bool(self.image_b64),
                                   png_base64=self.image_b64)
        self.done.emit(ok, msg)


def _make_test_image_b64() -> str:
    """画一张带文字的小图，用来验证视觉模型是否真的能看图。"""
    img = QImage(240, 80, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    f = QFont("Arial", 22)
    p.setFont(f)
    p.setPen(QColor("black"))
    p.drawText(img.rect(), Qt.AlignCenter, "GAME 7421")
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return base64.b64encode(bytes(ba)).decode("ascii")


class SettingsForm(QWidget):
    """共用设置表单，负责验证、保存和修改状态。"""

    edited = Signal()

    def __init__(self, cfg: Config, parent: QWidget | None = None, *, use_tabs: bool = True):
        super().__init__(parent)
        self.cfg = cfg
        self._test_thread: _TestThread | None = None
        self._key_visible = False

        self.page_api = self._build_api_page()
        self.page_hotkeys = self._build_hotkey_page()
        self.page_prefs = self._build_prefs_page()
        self.page_pet = self._build_pet_page()

        self.lbl_error = QLabel("")
        self.lbl_error.setProperty("role", "error")
        self.lbl_error.setTextFormat(Qt.PlainText)
        self.lbl_error.setWordWrap(True)
        self.lbl_error.hide()

        self.tabs: QTabWidget | None = None
        if use_tabs:
            self.tabs = QTabWidget()
            self.tabs.addTab(self.page_api, "接口配置")
            self.tabs.addTab(self.page_hotkeys, "快捷键")
            self.tabs.addTab(self.page_prefs, "翻译与偏好")
            self.tabs.addTab(self.page_pet, "桌宠")
            root = QVBoxLayout(self)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(8)
            root.addWidget(self.tabs, 1)
            root.addWidget(self.lbl_error)

        # 脏检查：任何控件变化都发 edited
        for edit in (self.ed_base, self.ed_key, self.ed_vision, self.ed_text, self.ed_extra):
            edit.textChanged.connect(lambda _text: self.edited.emit())
        for spin in (self.sp_timeout, self.sp_font):
            spin.valueChanged.connect(lambda _v: self.edited.emit())
        for combo in (self.cmb_lang, self.cmb_upscale, self.cmb_pet_size):
            combo.currentIndexChanged.connect(lambda _i: self.edited.emit())
        for chk in (self.chk_auto_copy, self.chk_no_focus, self.chk_pet_enabled, self.chk_pet_animated):
            chk.toggled.connect(lambda _c: self.edited.emit())
        for hk in (self.hk_capture, self.hk_input, self.hk_recapture):
            hk.changed.connect(lambda _s: self.edited.emit())
        self._saved = self.snapshot()
        self.page_pet.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.page_pet and event.type() == QEvent.Type.Show:
            self._refresh_pet_apps()
        return super().eventFilter(watched, event)

    # ==================================================================
    # 接口配置页
    # ==================================================================
    def _build_api_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        link = QLabel(f'<a href="https://bigmodel.cn/console/apikeys" style="color:{ACCENT};">申请智谱 API Key</a>')
        link.setOpenExternalLinks(True)
        link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        card_api, c1 = _make_card("模型与凭据", link)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.ed_base = QLineEdit(self.cfg["api.base_url"])
        self.ed_base.setPlaceholderText("https://open.bigmodel.cn/api/paas/v4")
        self.ed_key = QLineEdit(self.cfg["api.api_key"])
        self.ed_key.setEchoMode(QLineEdit.Password)
        self.ed_key.setPlaceholderText("粘贴 API Key")
        self.btn_key_eye = QPushButton("显示")
        self.btn_key_eye.setFixedWidth(56)
        self.btn_key_eye.setToolTip("显示 / 隐藏 API Key")
        self.btn_key_eye.clicked.connect(self._toggle_key_visibility)
        key_row = QWidget()
        key_lay = QHBoxLayout(key_row)
        key_lay.setContentsMargins(0, 0, 0, 0)
        key_lay.setSpacing(6)
        key_lay.addWidget(self.ed_key, 1)
        key_lay.addWidget(self.btn_key_eye)

        self.ed_vision = QLineEdit(self.cfg["api.vision_model"])
        self.ed_vision.setPlaceholderText("如 glm-4.6v-flash")
        self.ed_text = QLineEdit(self.cfg["api.text_model"])
        self.ed_text.setPlaceholderText("如 glm-4.5-flash")
        self.ed_extra = QLineEdit(json.dumps(self.cfg["api.extra_body"], ensure_ascii=False))
        self.ed_extra.setPlaceholderText("JSON 对象，留空使用空对象")
        self.sp_timeout = QSpinBox()
        self.sp_timeout.setRange(10, 600)
        self.sp_timeout.setMaximumWidth(118)
        self.sp_timeout.setSuffix(" 秒")
        self.sp_timeout.setValue(int(self.cfg["api.timeout"]))

        form.addRow("接口地址", self.ed_base)
        form.addRow("API Key", key_row)
        form.addRow("视觉模型", self.ed_vision)
        form.addRow("文字模型", self.ed_text)
        form.addRow("附加参数", self.ed_extra)
        form.addRow("请求超时", self.sp_timeout)
        c1.addLayout(form)
        lay.addWidget(card_api)

        # 卡片 2：连接测试 & 本地持久化路径
        card_test, c2 = _make_card("连接测试")
        self.btn_test_text = QPushButton("测试文字模型")
        self.btn_test_vision = QPushButton("测试视觉模型")
        self.lbl_test = QLabel("")
        self.lbl_test.setTextFormat(Qt.PlainText)
        self.lbl_test.setWordWrap(True)
        test_row = QHBoxLayout()
        test_row.setSpacing(8)
        test_row.addWidget(self.btn_test_text)
        test_row.addWidget(self.btn_test_vision)
        test_row.addStretch(1)
        c2.addLayout(test_row)
        c2.addWidget(self.lbl_test)
        self.lbl_test.hide()

        self.lbl_cfg_path = QLabel(str(self.cfg.path))
        self.lbl_cfg_path.setProperty("role", "caption")
        self.lbl_cfg_path.setTextFormat(Qt.PlainText)
        self.lbl_cfg_path.setWordWrap(True)
        self.lbl_cfg_path.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_cfg_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_cfg_path.setToolTip(f"{self.cfg.path}\n所有设置（含 Base URL 与 API Key）保存在本地用户目录，升级版本不丢失")
        self.btn_open_cfg = QPushButton("打开目录")
        self.btn_open_cfg.setFixedWidth(84)
        self.btn_open_cfg.setToolTip("在文件资源管理器中打开本地配置文件所在目录")
        self.btn_open_cfg.clicked.connect(self._open_config_dir)
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(8)
        cfg_lbl = QLabel("配置位置")
        cfg_row.addWidget(cfg_lbl)
        cfg_row.addWidget(self.lbl_cfg_path, 1)
        cfg_row.addWidget(self.btn_open_cfg)
        c2.addLayout(cfg_row)
        lay.addWidget(card_test)
        lay.addStretch(1)

        self.btn_test_text.clicked.connect(lambda: self._run_test(vision=False))
        self.btn_test_vision.clicked.connect(lambda: self._run_test(vision=True))
        return w

    def _open_config_dir(self) -> None:
        try:
            folder = self.cfg.path.parent
            folder.mkdir(parents=True, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(str(folder))  # type: ignore[attr-defined]
        except OSError as e:
            self.set_error(f"无法打开配置目录：{e}")

    def _toggle_key_visibility(self) -> None:
        self._key_visible = not self._key_visible
        self.ed_key.setEchoMode(QLineEdit.Normal if self._key_visible else QLineEdit.Password)
        self.btn_key_eye.setText("隐藏" if self._key_visible else "显示")

    def set_error(self, message: str) -> None:
        self.lbl_error.setText(message)
        self.lbl_error.setVisible(bool(message))

    # ==================================================================
    # 快捷键页
    # ==================================================================
    def _build_hotkey_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        card, c = _make_card("全局快捷键")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.hk_capture = HotkeyEdit(self.cfg["hotkeys.capture"])
        self.hk_input = HotkeyEdit(self.cfg["hotkeys.input"])
        self.hk_recapture = HotkeyEdit(self.cfg["hotkeys.recapture"])
        form.addRow("截图翻译", self.hk_capture)
        form.addRow("输入翻译", self.hk_input)
        form.addRow("重翻上次区域", self.hk_recapture)
        c.addLayout(form)
        lay.addWidget(card)

        tip = QLabel("如果快捷键与游戏冲突，可以改用 Ctrl + Alt + 字母。")
        tip.setWordWrap(True)
        tip.setProperty("role", "caption")
        lay.addWidget(tip)
        lay.addStretch(1)
        return w

    # ==================================================================
    # 翻译与偏好页
    # ==================================================================
    def _build_prefs_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        card_t, ct = _make_card("语言与显示")
        form_t = QFormLayout()
        form_t.setLabelAlignment(Qt.AlignLeft)
        form_t.setHorizontalSpacing(14)
        form_t.setVerticalSpacing(10)
        form_t.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.cmb_lang = QComboBox()
        for code, zh, _en in LANGUAGES:
            self.cmb_lang.addItem(zh, code)
        self._select_data(self.cmb_lang, self.cfg["target_language"])
        self.cmb_upscale = QComboBox()
        for f, label in [(1, "1×（原图）"), (2, "2×（推荐）"), (3, "3×（小字体更清晰）")]:
            self.cmb_upscale.addItem(label, f)
        self._select_data(self.cmb_upscale, int(self.cfg["upscale"]))
        self.cmb_upscale.setToolTip("游戏内聊天字体往往较小，适当放大后视觉模型识别更准确")
        self.sp_font = QSpinBox()
        self.sp_font.setRange(9, 22)
        self.sp_font.setMaximumWidth(118)
        self.sp_font.setSuffix(" pt")
        self.sp_font.setValue(int(self.cfg["font_size"]))
        form_t.addRow("默认目标语言", self.cmb_lang)
        form_t.addRow("截图放大倍数", self.cmb_upscale)
        form_t.addRow("译文悬浮窗字号", self.sp_font)
        ct.addLayout(form_t)
        lay.addWidget(card_t)

        card_i, ci = _make_card("输入翻译")
        self.chk_auto_copy = QCheckBox("翻译完成后自动复制到剪贴板")
        self.chk_auto_copy.setChecked(bool(self.cfg["auto_copy"]))
        self.chk_auto_copy.setToolTip("按 Enter 翻译完成后立即写入剪贴板，按 Enter 或 Esc 关闭弹窗回游戏直接 Ctrl+V")
        self.chk_no_focus = QCheckBox("输入弹窗不抢游戏焦点（实验性）")
        self.chk_no_focus.setChecked(bool(self.cfg["input_popup_no_focus"]))
        self.chk_no_focus.setToolTip(
            "普通模式：弹窗激活自己（无边框窗口下游戏不会最小化）。\n"
            "本模式：游戏始终是前台窗口，把键盘和输入法借给弹窗，适合一失焦就最小化的独占全屏游戏。\n"
            "代价：若游戏通过 Raw Input 读键盘，打字时游戏也会看到按键。")
        ci.addWidget(self.chk_auto_copy)
        ci.addWidget(self.chk_no_focus)
        lay.addWidget(card_i)
        lay.addStretch(1)
        return w

    def _build_pet_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, body = _make_card("鲸鱼娘")
        self.chk_pet_enabled = QCheckBox("显示桌宠")
        self.chk_pet_enabled.setChecked(bool(self.cfg["pet.enabled"]))
        self.chk_pet_animated = QCheckBox("播放动画")
        self.chk_pet_animated.setChecked(bool(self.cfg["pet.animated"]))
        self.cmb_pet_size = QComboBox()
        for key, label, _ in PET_SIZES:
            self.cmb_pet_size.addItem(label, key)
        self._load_pet_size(self.cfg["pet.size"])
        self._pet_reset_position = False
        self.btn_pet_reset_position = QPushButton("重置桌宠位置")
        self.btn_pet_reset_position.clicked.connect(self._reset_pet_position)
        size_row = QFormLayout()
        size_row.addRow("桌宠尺寸", self.cmb_pet_size)
        body.addWidget(self.chk_pet_enabled)
        body.addWidget(self.chk_pet_animated)
        body.addLayout(size_row)
        body.addWidget(self.btn_pet_reset_position, alignment=Qt.AlignLeft)
        credits = QLabel(
            '<a href="https://space.bilibili.com/4168597">角色设计 · ZipZipPipe</a>'
            '　<a href="https://github.com/vlln/whale-girl#state-preview">动作素材 · whale-girl</a>'
        )
        credits.setTextFormat(Qt.RichText)
        credits.setOpenExternalLinks(True)
        body.addWidget(credits)
        layout.addWidget(card)

        refresh = QPushButton("刷新应用列表")
        refresh.clicked.connect(self._refresh_pet_apps)
        apps_card, apps_body = _make_card("隐藏桌宠的应用", refresh)
        hint = QLabel("勾选应用并保存。切到已勾选的应用时隐藏桌宠，切走后恢复置顶。")
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        apps_body.addWidget(hint)
        self.list_pet_apps = QListWidget()
        self.list_pet_apps.setObjectName("petAppList")
        self.list_pet_apps.setAccessibleName("隐藏桌宠的应用")
        self.list_pet_apps.setFixedHeight(142)
        apps_body.addWidget(self.list_pet_apps)
        self.lbl_no_pet_apps = QLabel("没有检测到已打开的应用。打开应用后点击刷新。")
        self.lbl_no_pet_apps.setWordWrap(True)
        self.lbl_no_pet_apps.setProperty("role", "muted")
        apps_body.addWidget(self.lbl_no_pet_apps)
        self._running_pet_apps: list[str] = []
        self._populate_pet_apps(pet_hidden_apps(self.cfg["pet.hidden_apps"]))
        self.list_pet_apps.itemChanged.connect(lambda _item: self.edited.emit())
        layout.addWidget(apps_card)
        layout.addStretch(1)
        return page

    def _selected_pet_apps(self) -> list[str]:
        items = (self.list_pet_apps.item(i) for i in range(self.list_pet_apps.count()))
        return [item.data(Qt.UserRole) for item in items if item.checkState() == Qt.Checked]

    def _refresh_pet_apps(self) -> None:
        self._running_pet_apps = list_running_window_apps()
        self._populate_pet_apps(self._selected_pet_apps())

    def _populate_pet_apps(self, selected: list[str]) -> None:
        checked = {ntpath.normcase(path): path for path in selected}
        running = {ntpath.normcase(path): path for path in self._running_pet_apps}
        paths = running | checked
        with QSignalBlocker(self.list_pet_apps):
            self.list_pet_apps.clear()
            for key in sorted(paths, key=lambda key: (ntpath.basename(key), key)):
                path = paths[key]
                title = ntpath.basename(path)
                if key not in running:
                    title += "（未检测到窗口）"
                item = QListWidgetItem(title)
                item.setToolTip(path)
                item.setData(Qt.UserRole, path)
                item.setCheckState(Qt.Checked if key in checked else Qt.Unchecked)
                self.list_pet_apps.addItem(item)
        self.list_pet_apps.setVisible(bool(paths))
        self.lbl_no_pet_apps.setVisible(not paths)

    def _reset_pet_position(self) -> None:
        self._pet_reset_position = True
        self.btn_pet_reset_position.setEnabled(False)
        self.edited.emit()

    def sync_pet_enabled(self, enabled: bool) -> None:
        # 托盘的立即操作只同步显示开关，保留设置页的其他未保存修改。
        self._saved["pet_enabled"] = enabled
        with QSignalBlocker(self.chk_pet_enabled):
            self.chk_pet_enabled.setChecked(enabled)
        self.edited.emit()

    def _load_pet_size(self, value: str | None) -> None:
        self._select_data(self.cmb_pet_size, value if any(value == key for key, _, _ in PET_SIZES) else "medium")

    @staticmethod
    def _select_data(combo: QComboBox, value: Any) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    # ==================================================================
    # 取值 / 脏检查
    # ==================================================================
    def snapshot(self) -> dict[str, Any]:
        return {
            "base": self.ed_base.text(), "key": self.ed_key.text(), "vision": self.ed_vision.text(),
            "text": self.ed_text.text(), "extra": self.ed_extra.text(), "timeout": self.sp_timeout.value(),
            "hk_capture": self.hk_capture.spec, "hk_input": self.hk_input.spec, "hk_recapture": self.hk_recapture.spec,
            "lang": self.cmb_lang.currentData(), "upscale": self.cmb_upscale.currentData(),
            "font": self.sp_font.value(),
            "auto_copy": self.chk_auto_copy.isChecked(),
            "no_focus": self.chk_no_focus.isChecked(),
            "pet_enabled": self.chk_pet_enabled.isChecked(),
            "pet_animated": self.chk_pet_animated.isChecked(),
            "pet_size": self.cmb_pet_size.currentData(),
            "pet_hidden_apps": self._selected_pet_apps(),
            "pet_reset_position": self._pet_reset_position,
        }

    def is_dirty(self) -> bool:
        return self.snapshot() != self._saved

    def mark_saved(self) -> None:
        self._saved = self.snapshot()
        self.edited.emit()

    def load_from_cfg(self) -> None:
        c = self.cfg
        for hk in (self.hk_capture, self.hk_input, self.hk_recapture):
            hk.stop_recording()
        self.ed_base.setText(c["api.base_url"])
        self.ed_key.setText(c["api.api_key"])
        self.ed_vision.setText(c["api.vision_model"])
        self.ed_text.setText(c["api.text_model"])
        self.ed_extra.setText(json.dumps(c["api.extra_body"], ensure_ascii=False))
        self.sp_timeout.setValue(int(c["api.timeout"]))
        self.hk_capture.set_spec(c["hotkeys.capture"])
        self.hk_input.set_spec(c["hotkeys.input"])
        self.hk_recapture.set_spec(c["hotkeys.recapture"])
        self._select_data(self.cmb_lang, c["target_language"])
        self._select_data(self.cmb_upscale, int(c["upscale"]))
        self.sp_font.setValue(int(c["font_size"]))
        self.chk_auto_copy.setChecked(bool(c["auto_copy"]))
        self.chk_no_focus.setChecked(bool(c["input_popup_no_focus"]))
        self.chk_pet_enabled.setChecked(bool(c["pet.enabled"]))
        self.chk_pet_animated.setChecked(bool(c["pet.animated"]))
        self._load_pet_size(c["pet.size"])
        self._populate_pet_apps(pet_hidden_apps(c["pet.hidden_apps"]))
        self._pet_reset_position = False
        self.btn_pet_reset_position.setEnabled(True)
        self.set_error("")
        self.mark_saved()

    # ==================================================================
    # 校验 / 保存 / 恢复默认
    # ==================================================================
    def collect_api(self) -> tuple[LLMClient, str, str] | None:
        extra: Any = {}
        text = self.ed_extra.text().strip()
        if text and text != "{}":
            try:
                extra = json.loads(text)
                if not isinstance(extra, dict):
                    raise ValueError
            except ValueError:
                self.set_error("「附加参数」必须是 JSON 对象，例如：{\"thinking\": {\"type\": \"disabled\"}}；不需要就留空或填 {}")
                return None
        self.set_error("")
        client = LLMClient(self.ed_base.text(), self.ed_key.text(), self.sp_timeout.value(), extra)
        return client, self.ed_vision.text().strip(), self.ed_text.text().strip()

    def validate_hotkeys(self) -> str:
        seen: dict[str, str] = {}
        for name, widget, original in (
            ("截图翻译", self.hk_capture, self.cfg["hotkeys.capture"]),
            ("输入翻译", self.hk_input, self.cfg["hotkeys.input"]),
            ("重翻上次区域", self.hk_recapture, self.cfg["hotkeys.recapture"]),
        ):
            spec = widget.spec
            if not spec:
                continue
            if spec in seen:
                return f"「{name}」和「{seen[spec]}」用了同一个快捷键 {hotkey_display(spec)}"
            seen[spec] = name
            if spec != original and not hotkey_is_available(spec):
                return f"快捷键 {hotkey_display(spec)} 已被其它程序占用，请换一个"
        return ""

    def save_to_cfg(self, *, confirm_no_key: bool = True) -> bool:
        for hk in (self.hk_capture, self.hk_input, self.hk_recapture):
            hk.stop_recording()
        err = self.validate_hotkeys()
        if err:
            self.set_error(err)
            return False
        got = self.collect_api()
        if not got:
            return False
        client, vision_model, text_model = got
        if not self.ed_key.text().strip() and confirm_no_key:
            if QMessageBox.question(self, "还没有填 API Key", "没有 API Key 就无法翻译。仍要保存并稍后再填吗？") \
                    != QMessageBox.Yes:
                return False
        c = self.cfg
        c["api.base_url"] = client.base_url
        c["api.api_key"] = client.api_key
        c["api.vision_model"] = vision_model
        c["api.text_model"] = text_model
        c["api.extra_body"] = client.extra_body
        c["api.timeout"] = self.sp_timeout.value()
        c["hotkeys.capture"] = self.hk_capture.spec
        c["hotkeys.input"] = self.hk_input.spec
        c["hotkeys.recapture"] = self.hk_recapture.spec
        c["target_language"] = self.cmb_lang.currentData()
        c["upscale"] = int(self.cmb_upscale.currentData())
        c["font_size"] = self.sp_font.value()
        c["auto_copy"] = self.chk_auto_copy.isChecked()
        c["input_popup_no_focus"] = self.chk_no_focus.isChecked()
        c["pet.enabled"] = self.chk_pet_enabled.isChecked()
        c["pet.animated"] = self.chk_pet_animated.isChecked()
        c["pet.size"] = self.cmb_pet_size.currentData()
        c["pet.hidden_apps"] = self._selected_pet_apps()
        if self._pet_reset_position:
            c["pet.position"] = None
        try:
            c.save()
        except OSError as e:
            self.set_error(f"配置文件写入失败：{e}\n{c.path}")
            return False
        self.set_error("")
        self._pet_reset_position = False
        self.btn_pet_reset_position.setEnabled(True)
        self.mark_saved()
        return True

    def reset_defaults(self, confirmed: bool = False) -> None:
        if not confirmed and QMessageBox.question(
                self, "恢复默认", "确定把所有设置恢复为默认值吗？（API Key 会被清空，点「保存」后生效）") \
                != QMessageBox.Yes:
            return
        d = cfgmod.DEFAULTS
        self.ed_base.setText(d["api"]["base_url"])
        self.ed_key.setText("")
        self.ed_vision.setText(d["api"]["vision_model"])
        self.ed_text.setText(d["api"]["text_model"])
        self.ed_extra.setText(json.dumps(d["api"]["extra_body"], ensure_ascii=False))
        self.sp_timeout.setValue(int(d["api"]["timeout"]))
        self.hk_capture.set_spec(d["hotkeys"]["capture"])
        self.hk_input.set_spec(d["hotkeys"]["input"])
        self.hk_recapture.set_spec(d["hotkeys"]["recapture"])
        self._select_data(self.cmb_lang, d["target_language"])
        self._select_data(self.cmb_upscale, int(d["upscale"]))
        self.sp_font.setValue(int(d["font_size"]))
        self.chk_auto_copy.setChecked(bool(d["auto_copy"]))
        self.chk_no_focus.setChecked(bool(d["input_popup_no_focus"]))
        self.chk_pet_enabled.setChecked(d["pet"]["enabled"])
        self.chk_pet_animated.setChecked(d["pet"]["animated"])
        self._select_data(self.cmb_pet_size, d["pet"]["size"])
        self._populate_pet_apps(d["pet"]["hidden_apps"])
        self._reset_pet_position()
        self.set_error("")

    # ==================================================================
    # 测试连接
    # ==================================================================
    def _run_test(self, vision: bool) -> None:
        if self._test_thread and self._test_thread.isRunning():
            return
        got = self.collect_api()
        if not got:
            return
        client, vision_model, text_model = got
        model = vision_model if vision else text_model
        if not model:
            self.set_error("请先填写要测试的模型名")
            return
        self.btn_test_text.setEnabled(False)
        self.btn_test_vision.setEnabled(False)
        self.lbl_test.setStyleSheet(f"color: {MUTED};")
        self.lbl_test.show()
        self.lbl_test.setText(f"正在测试 {model} …")
        self._test_thread = _TestThread(client, model, _make_test_image_b64() if vision else "", self)
        self._test_thread.done.connect(self._on_test_done)
        self._test_thread.start()

    def _on_test_done(self, ok: bool, msg: str) -> None:
        self.btn_test_text.setEnabled(True)
        self.btn_test_vision.setEnabled(True)
        self.lbl_test.setStyleSheet(f"color: {SUCCESS if ok else ERROR};")
        self.lbl_test.setText(("连接成功，模型回复：" if ok else "失败：") + msg)

    def stop_test(self) -> None:
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.requestInterruption()
