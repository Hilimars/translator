"""真实平台（windows 插件）冒烟测试：悬浮窗显示、抓屏、防截屏、托盘图标构造。

会在屏幕右上角短暂显示一个译文悬浮窗约 1 秒，不会抢焦点。
运行：.venv\\Scripts\\python.exe tools\\smoke_real.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.pop("QT_QPA_PLATFORM", None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402,F401  先预加载系统 ICU，再导入 PySide6

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.capture import grab_region, image_to_png_base64, upscale_image  # noqa: E402
from app.ui.result_window import ResultWindow  # noqa: E402
from app.ui.style import DARK_QSS, make_app_icon  # noqa: E402
from app.ui.tray import Tray  # noqa: E402
from app.winutil import exclude_from_capture, get_foreground_window, get_window_title  # noqa: E402


def spin(ms: int) -> None:
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def main() -> int:
    qapp = QApplication.instance() or QApplication([])
    qapp.setStyleSheet(DARK_QSS)
    fg = get_foreground_window()
    fg_title = get_window_title(fg)
    print("platform:", QGuiApplication.platformName())
    for s in QGuiApplication.screens():
        g = s.geometry()
        print(f"screen {s.name()!r}: {g.width()}x{g.height()} @ {g.x()},{g.y()}  dpr={s.devicePixelRatio()}")
    print("icon null?", make_app_icon().isNull())

    # 托盘（只构造，不显示）
    class _Dummy:
        cfg = type("C", (), {"__getitem__": lambda self, k, d=None: d, "auto_refresh": 0})()
        show_main_window = start_capture = show_input_popup = refresh_last = set_auto_refresh = show_help = quit = staticmethod(lambda *a, **k: None)
    dummy = _Dummy()
    dummy.qapp = qapp  # type: ignore[attr-defined]
    tray = Tray(dummy)  # type: ignore[arg-type]
    print("tray tooltip:", tray.icon.toolTip().replace("\n", " | "))

    screen = QGuiApplication.primaryScreen()
    avail = screen.availableGeometry()
    win = ResultWindow(13)
    win.set_result("SmokeTest：这是真实平台下渲染的译文悬浮窗\n玩家B：push mid now\n玩家C：ok，等我 5 秒", "600×200")
    g = QRect(avail.right() - win.width() - 20, avail.top() + 20, win.width(), win.height())
    win.setGeometry(g)
    win.show()
    spin(400)
    hwnd = int(win.winId())
    ok_affinity = exclude_from_capture(hwnd)
    print("result window visible:", win.isVisible(), "geometry:", win.geometry(), "exclude_from_capture:", ok_affinity)
    print("foreground unchanged (no focus steal):", get_foreground_window() == fg, repr(fg_title))

    img = grab_region(g)
    print("grab:", img.width(), "x", img.height(), "dpr", screen.devicePixelRatio())
    out_dir = ROOT / "logs"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / "smoke_grab.png"
    upscale_image(img, 1).save(str(out))
    print("saved", out)
    win.close()
    spin(100)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
