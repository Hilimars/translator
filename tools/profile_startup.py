"""启动耗时剖析：按阶段打点，看时间花在哪。

    .venv\\Scripts\\python.exe tools\\profile_startup.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("GAMETRANSLATOR_CONFIG", str(Path(os.environ.get("TEMP", ".")) / "gametranslator-profile.json"))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

T0 = time.perf_counter()


def mark(label: str) -> None:
    print(f"{time.perf_counter() - T0:7.3f}s  {label}", flush=True)


mark("interpreter ready")
import app  # noqa: E402,F401

mark("import app (incl. ICU preload)")
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402,E401

mark("import PySide6 QtCore/QtGui/QtWidgets")
from app.app import TranslatorApp  # noqa: E402

mark("import app.app (+ ui, llm, translator...)")
loaded_requests = any(getattr(m, "__name__", "") == "requests" for m in sys.modules.values())
mark(f"requests loaded at import time? {loaded_requests} (should be False)")

qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
mark("QApplication created")
from app.ui import style  # noqa: E402

qapp.setStyleSheet(style.DARK_QSS)
mark("stylesheet applied")
controller = TranslatorApp(qapp)
mark("TranslatorApp constructed (windows + tray + hotkeys)")
controller.cfg["api.api_key"] = "sk-profile"
controller.tray.show()
mark("tray shown")
win = controller.main_window()
mark("main window constructed (lazy: only on first use)")
win.show_and_raise()
mark("main window shown")

import requests  # noqa: E402,F401

mark("(for comparison) import requests: only needed on first API call")
controller.quit()
mark("quit")
