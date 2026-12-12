"""需要 PySide6 的界面冒烟测试（离屏运行，不会弹窗、不会向任何窗口发送按键）。

运行：.venv\\Scripts\\python.exe -m unittest tests.test_gui -v
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = ROOT / "tests" / "_tmp_gui"

import app  # noqa: E402,F401  先触发 app.runtime.preload_system_icu()，再导入 PySide6

from PySide6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QImage, QKeyEvent, QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config as cfgmod  # noqa: E402
from app.capture import DesktopSnapshot, grab_region, image_to_png_base64, upscale_image  # noqa: E402
from app.config import Config  # noqa: E402
from app.ui.input_popup import InputPopup  # noqa: E402
from app.ui.region_selector import RegionSelector  # noqa: E402
from app.ui.result_window import ResultWindow  # noqa: E402
from app.ui.settings_dialog import HotkeyEdit, SettingsDialog  # noqa: E402
from app.ui.style import DARK_QSS, make_app_icon  # noqa: E402

APP: QApplication | None = None


def spin(ms: int = 50) -> None:
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        APP.processEvents()
        time.sleep(0.005)


def make_image(w: int = 120, h: int = 60, color="#336699") -> QImage:
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(color)
    return img


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        global APP
        if APP is None:
            APP = QApplication.instance() or QApplication([])
            APP.setStyleSheet(DARK_QSS)
        cls.app = APP

    def setUp(self) -> None:
        shutil.rmtree(TMP, ignore_errors=True)
        TMP.mkdir(parents=True)
        self.cfg = Config(TMP / "config.json")


class StyleAndCaptureTests(_Base):
    def test_icon_and_qss(self) -> None:
        icon = make_app_icon()
        self.assertFalse(icon.isNull())
        self.assertIn("QComboBox", DARK_QSS)

    def test_png_encoding_and_upscale(self) -> None:
        img = make_image(120, 60)
        b64 = image_to_png_base64(img)
        raw = base64.b64decode(b64)
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        up = upscale_image(img, 2)
        self.assertEqual((up.width(), up.height()), (240, 120))
        self.assertEqual((upscale_image(img, 1).width()), 120)
        self.assertEqual(upscale_image(img, 0).width(), 120)
        self.assertEqual(image_to_png_base64(QImage()), "")

    def test_grab_region_does_not_crash(self) -> None:
        img = grab_region(QRect(0, 0, 40, 30))
        # 离屏平台可能抓不到内容，但不应该抛异常；抓到的话尺寸必须正确
        if not img.isNull():
            self.assertEqual((img.width(), img.height()), (40, 30))

    def test_snapshot_crop_spans_monitors_with_different_scaling(self) -> None:
        left, right = QRect(-100, 0, 100, 80), QRect(0, 0, 100, 80)
        snapshot = DesktopSnapshot(left.united(right), [
            (left, make_image(100, 80, "#ff0000")), (right, make_image(200, 160, "#0000ff")),
        ])
        cropped = snapshot.crop(QRect(-10, 10, 20, 20))
        self.assertEqual((cropped.width(), cropped.height()), (40, 40))
        self.assertEqual(cropped.pixelColor(19, 0).name(), "#ff0000")
        self.assertEqual(cropped.pixelColor(20, 0).name(), "#0000ff")


class RegionSelectorTests(_Base):
    def test_finish_emits_region_and_cancel(self) -> None:
        got: list[QRect] = []
        cancelled: list[int] = []
        bounds = self.app.primaryScreen().geometry()
        snapshot = DesktopSnapshot(bounds, [(bounds, make_image(bounds.width(), bounds.height()))])
        s = RegionSelector(snapshot, QRect(5, 5, 50, 40))
        s.regionSelected.connect(lambda r: got.append(QRect(r)))
        s.cancelled.connect(lambda: cancelled.append(1))
        s.begin()
        spin()
        self.assertEqual(s.geometry(), self.app.primaryScreen().virtualGeometry())
        s._finish(QRect(10, 20, 300, 200))
        spin()
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0].x(), got[0].y(), got[0].width(), got[0].height()), (10, 20, 300, 200))
        # s 带 WA_DeleteOnClose，close() 之后对象已销毁，不能再访问

        s2 = RegionSelector(snapshot)
        s2.cancelled.connect(lambda: cancelled.append(1))
        s2._finish(None)
        spin()
        self.assertEqual(len(cancelled), 1)


class ResultWindowTests(_Base):
    def test_result_layout_and_controls(self) -> None:
        w = ResultWindow(13)
        self.assertFalse(w.isVisible())
        w.set_busy(True)
        self.assertFalse(w.btn_refresh.isEnabled())
        self.assertIn("正在", w.status.text())
        w.set_result("玩家A：你好\n玩家B：mid or feed", "800×400")
        self.assertEqual(w.text.toPlainText(), "玩家A：你好\n玩家B：mid or feed")
        self.assertTrue(w.btn_refresh.isEnabled())
        self.assertIn("800×400", w.status.text())
        h_short = w.height()
        w.set_result("\n".join(f"玩家{i}：这是第 {i} 行译文" for i in range(60)))
        self.assertGreater(w.height(), h_short)
        self.assertLessEqual(w.height(), self.app.primaryScreen().availableGeometry().height() * 0.6 + 1)

        w.set_error("API Key 无效")
        self.assertIn("API Key", w.status.text())
        w.set_unchanged()
        self.assertIn("画面无变化", w.status.text())

    def test_auto_refresh_cycle_and_pin(self) -> None:
        w = ResultWindow()
        seen: list[int] = []
        w.autoRefreshChanged.connect(seen.append)
        w._cycle_auto()
        self.assertEqual(seen, [5])
        self.assertIn("5s", w.btn_auto.text())
        w.set_auto_refresh(30)  # 外部设置：只更新显示，不回发信号
        self.assertEqual(seen, [5])
        self.assertIn("30s", w.btn_auto.text())
        w._cycle_auto()  # 30 -> 0
        self.assertEqual(seen[-1], 0)
        w.set_auto_refresh(7)  # 非法值 -> 关闭
        self.assertIn("关", w.btn_auto.text())
        self.assertTrue(w._pinned)
        w.toggle_pin()
        self.assertFalse(w._pinned)
        self.assertEqual(w.btn_pin.text(), "置顶")
        w.toggle_pin()
        self.assertTrue(w._pinned)

    def test_place_near_region(self) -> None:
        w = ResultWindow()
        region = QRect(100, 100, 500, 300)
        w.set_result("hello")
        w.set_region(region)
        g = w.geometry()
        self.assertEqual(g.x(), region.x())
        self.assertEqual(g.y(), region.y() + region.height() + 8)  # 贴在下方
        self.assertGreaterEqual(g.width(), 500)
        # 贴近屏幕底部时应翻到区域上方
        screen = self.app.primaryScreen()
        bottom_region = QRect(0, screen.availableGeometry().bottom() - 60, 500, 60)
        w.set_region(bottom_region)
        self.assertLess(w.geometry().bottom(), bottom_region.top() + 1)
        w.close()


class InputPopupTests(_Base):
    def test_translate_and_copy_flow(self) -> None:
        from app.winutil import get_clipboard_text, set_clipboard_text

        original = get_clipboard_text()
        p = InputPopup()
        try:
            p.set_lang("ja")
            p.set_auto_copy(True)
            self.assertEqual(p.current_lang(), "ja")

            translated: list[tuple[str, str]] = []
            copied: list[str] = []
            p.translateRequested.connect(lambda zh, lang: translated.append((zh, lang)))
            p.copyAndCloseRequested.connect(copied.append)

            p.request_translate()
            self.assertEqual(translated, [])  # 空输入不触发
            p.input.setText("  推塔  ")
            p.request_translate()
            self.assertEqual(translated, [("推塔", "ja")])
            p.set_translating(True)
            self.assertFalse(p.btn_translate.isEnabled())
            self.assertFalse(p.btn_send.isEnabled())
            p.set_result("Push the tower")
            self.assertTrue(p.btn_send.isEnabled())
            self.assertEqual(p.result.toPlainText(), "Push the tower")
            # 开启 auto_copy：翻译完成后即自动写入剪贴板
            self.assertEqual(get_clipboard_text(), "Push the tower")
            self.assertIn("已自动复制", p.status.text())

            p._do_copy_close()
            self.assertEqual(copied, ["Push the tower"])

            # Ctrl+Enter：中文没改 => 直接复制并关闭；中文改了 => 先翻译再复制关闭
            p._do_copy_close()
            self.assertEqual(len(copied), 2)
            p.input.setText("打野")
            p._ctrl_enter()
            self.assertEqual(translated[-1], ("打野", "ja"))
            p.set_result("Jungle")
            self.assertEqual(copied[-1], "Jungle")
            p.set_error("网络错误")
            self.assertIn("网络错误", p.status.text())
        finally:
            p.close()
            if original:
                set_clipboard_text(original)

    def test_popup_shows_target_and_focuses_input(self) -> None:
        from app.winutil import get_clipboard_text, set_clipboard_text

        original = get_clipboard_text()
        p = InputPopup()
        try:
            p.result.setPlainText("old stale translation")
            p.popup("Valorant")
            spin()
            self.assertTrue(p.isVisible())
            self.assertIn("Valorant", p.target.text())
            self.assertEqual(p.result.toPlainText(), "")  # 每次唤起清空上次译文，避免误发旧文本
            self.assertIs(self.app.focusWidget() or p.input, p.input)
            # 直接输入中文点「复制并关闭」（译文框为空）：应自动先翻译再复制关闭
            translated: list[tuple[str, str]] = []
            copied: list[str] = []
            p.translateRequested.connect(lambda zh, lang: translated.append((zh, lang)))
            p.copyAndCloseRequested.connect(copied.append)
            p.input.setText("撤退")
            p._do_copy_close()
            self.assertEqual(len(translated), 1)
            self.assertEqual(translated[0][0], "撤退")
            p.set_result("Retreat")
            self.assertEqual(copied, ["Retreat"])
        finally:
            p.close()
            if original:
                set_clipboard_text(original)


class SettingsDialogTests(_Base):
    def test_hotkey_edit_recording(self) -> None:
        hk = HotkeyEdit("alt+t")
        seen: list[str] = []
        hk.changed.connect(seen.append)
        self.assertEqual(hk.display.text(), "Alt + T")
        hk.start_recording()
        self.assertIn("请按下", hk.display.text())
        # 只按修饰键：仍在录制
        hk.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Alt, Qt.KeyboardModifier.AltModifier))
        self.assertTrue(hk._recording)
        # Alt+T（nativeVirtualKey 为空时走 Qt.Key 兜底）
        hk.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_T, Qt.KeyboardModifier.AltModifier))
        self.assertFalse(hk._recording)
        self.assertEqual(hk.spec, "alt+t")
        self.assertEqual(seen[-1], "alt+t")
        hk.start_recording()
        hk.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.KeyboardModifier.NoModifier))
        self.assertFalse(hk._recording)
        self.assertEqual(hk.spec, "alt+t")
        # Ctrl+Shift+F9
        hk.start_recording()
        mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        hk.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F9, mods))
        self.assertEqual(hk.spec, "ctrl+shift+f9")
        self.assertEqual(hk.display.text(), "Ctrl + Shift + F9")
        hk.btn_clear.click()
        self.assertEqual(hk.spec, "")
        self.assertEqual(hk.display.text(), "（未设置）")

    def test_save_roundtrip_and_validation(self) -> None:
        self.cfg["api.api_key"] = "sk-original"
        dlg = SettingsDialog(self.cfg, first_run=True)
        self.assertEqual(dlg.ed_key.text(), "sk-original")
        self.assertIn("glm", dlg.ed_vision.text())
        dlg.ed_key.setText("sk-new")
        dlg.ed_vision.setText("my-vision")
        dlg.ed_text.setText("my-text")
        dlg.ed_base.setText("https://example.com/v1/")
        dlg.ed_extra.setText('{"a": 1}')
        dlg.hk_capture.set_spec("ctrl+alt+shift+f22")
        dlg._select_data(dlg.cmb_lang, "ko")
        dlg._select_data(dlg.cmb_upscale, 3)
        dlg.chk_auto_copy.setChecked(False)
        dlg._on_save()
        self.assertTrue(dlg.result(), "对话框应已关闭")

        reloaded = Config(TMP / "config.json")
        self.assertEqual(reloaded["api.api_key"], "sk-new")
        self.assertEqual(reloaded["api.base_url"], "https://example.com/v1")
        self.assertEqual(reloaded["api.extra_body"], {"a": 1})
        self.assertEqual(reloaded["api.vision_model"], "my-vision")
        self.assertEqual(reloaded["hotkeys.capture"], "ctrl+alt+shift+f22")
        self.assertEqual(reloaded["target_language"], "ko")
        self.assertEqual(reloaded["upscale"], 3)
        self.assertFalse(reloaded["auto_copy"])

    def test_duplicate_hotkeys_rejected(self) -> None:
        dlg = SettingsDialog(self.cfg)
        dlg.hk_capture.set_spec("ctrl+alt+p")
        dlg.hk_input.set_spec("ctrl+alt+p")
        dlg._on_save()
        self.assertFalse(dlg.result())
        self.assertIn("同一个快捷键", dlg.lbl_save_error.text())
        dlg.reject()

    def test_bad_extra_body_rejected(self) -> None:
        dlg = SettingsDialog(self.cfg)
        dlg.ed_extra.setText("not json")
        self.assertIsNone(dlg._collect_api())
        self.assertIn("JSON", dlg.lbl_save_error.text())
        dlg.ed_extra.setText("[1, 2]")
        self.assertIsNone(dlg._collect_api())
        dlg.ed_extra.setText("")
        self.assertIsNotNone(dlg._collect_api())
        self.assertEqual(dlg.lbl_save_error.text(), "")
        dlg.reject()

    def test_reset_defaults(self) -> None:
        dlg = SettingsDialog(self.cfg)
        dlg.ed_vision.setText("changed")
        dlg._on_reset(confirmed=True)
        self.assertEqual(dlg.ed_vision.text(), cfgmod.DEFAULTS["api"]["vision_model"])
        self.assertEqual(dlg.hk_capture.spec, cfgmod.DEFAULTS["hotkeys"]["capture"])
        dlg.reject()


class _FakeTranslator:
    def __init__(self) -> None:
        self.image_calls = 0
        self.text_calls: list[tuple[str, str]] = []

    def translate_screenshot(self, b64, model):  # noqa: D401
        self.image_calls += 1
        return "玩家A：let's push mid\n玩家B：ok"

    def translate_text(self, zh, lang, model):  # noqa: D401
        self.text_calls.append((zh, lang))
        return "Push mid"


class TranslatorAppTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        from app import app as appmod

        self.appmod = appmod
        self._orig_grab = appmod.grab_region
        self._orig_desktop = appmod.grab_desktop
        self._orig_cfg_path = cfgmod.default_config_path
        appmod.grab_region = lambda rect: make_image(max(1, rect.width()), max(1, rect.height()))
        bounds = self.app.primaryScreen().geometry()
        appmod.grab_desktop = lambda: DesktopSnapshot(bounds, [(bounds, make_image(
            bounds.width(), bounds.height(), "#774499"))])
        cfgmod.default_config_path = lambda: TMP / "app_config.json"
        self.controller = appmod.TranslatorApp(self.app)
        self.controller.translator = _FakeTranslator()  # type: ignore[assignment]

    def tearDown(self) -> None:
        c = self.controller
        if c.pet is not None:
            c.pet.stop()
            c.pet.close()
        c.auto_timer.stop()
        c.hotkeys.clear()
        if c._selector is not None:
            c._selector.hide()
            c._selector.deleteLater()
            c._selector = None
        if c.main_win is not None:
            c.main_win.prepare_quit()
            c.main_win.close()
        c.result_win.close()
        c.popup.close()
        c.toast.close()
        self.appmod.grab_region = self._orig_grab
        self.appmod.grab_desktop = self._orig_desktop
        cfgmod.default_config_path = self._orig_cfg_path
        spin(30)
        super().tearDown()

    def test_tray_labels_follow_config(self) -> None:
        self.assertIn("Alt + T", self.controller.tray.act_capture.text())
        self.assertIn("Alt + E", self.controller.tray.act_input.text())
        self.assertIn("Alt + S", self.controller.tray.act_refresh.text())
        self.controller.cfg["hotkeys.capture"] = "ctrl+alt+k"
        self.controller.tray.update_hotkey_labels()
        self.assertIn("Ctrl + Alt + K", self.controller.tray.act_capture.text())

    def test_pet_settings_motion_and_capture(self) -> None:
        from PySide6.QtTest import QTest
        from app.ui.desktop_pet import ANIMATIONS, PetSprites

        c = self.controller
        self.assertEqual(c.cfg["pet.size"], "medium")
        c.start(show_window=False)
        pet = c.pet
        self.assertTrue(pet.isVisible())
        self.assertTrue(pet.windowFlags() & Qt.WindowStaysOnTopHint)
        self.assertTrue(pet.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        self.assertEqual(pet.width(), 160)
        self.assertTrue(pet._animation_timer.isActive())
        for name, frames in ANIMATIONS.items():
            pixmaps = [pet.sprites.frame(name, index) for index, _ in frames]
            self.assertTrue(all(not pixmap.isNull() for pixmap in pixmaps))
            self.assertNotEqual(pixmaps[0].cacheKey(), pet.sprites.still.cacheKey())
        sprites = PetSprites(TMP)
        sprites.still = pet.sprites.still
        self.assertEqual(sprites.frame("work", 0).cacheKey(), pet.sprites.still.cacheKey())

        before_drag = pet.pos()
        center = pet.rect().center()
        QTest.mousePress(pet, Qt.LeftButton, pos=center)
        QTest.mouseMove(pet, center - QPoint(60, 40))
        self.assertEqual(pet._state, "drag")
        self.assertTrue(pet._animation_timer.isActive())
        first_drag_frame = pet._frame.cacheKey()
        for _ in range(len(ANIMATIONS["drag"]) - 1):
            pet._advance()
            self.assertNotEqual(pet._frame.cacheKey(), first_drag_frame)
        pet._advance()
        self.assertEqual(pet._frame.cacheKey(), first_drag_frame)
        QTest.mouseRelease(pet, Qt.LeftButton, pos=center)
        self.assertEqual(pet._state, "idle")
        self.assertFalse(pet._click_timer.isActive())
        self.assertNotEqual(pet.pos(), before_drag)
        saved = Config(c.cfg.path)["pet.position"]
        self.assertEqual(saved, [pet.x(), pet.y()])

        pet._menu.actions()[0].trigger()
        self.assertEqual(c.main_win._stack.currentIndex(), c.main_win.PAGE_PET)
        c.main_win.form.chk_pet_animated.setChecked(False)
        c.main_win.form.cmb_pet_size.setCurrentIndex(2)
        c.main_win.form.btn_pet_reset_position.click()
        self.assertTrue(c.main_win.save(confirm_no_key=False))
        self.assertEqual(pet.width(), 208)
        self.assertIsNone(c.cfg["pet.position"])
        self.assertFalse(pet._animation_timer.isActive())
        self.assertEqual(pet._frame.cacheKey(), pet.sprites.still.cacheKey())

        c.tray.act_pet.trigger()
        self.assertFalse(pet.isVisible())
        self.assertFalse(c.main_win.form.is_dirty())
        c.tray.act_pet.trigger()
        self.assertTrue(pet.isVisible())

        fake_desktop = self.appmod.grab_desktop

        def grab_while_hidden():
            self.assertFalse(pet.isVisible())
            return fake_desktop()

        with patch.object(self.appmod, "grab_desktop", grab_while_hidden):
            c.start_capture()
        self.assertFalse(pet.isVisible())
        c._selector.close()
        self.assertTrue(pet.isVisible())
        rect = pet.geometry().intersected(QRect(pet.pos(), pet.size() / 2))

        def grab_region_while_hidden(region):
            self.assertFalse(pet.isVisible())
            return make_image(region.width(), region.height())

        with patch.object(self.appmod, "grab_region", grab_region_while_hidden):
            c.translate_region(rect, force=True)
        self.assertTrue(pet.isVisible())
        c.runner.wait_all()
        spin()

    def test_pet_click_reactions_preserve_the_double_click_shortcut(self) -> None:
        from PySide6.QtTest import QTest
        from app.ui.desktop_pet import ANIMATIONS

        c = self.controller
        c.start(show_window=False)
        pet = c.pet
        head, body, legs = QPoint(60, 60), QPoint(62, 115), QPoint(72, 152)
        for point, state in ((head, "pet_head"), (body, "pet_body"), (legs, "pet_legs")):
            with self.subTest(state=state):
                QTest.mouseClick(pet, Qt.LeftButton, pos=point)
                self.assertEqual(pet._state, "idle")
                self.assertTrue(pet._click_timer.isActive())
                spin(QApplication.doubleClickInterval() + 50)
                self.assertEqual(pet._state, state)
                for _ in range(len(ANIMATIONS[state]) - pet._step):
                    pet._advance()
                self.assertEqual(pet._state, "idle")

        for point in (QPoint(8, 12), QPoint(129, 93)):
            QTest.mouseClick(pet, Qt.LeftButton, pos=point)
            self.assertFalse(pet._click_timer.isActive())

        QTest.mouseClick(pet, Qt.LeftButton, pos=head)
        self.assertTrue(pet._click_timer.isActive())
        with patch.object(c, "show_input_popup") as open_input:
            QTest.mouseDClick(pet, Qt.LeftButton, pos=head)
            open_input.assert_called_once_with()
        self.assertFalse(pet._click_timer.isActive())
        self.assertEqual(pet._state, "idle")

        QTest.mouseClick(pet, Qt.LeftButton, pos=head)
        self.assertTrue(pet._click_timer.isActive())
        pet.begin_capture()
        self.assertFalse(pet._click_timer.isActive())
        pet.end_capture()
        self.assertEqual(pet._state, "idle")

        c.cfg["pet.animated"] = False
        pet.apply_settings()
        QTest.mouseClick(pet, Qt.LeftButton, pos=head)
        self.assertFalse(pet._click_timer.isActive())
        self.assertEqual(pet._frame.cacheKey(), pet.sprites.still.cacheKey())

    def test_pet_hides_for_selected_foreground_apps(self) -> None:
        from app.ui import desktop_pet

        c = self.controller
        c.start(show_window=False)
        pet = c.pet
        game = r"C:\Games\Game.exe"
        browser = r"C:\Browser\Browser.exe"
        c.cfg["pet.hidden_apps"] = [game]
        with (patch.object(desktop_pet.QGuiApplication, "platformName", return_value="windows"),
              patch.object(desktop_pet, "get_foreground_window", return_value=100) as foreground,
              patch.object(desktop_pet, "get_window_app_path",
                           side_effect={100: browser, 200: "", 300: game.lower()}.get) as app_path,
              patch.object(c, "pet_keeps_visibility_state", side_effect=lambda hwnd: hwnd == 200)):
            pet.apply_settings()
            self.assertTrue(pet.isVisible())
            pet.refresh_visibility()
            app_path.assert_called_once_with(100)

            pet._menu.popup(pet.pos())
            foreground.return_value = 300
            pet.refresh_visibility()
            self.assertFalse(pet.isVisible())
            self.assertFalse(pet._menu.isVisible())
            self.assertFalse(pet._animation_timer.isActive())

            foreground.return_value = 200
            pet.refresh_visibility()
            self.assertFalse(pet.isVisible())

            foreground.return_value = 100
            pet.refresh_visibility()
            self.assertTrue(pet.isVisible())
            self.assertTrue(pet._animation_timer.isActive())

            c.cfg["pet.hidden_apps"] = [browser]
            pet.apply_settings()
            self.assertFalse(pet.isVisible())
            c.cfg["pet.hidden_apps"] = []
            pet.apply_settings()
            self.assertTrue(pet.isVisible())

    def test_pet_app_picker_refresh_keeps_checked_apps_and_saves(self) -> None:
        from PySide6.QtTest import QTest
        from app.ui import settings_form

        c = self.controller
        game = r"C:\Games\Game.exe"
        browser = r"C:\Browser\Browser.exe"
        with patch.object(settings_form, "list_running_window_apps", return_value=[browser, game, game.lower()]) as apps:
            c.show_pet_settings()
            form = c.main_win.form
            picker = form.list_pet_apps
            self.assertEqual(picker.count(), 2)
            self.assertFalse(form.is_dirty())

            game_item = next(picker.item(i) for i in range(picker.count())
                             if picker.item(i).data(Qt.UserRole).lower() == game.lower())
            picker.setCurrentItem(game_item)
            QTest.keyClick(picker, Qt.Key_Space)
            self.assertTrue(form.is_dirty())
            apps.return_value = [browser]
            form._refresh_pet_apps()
            checked = [picker.item(i) for i in range(picker.count())
                       if picker.item(i).checkState() == Qt.Checked]
            self.assertEqual(len(checked), 1)
            self.assertEqual(checked[0].data(Qt.UserRole).lower(), game.lower())
            self.assertTrue(c.main_win.save(confirm_no_key=False))
            self.assertEqual(Config(c.cfg.path)["pet.hidden_apps"], [checked[0].data(Qt.UserRole)])
            self.assertFalse(form.is_dirty())
            checked[0].setCheckState(Qt.Unchecked)
            c.main_win.discard()
            self.assertFalse(form.is_dirty())
            self.assertEqual(form.snapshot()["pet_hidden_apps"][0].lower(), game.lower())

    def test_hotkeys_registered_without_error(self) -> None:
        c = self.controller
        errors = c.hotkeys.apply({
            self.appmod.HK_CAPTURE: "ctrl+alt+shift+f23",
            self.appmod.HK_INPUT: "",
            self.appmod.HK_RECAPTURE: "ctrl+alt+shift+f24",
        })
        self.assertEqual(errors, [])
        self.assertEqual(c.hotkeys._ids, {self.appmod.HK_CAPTURE, self.appmod.HK_RECAPTURE})  # 空字符串 = 不注册
        c.hotkeys.clear()
        self.assertEqual(c.hotkeys._ids, set())

    def test_translate_region_flow(self) -> None:
        c = self.controller
        fake: _FakeTranslator = c.translator  # type: ignore[assignment]
        rect = QRect(0, 0, 200, 100)
        c._prev_hwnd = 0  # 不去动任何真实窗口的焦点
        c.translate_region(rect, force=True)
        self.assertTrue(c.result_win.isVisible())
        self.assertIn("正在", c.result_win.status.text())
        c.runner.wait_all(3000)
        spin(50)
        self.assertEqual(fake.image_calls, 1)
        self.assertEqual(c.result_win.text.toPlainText(), "玩家A：let's push mid\n玩家B：ok")
        self.assertIn("已翻译", c.result_win.status.text())
        self.assertEqual(c.result_win.region, rect)
        self.assertIsNotNone(c._last_image_hash)
        self.assertFalse(c._capture_busy)

        # 同一张图、非强制 => 不请求模型
        c.translate_region(rect)
        spin(50)
        self.assertEqual(fake.image_calls, 1)
        self.assertIn("画面无变化", c.result_win.status.text())
        # 托盘菜单「重翻」：强制刷新 => 再请求一次
        c.cfg["last_region"] = [0, 0, 200, 100]
        c.refresh_last(force=True)
        c.runner.wait_all(3000)
        spin(50)
        self.assertEqual(fake.image_calls, 2)
        # 没有记录区域时，「重翻」退化为重新框选
        c.cfg["last_region"] = None
        c.refresh_last(force=True)
        spin(30)
        self.assertIsNotNone(c._selector)
        # 松开后直接使用冻结画面，实时抓屏产生的颜色不同。
        c._selector._finish(rect)
        self.assertEqual(json.loads((TMP / "app_config.json").read_text("utf-8"))["last_region"], [0, 0, 200, 100])
        c.runner.wait_all(3000)
        spin(50)
        expected = image_to_png_base64(upscale_image(make_image(200, 100, "#774499"), c.cfg["upscale"]))
        self.assertEqual(c._last_image_hash, hashlib.md5(expected.encode("ascii")).hexdigest())
        self.assertEqual(fake.image_calls, 3)
        self.assertEqual(c._selector, None)

    def test_refresh_hides_overlapping_result_during_capture(self) -> None:
        from unittest.mock import patch

        c = self.controller
        c._prev_hwnd = 0
        c.result_win.setGeometry(20, 20, 360, 130)
        c.result_win.show()
        rect = QRect(30, 40, 100, 40)

        def capture(_rect):
            self.assertFalse(c.result_win.isVisible())
            return make_image(rect.width(), rect.height())

        with patch.object(self.appmod, "grab_region", side_effect=capture) as grab:
            c.translate_region(rect, force=True)
        grab.assert_called_once_with(rect)
        c.runner.wait_all(3000)
        spin(50)
        self.assertTrue(c.result_win.isVisible())
        self.assertIn("已翻译", c.result_win.status.text())

    def test_translate_error_marks_last_failed_and_retries(self) -> None:
        c = self.controller
        fake: _FakeTranslator = c.translator  # type: ignore[assignment]
        from app.llm import LLMError

        def boom(b64, model):
            raise LLMError("API Key 无效")

        fake.translate_screenshot = boom  # type: ignore[method-assign]
        rect = QRect(0, 0, 100, 50)
        c._prev_hwnd = 0
        c.translate_region(rect, force=True)
        c.runner.wait_all(3000)
        spin(50)
        self.assertIn("API Key", c.result_win.status.text())
        self.assertTrue(c._last_failed)
        self.assertIsNone(c._last_image_hash)
        # 失败后同一张图也会重试（因为没有成功结果）
        fake.translate_screenshot = lambda b64, model: "ok"  # type: ignore[method-assign]
        c.translate_region(rect)
        c.runner.wait_all(3000)
        spin(50)
        self.assertEqual(c.result_win.text.toPlainText(), "ok")
        self.assertFalse(c._last_failed)

    def test_input_flow_copy_mode(self) -> None:
        from app.winutil import get_clipboard_text, set_clipboard_text

        original = get_clipboard_text()
        c = self.controller
        c._prev_hwnd = 0
        c.result_win.hide()
        fake: _FakeTranslator = c.translator  # type: ignore[assignment]
        try:
            c.show_input_popup()
            spin()
            self.assertTrue(c.popup.isVisible())
            c.popup.input.setText("推中路")
            c.popup.request_translate()
            self.assertTrue(c.popup._busy)
            c.runner.wait_all(3000)
            spin(50)
            self.assertEqual(fake.text_calls, [("推中路", "English")])
            self.assertEqual(c.popup.result.toPlainText(), "Push mid")
            # 翻译完成后已自动复制到剪贴板，点复制并关闭后弹出轻提示，绝不误开 Alt+T 译文窗
            self.assertEqual(get_clipboard_text(), "Push mid")
            c._copy_and_close_popup("Push mid")
            spin(30)
            self.assertEqual(get_clipboard_text(), "Push mid")
            self.assertFalse(c.popup.isVisible())
            self.assertFalse(c.result_win.isVisible())
            self.assertTrue(c.toast.isVisible())
            c.toast.hide()
        finally:
            if original:
                set_clipboard_text(original)

    def test_auto_refresh_timer(self) -> None:
        c = self.controller
        c.set_auto_refresh(5)
        self.assertTrue(c.auto_timer.isActive())
        self.assertEqual(c.auto_timer.interval(), 5000)
        self.assertTrue(c.cfg["auto_refresh"] == 5)
        self.assertTrue(c.tray.act_auto.isChecked())
        c.set_auto_refresh(0)
        self.assertFalse(c.auto_timer.isActive())
        self.assertEqual(c.cfg["auto_refresh"], 0)
        self.assertFalse(c.tray.act_auto.isChecked())

    def test_open_settings_shows_main_window(self) -> None:
        c = self.controller
        self.assertIsNone(c.main_win)  # 延迟创建：启动时不构造
        self.assertTrue(c.open_settings())
        self.assertIsNotNone(c.main_win)
        self.assertTrue(c.main_win.isVisible())
        win = c.main_win
        self.assertEqual(win.form.lbl_cfg_path.text(), str(c.cfg.path))
        win.form.ed_key.setText("sk-x")
        self.assertTrue(win.form.is_dirty())
        self.assertTrue(win.btn_save.isEnabled())
        self.assertTrue(win.btn_discard.isEnabled())
        win.btn_save.click()
        c.apply_settings()
        self.assertEqual(c.client.api_key, "sk-x")
        self.assertFalse(win.form.is_dirty())
        self.assertIn("sk-x", Config(c.cfg.path)["api.api_key"])

    def test_start_minimized_vs_show_window(self) -> None:
        c = self.controller
        c.hotkey_errors.clear()  # 此测试只覆盖启动窗口与托盘，实际快捷键可能被系统占用。
        c.cfg["show_tray_message"] = False
        c.restricted, c.tray_usable = False, True  # 模拟正常权限（测试会话本身是低完整性）
        c.cfg["api.api_key"] = ""
        c.start(show_window=False)  # --minimized：没 Key 也只在托盘待命
        self.assertIsNone(c.main_win)
        c.start(show_window=True)   # 没 Key：打开主界面让用户填写
        self.assertIsNotNone(c.main_win)
        self.assertTrue(c.main_win.isVisible())
        self.assertFalse(c.main_win.lbl_banner.isVisible())
        c.main_win.hide()
        c.cfg["api.api_key"] = "sk-x"
        c.start(show_window=True)   # 有 Key：不需要弹主界面
        self.assertFalse(c.main_win.isVisible())

    def test_restricted_mode_keeps_window_reachable(self) -> None:
        c = self.controller
        c.hotkey_errors.clear()
        c.cfg["show_tray_message"] = False
        c.cfg["api.api_key"] = "sk-x"
        c.restricted, c.tray_usable = True, False
        c.start(show_window=True)   # 受限权限：没有托盘图标，必须把主界面摆出来并说明原因
        win = c.main_win
        self.assertTrue(win.isVisible())
        self.assertTrue(win.lbl_banner.isVisible())
        self.assertIn("资源管理器", win.lbl_banner.text())
        self.assertFalse(win.btn_quit.isHidden())
        win.close()                 # ✕ → 收起（任务栏也不显示），无论有没有托盘
        spin(30)
        self.assertFalse(win.isVisible())
        self.assertTrue(win.isHidden())
        win.show_and_raise()        # 再双击程序 / 托盘点击 → 重新显示
        spin(30)
        self.assertTrue(win.isVisible())
        c.restricted, c.tray_usable = False, True
        win.refresh_tray_mode()
        self.assertTrue(win.lbl_banner.isHidden())
        self.assertTrue(win.btn_quit.isHidden())
        win.hide()

    def test_start_shows_hotkey_conflicts_in_main_window(self) -> None:
        c = self.controller
        c.restricted, c.tray_usable = False, True
        c.hotkey_errors = ["快捷键 Alt + T 已被其它程序占用"]
        c.cfg["api.api_key"] = "sk-x"
        c.start()
        self.assertTrue(c.main_win.isVisible())
        self.assertIn("Alt + T", c.main_win.lbl_banner.text())

    def test_popup_no_focus_mode_rebuilds_on_setting_change(self) -> None:
        c = self.controller
        self.assertFalse(c.popup.no_focus)
        c.cfg["input_popup_no_focus"] = True
        c.apply_settings()
        self.assertTrue(c.popup.no_focus)
        self.assertTrue(c.popup.testAttribute(Qt.WA_ShowWithoutActivating))
        # 不抢焦点模式：焦点"借"给弹窗，关闭时归还
        from app.winutil import FocusBinding

        c.popup.show()
        spin(30)
        ok = c.popup._focus.bind(int(c.popup.winId()), 0)
        if ok:
            from ctypes import wintypes
            from app import winutil as u
            self.assertEqual(int(u.user32.GetFocus() or 0), int(c.popup.winId()))
        c.popup.close()
        spin(30)
        self.assertEqual(c.popup._focus.target, 0)  # 已归还
        c.cfg["input_popup_no_focus"] = False
        c.apply_settings()
        self.assertFalse(c.popup.no_focus)

    def test_remember_foreground_ignores_own_windows_and_persists_popup_choices(self) -> None:
        from unittest.mock import patch
        from app.hotkeys import WM_APP_QUIT

        c = self.controller
        c._prev_hwnd = 123456
        with patch.object(self.appmod, "get_foreground_window", return_value=999999), \
             patch.object(self.appmod, "is_own_window", return_value=True), \
             patch.object(self.appmod, "is_window_valid", return_value=True):
            self.assertEqual(c._remember_foreground(), 123456)  # 自身窗口不覆盖目标窗口

        with patch.object(self.appmod, "get_foreground_window", return_value=888888), \
             patch.object(self.appmod, "is_own_window", return_value=False), \
             patch.object(self.appmod, "is_shell_window", return_value=True), \
             patch.object(self.appmod, "is_window_valid", return_value=True):
            self.assertEqual(c._remember_foreground(), 123456)  # 任务栏不覆盖目标窗口

        with patch.object(self.appmod, "get_foreground_window", return_value=777777), \
             patch.object(self.appmod, "is_own_window", return_value=False), \
             patch.object(self.appmod, "is_shell_window", return_value=False):
            self.assertEqual(c._remember_foreground(), 777777)

        # 弹窗里切换语言和输入方式会自动记住
        c._translate_input("你好", "ja")
        c.runner.wait_all(3000)
        spin(30)
        self.assertEqual(c.cfg["target_language"], "ja")
        self.assertEqual(WM_APP_QUIT, 0x8002)
        self.assertTrue(hasattr(c.hotkeys, "quitRequested"))

    def test_main_window_sidebar_navigation_and_help_page(self) -> None:
        c = self.controller
        win = c.main_window()
        win.switch_page(win.PAGE_HOTKEYS)
        self.assertEqual(win._stack.currentIndex(), win.PAGE_HOTKEYS)
        c.show_help()
        spin(30)
        self.assertTrue(win.isVisible())
        self.assertEqual(win._stack.currentIndex(), win.PAGE_HELP)
        self.assertIn("Ctrl+V", win.lbl_help_body.text())
        win.hide()

    def test_ipc_activate_request_shows_main_window(self) -> None:
        from app.hotkeys import IPC_WINDOW_TITLE, WM_APP_ACTIVATE
        from app.winutil import find_window_by_title, post_message

        if QGuiApplication.platformName() != "windows":
            self.skipTest("离屏平台没有真实 Win32 窗口；IPC 唤起在真实平台的 --selftest 里验证")
        c = self.controller
        hwnd = int(c._ipc_win.winId())
        self.assertNotEqual(hwnd, 0)
        self.assertEqual(find_window_by_title(IPC_WINDOW_TITLE), hwnd)  # 第二个实例就是靠这个找到我们的
        shown: list[int] = []
        c.main_window().hiddenToTray.connect(lambda: shown.append(1))
        post_message(hwnd, WM_APP_ACTIVATE)
        spin(100)
        self.assertTrue(c.main_win.isVisible())
        self.assertEqual(shown, [])


class InstanceStartupTests(unittest.TestCase):
    def test_batch_upgrade_replaces_legacy_instance_at_the_same_integrity(self) -> None:
        from unittest.mock import patch

        from app import winutil
        from app.hotkeys import IPC_VERSION, WM_APP_QUIT
        from main import _takeover_running_instance

        with patch.object(winutil, "get_window_pid", return_value=200), \
                patch.object(winutil, "integrity_level", return_value=0x2000), \
                patch.object(winutil, "process_integrity_level", return_value=0x2000), \
                patch.object(winutil, "get_window_property", return_value=0) as ipc_version, \
                patch.object(winutil, "is_window_valid", return_value=False), \
                patch.object(winutil, "post_message", return_value=True) as post:
            self.assertFalse(_takeover_running_instance(100, upgrade_running=False))
            post.assert_not_called()
            self.assertTrue(_takeover_running_instance(100, upgrade_running=True))
            post.assert_called_once_with(100, WM_APP_QUIT)
            post.reset_mock()

            ipc_version.return_value = IPC_VERSION
            self.assertFalse(_takeover_running_instance(100, upgrade_running=True))
            post.assert_not_called()


class AutostartTests(_Base):
    def test_launch_command_and_toggle(self) -> None:
        from app import autostart

        cmd = autostart.launch_command()
        self.assertIn("--minimized", cmd)
        self.assertTrue(cmd.startswith('"'))
        self.assertIn(".exe", cmd.lower())
        before = autostart.is_enabled()
        if before:
            self.skipTest("用户已启用开机自启，不动它的注册表项")
        ok, err = autostart.set_enabled(True)
        if not ok:
            self.skipTest(f"当前会话不能写注册表：{err}")
        try:
            self.assertTrue(autostart.is_enabled())
            self.assertIn("--minimized", autostart._settings().value(autostart.VALUE_NAME, ""))
        finally:
            autostart.set_enabled(False)
        self.assertFalse(autostart.is_enabled())


if __name__ == "__main__":
    unittest.main()
