"""不依赖 Qt 的核心测试：配置、热键解析、剪贴板、大模型客户端、提示词清洗。

运行：.venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = ROOT / "tests" / "_tmp"


def _rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


class FullscreenBoundsTests(unittest.TestCase):
    def test_borderless_window_covers_only_its_monitor(self) -> None:
        from app.winutil import covers_monitor

        primary = (0, 0, 2560, 1440)
        secondary = (-1920, 0, 0, 1080)
        work = (-1920, 0, 0, 1040)
        self.assertTrue(covers_monitor(secondary, secondary, work, maximized_with_frame=False))
        self.assertFalse(covers_monitor(primary, secondary, work, maximized_with_frame=False))
        self.assertFalse(covers_monitor(work, secondary, work, maximized_with_frame=True))
        self.assertFalse(covers_monitor(secondary, secondary, secondary, maximized_with_frame=True))


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        _rmtree(TMP)
        TMP.mkdir(parents=True)
        from app.config import Config

        self.Config = Config

    def tearDown(self) -> None:
        _rmtree(TMP)

    def test_defaults_and_dotted_access(self) -> None:
        cfg = self.Config(TMP / "a.json")
        self.assertFalse((TMP / "a.json").exists())
        self.assertEqual(cfg["api.vision_model"], "glm-4.6v-flash")
        self.assertTrue(cfg["auto_copy"])
        self.assertEqual(cfg["input_mode"], "copy")
        self.assertFalse(cfg["pre_enter"])
        self.assertEqual(cfg["nonexistent.key"], None)
        self.assertIn("api.api_key", cfg)

    def test_save_load_roundtrip_and_merge(self) -> None:
        path = TMP / "b.json"
        cfg = self.Config(path)
        cfg["api.api_key"] = "sk-test-123"
        cfg["hotkeys.capture"] = "ctrl+alt+t"
        cfg["last_region"] = [10, 20, 300, 400]
        cfg.save()

        # 写入一个只有部分字段的旧配置，确认会与默认值合并而不是整体覆盖
        path2 = TMP / "c.json"
        path2.write_text(json.dumps({"api": {"api_key": "x"}, "hotkeys": {"input": "alt+w"}}), encoding="utf-8")
        cfg2 = self.Config(path2)
        self.assertEqual(cfg2["api.api_key"], "x")
        self.assertEqual(cfg2["api.base_url"], cfg["api.base_url"])  # 默认值仍在
        self.assertEqual(cfg2["hotkeys.input"], "alt+w")
        self.assertEqual(cfg2["hotkeys.capture"], "alt+t")

        cfg3 = self.Config(path)
        self.assertEqual(cfg3["api.api_key"], "sk-test-123")
        self.assertEqual(cfg3["hotkeys.capture"], "ctrl+alt+t")
        self.assertEqual(cfg3["last_region"], [10, 20, 300, 400])

    def test_corrupt_file_falls_back_to_defaults(self) -> None:
        path = TMP / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        cfg = self.Config(path)
        self.assertEqual(cfg["target_language"], "en")

    def test_bom_file_is_accepted(self) -> None:
        path = TMP / "bom.json"
        path.write_text(json.dumps({"api": {"api_key": "sk-bom"}}), encoding="utf-8-sig")
        cfg = self.Config(path)
        self.assertEqual(cfg["api.api_key"], "sk-bom")

    def test_explicit_extra_body_is_not_merged_with_default(self) -> None:
        path = TMP / "extra.json"
        cfg = self.Config(path)
        cfg["api.extra_body"] = {"a": 1}
        cfg["hotkeys"] = {"input": "alt+w"}  # 整个分组缺少的字段会从默认值补齐
        cfg.save()
        reloaded = self.Config(path)
        self.assertEqual(reloaded["api.extra_body"], {"a": 1})
        self.assertEqual(reloaded["hotkeys.input"], "alt+w")
        self.assertEqual(reloaded["hotkeys.capture"], "alt+t")

    def test_language_name(self) -> None:
        cfg = self.Config(TMP / "d.json")
        self.assertEqual(cfg.language_name("ja"), "Japanese")
        self.assertEqual(cfg.language_name("xx"), "xx")
        self.assertEqual(cfg.language_name(), "English")

    def test_persistent_config_migrates_from_old_app_dir_and_survives_update(self) -> None:
        from unittest.mock import patch
        from app import config as cfgmod

        user_dir = TMP / "appdata" / "GameTranslator"
        low_dir = TMP / "locallow" / "GameTranslator"
        old_app = TMP / "app_v1"
        new_app = TMP / "app_v2"
        old_app.mkdir(parents=True)
        new_app.mkdir(parents=True)
        (old_app / "config.json").write_text(json.dumps({
            "api": {"base_url": "https://api.example.com/v1", "api_key": "sk-persist-123"},
            "target_language": "ja",
        }), encoding="utf-8")

        with patch.dict(os.environ, {"GAMETRANSLATOR_CONFIG": ""}, clear=False), \
             patch.object(cfgmod, "user_config_dir", return_value=user_dir), \
             patch.object(cfgmod, "_low_integrity_config_dir", return_value=low_dir), \
             patch.object(cfgmod, "app_dir", return_value=old_app):
            p1 = cfgmod.default_config_path()
            self.assertEqual(p1, user_dir / "config.json")
            c1 = self.Config(p1)
            self.assertEqual(c1["api.base_url"], "https://api.example.com/v1")
            self.assertEqual(c1["api.api_key"], "sk-persist-123")
            self.assertEqual(c1["target_language"], "ja")

        # 模拟更新到全新目录（没有任何旧 config.json）：依然直接读到持久化配置
        with patch.dict(os.environ, {"GAMETRANSLATOR_CONFIG": ""}, clear=False), \
             patch.object(cfgmod, "user_config_dir", return_value=user_dir), \
             patch.object(cfgmod, "_low_integrity_config_dir", return_value=low_dir), \
             patch.object(cfgmod, "app_dir", return_value=new_app):
            p2 = cfgmod.default_config_path()
            self.assertEqual(p2, user_dir / "config.json")
            c2 = self.Config(p2)
            self.assertEqual(c2["api.base_url"], "https://api.example.com/v1")
            self.assertEqual(c2["api.api_key"], "sk-persist-123")

    def test_legacy_migration_prefers_config_with_api_key(self) -> None:
        from unittest.mock import patch
        from app import config as cfgmod

        user_dir = TMP / "appdata2" / "GameTranslator"
        low_dir = TMP / "locallow2" / "GameTranslator"
        old_app = TMP / "app_old2"
        low_dir.mkdir(parents=True)
        old_app.mkdir(parents=True)
        # app_dir 有旧但已填 key 的配置，locallow 有更新但空 key 的配置 → 优先迁移带 key 的
        (old_app / "config.json").write_text(json.dumps({
            "api": {"base_url": "https://api.keep.me", "api_key": "sk-keep"},
        }), encoding="utf-8")
        (low_dir / "config.json").write_text(json.dumps({
            "api": {"base_url": "https://empty.me", "api_key": ""},
        }), encoding="utf-8")

        with patch.dict(os.environ, {"GAMETRANSLATOR_CONFIG": ""}, clear=False), \
             patch.object(cfgmod, "user_config_dir", return_value=user_dir), \
             patch.object(cfgmod, "_low_integrity_config_dir", return_value=low_dir), \
             patch.object(cfgmod, "app_dir", return_value=old_app):
            p = cfgmod.default_config_path()
            c = self.Config(p)
            self.assertEqual(c["api.base_url"], "https://api.keep.me")
            self.assertEqual(c["api.api_key"], "sk-keep")

    def test_unwritable_primary_reads_primary_into_fallback(self) -> None:
        from unittest.mock import patch
        from app import config as cfgmod

        user_dir = TMP / "appdata3" / "GameTranslator"
        low_dir = TMP / "locallow3" / "GameTranslator"
        app_d = TMP / "app3"
        user_dir.mkdir(parents=True)
        app_d.mkdir(parents=True)
        (user_dir / "config.json").write_text(json.dumps({
            "api": {"base_url": "https://api.roaming", "api_key": "sk-roaming"},
        }), encoding="utf-8")

        # 模拟受限权限（主目录不可写，但可读；LocalLow 可写）
        real_writable = cfgmod._is_dir_writable

        def fake_writable(d: Path) -> bool:
            if d == user_dir:
                return False
            return real_writable(d)

        with patch.dict(os.environ, {"GAMETRANSLATOR_CONFIG": ""}, clear=False), \
             patch.object(cfgmod, "user_config_dir", return_value=user_dir), \
             patch.object(cfgmod, "_low_integrity_config_dir", return_value=low_dir), \
             patch.object(cfgmod, "app_dir", return_value=app_d), \
             patch.object(cfgmod, "_is_dir_writable", side_effect=fake_writable):
            p = cfgmod.default_config_path()
            self.assertEqual(p, low_dir / "config.json")
            c = self.Config(p)
            self.assertEqual(c["api.base_url"], "https://api.roaming")
            self.assertEqual(c["api.api_key"], "sk-roaming")

    def test_env_override_config_path(self) -> None:
        from unittest.mock import patch
        from app import config as cfgmod

        custom = TMP / "override.json"
        with patch.dict(os.environ, {"GAMETRANSLATOR_CONFIG": str(custom)}, clear=False):
            self.assertEqual(cfgmod.default_config_path(), custom.resolve())


@unittest.skipUnless(sys.platform == "win32", "Win32 only")
class HotkeyTests(unittest.TestCase):
    def test_parse_and_display(self) -> None:
        from app.winutil import hotkey_display, parse_hotkey, vk_to_spec

        mods, vk = parse_hotkey("ctrl+alt+q")
        self.assertEqual((mods, vk), (0x0003, 0x51))
        self.assertEqual(hotkey_display("ctrl+alt+q"), "Ctrl + Alt + Q")
        self.assertEqual(hotkey_display("ALT+t"), "Alt + T")
        self.assertEqual(hotkey_display("shift+f9"), "Shift + F9")
        self.assertEqual(hotkey_display("alt+space"), "Alt + Space")
        self.assertEqual(hotkey_display("f5"), "F5")
        self.assertEqual(hotkey_display(""), "（未设置）")
        # 规范键名能被解析回去
        for spec in ["alt+t", "ctrl+alt+f9", "shift+1", "alt+space", "alt+left", "ctrl+`", "win+printscreen"]:
            m, v = parse_hotkey(spec)
            self.assertEqual(parse_hotkey(("alt+" if m & 1 else "") + vk_to_spec(v))[1], v, spec)

    def test_invalid_specs(self) -> None:
        from app.winutil import parse_hotkey

        with self.assertRaises(ValueError):
            parse_hotkey("")
        with self.assertRaises(ValueError):
            parse_hotkey("alt+")  # 没有主键
        with self.assertRaises(ValueError):
            parse_hotkey("ctrl+q+w")  # 两个主键
        with self.assertRaises(ValueError):
            parse_hotkey("ctrl+nokey")

    def test_availability_probe(self) -> None:
        from app.winutil import hotkey_is_available

        self.assertFalse(hotkey_is_available("ctrl+nosuchkey"))
        self.assertTrue(hotkey_is_available("ctrl+alt+shift+f24"))

    def test_qt_key_to_vk(self) -> None:
        from app.winutil import qt_key_to_vk

        self.assertEqual(qt_key_to_vk(0x01000004), 0x0D)  # Qt.Key_Enter
        self.assertEqual(qt_key_to_vk(0x41), 0x41)  # Qt.Key_A
        self.assertEqual(qt_key_to_vk(0x01000030), 0x70)  # Qt.Key_F1
        self.assertEqual(qt_key_to_vk(0x01000000), 0x1B)  # Qt.Key_Escape
        self.assertEqual(qt_key_to_vk(0x0FFFFFFF), 0)

    def test_integrity_level(self) -> None:
        from app.winutil import (
            integrity_level,
            integrity_level_name,
            is_restricted_integrity,
            process_integrity_level,
        )

        level = integrity_level()
        self.assertIn(level, (0x0000, 0x1000, 0x2000, 0x3000, 0x4000))
        self.assertTrue(integrity_level_name())
        self.assertEqual(is_restricted_integrity(), level < 0x2000)
        self.assertEqual(process_integrity_level(os.getpid()), level)

    def test_press_key_and_key_combo_hold_separately(self) -> None:
        from unittest.mock import patch
        from app import winutil as u

        events: list[tuple] = []

        def fake_send(inputs):
            events.append(("send", [(inp.ki.wVk, inp.ki.dwFlags) for inp in inputs]))
            return True

        def fake_sleep(sec):
            events.append(("sleep", round(sec, 4)))

        with patch.object(u, "_send", side_effect=fake_send), patch.object(u.time, "sleep", side_effect=fake_sleep):
            self.assertTrue(u.press_key(u.VK_RETURN, hold=0.03, after=0.02))
        # 按下和松开必须是两次独立的 SendInput，中间保持 hold
        self.assertEqual(events[0][0], "send")
        self.assertEqual(events[0][1][0][0], u.VK_RETURN)
        self.assertEqual(events[0][1][0][1] & u.KEYEVENTF_KEYUP, 0)
        self.assertEqual(events[1], ("sleep", 0.03))
        self.assertEqual(events[2][0], "send")
        self.assertNotEqual(events[2][1][0][1] & u.KEYEVENTF_KEYUP, 0)
        self.assertEqual(events[3], ("sleep", 0.02))

        events.clear()
        with patch.object(u, "_send", side_effect=fake_send), patch.object(u.time, "sleep", side_effect=fake_sleep):
            self.assertTrue(u.key_combo(u.VK_V, (u.VK_LCONTROL,), hold=0.03))
        sends = [e[1][0] for e in events if e[0] == "send"]
        # 顺序：LCtrl 按下 -> V 按下 -> V 松开 -> LCtrl 松开
        self.assertEqual([vk for vk, _ in sends], [u.VK_LCONTROL, u.VK_V, u.VK_V, u.VK_LCONTROL])
        self.assertEqual([bool(fl & u.KEYEVENTF_KEYUP) for _, fl in sends], [False, False, True, True])

    def test_post_unicode_text_posts_wm_char(self) -> None:
        from unittest.mock import patch
        from app import winutil as u

        posted: list[tuple[int, int, int, int]] = []
        with patch.object(u, "get_focused_child", return_value=777), \
             patch.object(u, "post_message", side_effect=lambda h, m, w, l=0: posted.append((h, m, w, l)) or True), \
             patch.object(u.time, "sleep", lambda _: None):
            self.assertTrue(u.post_unicode_text(555, "Aあ"))
        self.assertEqual(posted, [(777, u.WM_CHAR, ord("A"), 1), (777, u.WM_CHAR, ord("あ"), 1)])

    def test_send_text_invalid_target_copies_to_clipboard(self) -> None:
        from app.winutil import get_clipboard_text, send_text, set_clipboard_text

        original = get_clipboard_text()
        try:
            ok, msg = send_text("fallback text", "paste", restore_hwnd=0x7FFFFFFE)
            self.assertFalse(ok)
            self.assertIn("目标窗口", msg)
            self.assertEqual(get_clipboard_text(), "fallback text")
        finally:
            if original:
                set_clipboard_text(original)


@unittest.skipUnless(sys.platform == "win32", "Win32 only")
class ClipboardTests(unittest.TestCase):
    def test_roundtrip_and_restore(self) -> None:
        from app.winutil import get_clipboard_text, set_clipboard_text

        original = get_clipboard_text()
        try:
            self.assertTrue(set_clipboard_text("翻译 hello 👋"))
            self.assertEqual(get_clipboard_text(), "翻译 hello 👋")
        finally:
            if original:
                set_clipboard_text(original)


class _FakeResponse:
    def __init__(self, status_code: int, body=None, text: str = ""):
        self.status_code = status_code
        self._body = body
        self.text = text if text else json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        resp = self.responses.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp


def _ok(text: str, content=None):
    return _FakeResponse(200, {"choices": [{"message": {"role": "assistant",
                                                         "content": text if content is None else content}}]})


class LLMClientTests(unittest.TestCase):
    def setUp(self) -> None:
        from app.llm import LLMClient, LLMError

        from app import llm as llmmod
        self.llmmod = llmmod
        self.LLMError = LLMError
        self.client = LLMClient("https://open.bigmodel.cn/api/paas/v4/", "sk-abc", 30, {"thinking": {"type": "disabled"}})
        # 去掉重试等待，测试更快
        self._orig_sleep = llmmod.time.sleep
        llmmod.time.sleep = lambda s: None

    def tearDown(self) -> None:
        self.llmmod.time.sleep = self._orig_sleep

    def _chat(self, *responses):
        self.client.session = _FakeSession(responses)  # type: ignore[assignment]
        return self.client.chat("m", [{"role": "user", "content": "hi"}])

    def test_chat_url_normalization(self) -> None:
        c = self.client
        self.assertEqual(c.chat_url, "https://open.bigmodel.cn/api/paas/v4/chat/completions")
        c.configure("https://api.openai.com/v1", "k")
        self.assertEqual(c.chat_url, "https://api.openai.com/v1/chat/completions")
        c.configure("https://api.deepseek.com/chat/completions", "k")
        self.assertEqual(c.chat_url, "https://api.deepseek.com/chat/completions")

    def test_missing_config_raises_friendly_errors(self) -> None:
        c = self.llmmod.LLMClient()
        with self.assertRaisesRegex(self.LLMError, "接口地址"):
            c.chat("m", [])
        c.configure("https://x", "")
        with self.assertRaisesRegex(self.LLMError, "API Key"):
            c.chat("m", [])
        c.configure("https://x", "k")
        with self.assertRaisesRegex(self.LLMError, "模型名"):
            c.chat("", [])

    def test_success_string_and_list_content(self) -> None:
        self.assertEqual(self._chat(_ok("hello")), "hello")
        self.assertEqual(self._chat(_ok("", content=[{"type": "text", "text": "a"}, {"type": "text", "text": "b"}])), "ab")

    def test_request_payload_contains_extra_body(self) -> None:
        session = _FakeSession([_ok("ok")])
        self.client.session = session  # type: ignore[assignment]
        self.client.chat("glm", [{"role": "user", "content": [{"type": "text", "text": "q"}]}], max_tokens=50)
        payload = session.calls[0]["json"]
        self.assertEqual(payload["model"], "glm")
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["max_tokens"], 50)
        self.assertFalse(payload["stream"])
        self.assertEqual(session.calls[0]["headers"]["Authorization"], "Bearer sk-abc")

    def test_http_errors_are_friendly_and_not_retried(self) -> None:
        with self.assertRaisesRegex(self.LLMError, "API Key"):
            self._chat(_FakeResponse(401, {"error": {"code": "1002", "message": "invalid key"}}))
        with self.assertRaisesRegex(self.LLMError, "模型名"):
            self._chat(_FakeResponse(404, {"error": {"message": "model not found"}}))
        with self.assertRaisesRegex(self.LLMError, "附加参数"):
            self._chat(_FakeResponse(400, {"error": {"message": "unknown field"}}))

    def test_rate_limit_retried_once(self) -> None:
        import time

        t0 = time.perf_counter()
        self.assertEqual(self._chat(_FakeResponse(429, {"error": {"message": "slow down"}}), _ok("second")), "second")
        self.assertLess(time.perf_counter() - t0, 0.5)

    def test_connection_error_then_success(self) -> None:
        import requests

        self.assertEqual(self._chat(requests.exceptions.ConnectionError("boom"), _ok("ok")), "ok")
        with self.assertRaisesRegex(self.LLMError, "无法连接"):
            self._chat(requests.exceptions.ConnectionError("boom"), requests.exceptions.ConnectionError("boom"))
        with self.assertRaisesRegex(self.LLMError, "超时"):
            self._chat(requests.exceptions.Timeout(), requests.exceptions.Timeout())

    def test_bad_json_and_empty_content(self) -> None:
        with self.assertRaisesRegex(self.LLMError, "JSON"):
            self._chat(_FakeResponse(200, None, text="<html>"))
        with self.assertRaisesRegex(self.LLMError, "空内容"):
            self._chat(_ok("   "))

    def test_image_content_format(self) -> None:
        content = self.client.image_content("prompt", "QUJD")
        self.assertEqual(content[0]["type"], "image_url")
        self.assertEqual(content[0]["image_url"]["url"], "data:image/png;base64,QUJD")
        self.assertEqual(content[1]["text"], "prompt")

    def test_ping(self) -> None:
        self.client.session = _FakeSession([_ok("OK")])  # type: ignore[assignment]
        ok, msg = self.client.ping("m")
        self.assertTrue(ok)
        self.assertEqual(msg, "OK")
        self.client.session = _FakeSession([_FakeResponse(401, {"error": {"message": "bad"}})])  # type: ignore[assignment]
        ok, msg = self.client.ping("m")
        self.assertFalse(ok)
        self.assertIn("API Key", msg)


class PackFilterTests(unittest.TestCase):
    """打包产物过滤规则（tools/pyi_filters.py），TOC 路径是 Windows 反斜杠 + 混合大小写。"""

    def test_keep_rules(self) -> None:
        from tools.pyi_filters import keep_bin

        cases = {
            r"PySide6\opengl32sw.dll": False, r"PySide6\Qt6Quick.dll": False, r"PySide6\Qt6Core.dll": True,
            r"PySide6\QtCore.pyd": True, r"PySide6\QtQml.pyd": False, r"PySide6\pyside6.abi3.dll": True,
            r"PySide6\plugins\platforms\qwindows.dll": True, r"PySide6\plugins\platforms\qoffscreen.dll": False,
            r"PySide6\plugins\imageformats\qjpeg.dll": True, r"PySide6\plugins\imageformats\qpdf.dll": False,
            r"PySide6\plugins\tls\qschannelbackend.dll": False, r"PySide6\plugins\styles\qmodernwindowsstyle.dll": True,
            r"PySide6\translations\qtbase_zh_CN.qm": True, r"PySide6\translations\qtbase_de.qm": False,
            r"icuuc.dll": False, r"python313.dll": True, r"shiboken6\shiboken6.abi3.dll": True,
            r"PySide6\MSVCP140.dll": True, r"certifi\cacert.pem": True,
        }
        for dest, expected in cases.items():
            self.assertEqual(keep_bin(dest), expected, dest)


class TranslatorTests(unittest.TestCase):
    def test_clean_output(self) -> None:
        from app.translator import clean_output

        self.assertEqual(clean_output("```\nPush now\n```"), "Push now")
        self.assertEqual(clean_output("译文：Push now"), "Push now")
        self.assertEqual(clean_output('"Push now"'), "Push now")
        self.assertEqual(clean_output("“Push now”"), "Push now")
        self.assertEqual(clean_output("  Push now  "), "Push now")
        self.assertEqual(clean_output(""), "")

    def test_prompts_are_sent(self) -> None:
        from app.translator import SCREENSHOT_PROMPT, Translator

        calls = []

        class FakeClient:
            def chat(self, model, messages, **kw):
                calls.append((model, messages, kw))
                if model == "m2":
                    return '{"lines":[{"speaker":"A","source":"gg","language":"en","translation":"打得好"}]}'
                return "  Push now  "

            def image_content(self, prompt, b64):
                return [{"type": "image_url", "image_url": {"url": b64}}, {"type": "text", "text": prompt}]

        tr = Translator(FakeClient())  # type: ignore[arg-type]
        out = tr.translate_text("推塔", "English", "m1")
        self.assertEqual(out, "Push now")
        model, messages, kw = calls[-1]
        self.assertEqual(model, "m1")
        self.assertIn("English", messages[0]["content"])
        self.assertIn("推塔", messages[0]["content"])

        self.assertEqual(tr.translate_screenshot("QUJD", "m2"), "A：打得好")
        model, messages, kw = calls[-1]
        self.assertEqual(model, "m2")
        self.assertEqual(messages[0]["content"][1]["text"], SCREENSHOT_PROMPT)
        self.assertEqual(messages[0]["content"][0]["image_url"]["url"], "QUJD")

    def test_short_source_is_retried_if_model_echoes_it(self) -> None:
        from unittest.mock import Mock

        from app.llm import LLMError
        from app.translator import Translator

        echo = '{"lines":[{"speaker":"","source":"待って","language":"ja","translation":"待って！"}]}'
        translated = echo.replace('"translation":"待って！"', '"translation":"等一下"')
        client = Mock()
        client.chat.side_effect = [echo, translated]
        translator = Translator(client)
        self.assertEqual(translator.translate_screenshot("QUJD", "vision"), "等一下")
        self.assertEqual(client.chat.call_count, 2)

        client.chat.side_effect = ["推！", "Push!"]
        self.assertEqual(translator.translate_text("推", "English", "text"), "Push!")
        client.chat.side_effect = [echo, echo]
        with self.assertRaisesRegex(LLMError, "中文译文"):
            translator.translate_screenshot("QUJD", "vision")

    def test_mixed_chat_retries_partial_translation_and_preserves_identifiers(self) -> None:
        from unittest.mock import Mock

        from app.translator import Translator

        line = {"speaker": "Shiro猫", "source": "まず集合して then push mid, TeamB",
                "language": "mul", "translation": "先集合，再推中路，TeamB", "keep": ["TeamB"]}
        complete = json.dumps({"lines": [line]}, ensure_ascii=False)
        for partial in ("先集合，再 push mid，TeamB", "まず集合して，再推中路，TeamB"):
            with self.subTest(partial=partial):
                client = Mock()
                client.chat.side_effect = [complete.replace(line["translation"], partial), complete]
                translated = Translator(client).translate_screenshot("QUJD", "vision")
                self.assertEqual(translated, "Shiro猫：先集合，再推中路，TeamB")
                self.assertEqual(client.chat.call_count, 2)

        client = Mock()
        client.chat.return_value = json.dumps({"lines": [{"speaker": "Shiro猫", "source": "FPS 只有 30",
                                                          "language": "mul", "translation": "FPS 只有 30",
                                                          "keep": ["FPS"]}]})
        self.assertEqual(Translator(client).translate_screenshot("QUJD", "vision"), "Shiro猫：FPS 只有 30")
        client.chat.assert_called_once()

    def test_screenshot_displays_plain_or_partial_translation(self) -> None:
        from unittest.mock import Mock

        from app.translator import Translator

        client = Mock()
        translator = Translator(client)
        client.chat.return_value = "译文：先等等，我马上回来。"
        self.assertEqual(translator.translate_screenshot("QUJD", "vision"), "先等等，我马上回来。")
        client.chat.assert_called_once()

        client.chat.side_effect = [
            json.dumps({"lines": [{"speaker": "A", "source": "Wait, then push mid",
                                   "translation": "等一下，然后 push mid"}]}),
            '{"lines":[',
        ]
        self.assertEqual(translator.translate_screenshot("QUJD", "vision"),
                         "A：等一下，然后 push mid\n（部分文字可能未译）")

    def test_translate_text_empty(self) -> None:
        from app.translator import Translator

        tr = Translator(None)  # type: ignore[arg-type]
        self.assertEqual(tr.translate_text("   ", "English", "m"), "")


if __name__ == "__main__":
    unittest.main()
