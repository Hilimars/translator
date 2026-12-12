"""托盘排查：启动程序 → 等 Explorer 注册图标 → 读取 NotifyIconSettings 注册表 + 抓任务栏右下角像素。

    .venv\\Scripts\\python.exe tools\\tray_probe.py
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CFG = Path(os.environ.get("TEMP", ROOT)) / "gametranslator-probe.json"
CFG.write_text('{"api":{"api_key":"sk-probe"},"show_tray_message":false}', encoding="utf-8")
env = dict(os.environ, GAMETRANSLATOR_CONFIG=str(CFG), PYTHONIOENCODING="utf-8")

exe = ROOT / ".venv" / "Scripts" / "pythonw.exe"
proc = subprocess.Popen([str(exe), str(ROOT / "main.py")], env=env, cwd=str(ROOT))
print("started pid", proc.pid)
time.sleep(6)

# 1) Explorer 的托盘图标注册记录（每个出现过的图标一条）
try:
    import winreg

    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\NotifyIconSettings", 0, winreg.KEY_READ)
    i = 0
    hits = []
    while True:
        try:
            sub = winreg.EnumKey(key, i)
        except OSError:
            break
        i += 1
        try:
            k = winreg.OpenKey(key, sub)
            path, _ = winreg.QueryValueEx(k, "ExecutablePath")
            if "python" in path.lower() or "gametranslator" in path.lower():
                vals = {}
                for name in ("IsInhibit", "IconVisibility", "ShowInLegend", "ExecutablePath", "UID"):
                    try:
                        vals[name] = winreg.QueryValueEx(k, name)[0]
                    except OSError:
                        pass
                hits.append((sub, vals))
            winreg.CloseKey(k)
        except OSError:
            pass
    print(f"NotifyIconSettings entries for python/GameTranslator: {len(hits)}")
    for sub, vals in hits[-5:]:
        print("  ", sub, vals)
except Exception as e:  # noqa: BLE001
    print("registry probe failed:", e)

# 2) 进程是否还活着、日志
alive = proc.poll() is None
print("app alive:", alive)
log = ROOT / "logs" / "translator.log"
if log.exists():
    lines = log.read_text(encoding="utf-8").splitlines()
    print("log tail:", *lines[-3:], sep="\n   ")

# 3) 抓任务栏右下角，找我们的图标蓝 (58,147,209)/(27,79,122) 的像素
import app  # noqa: E402,F401  (预加载 ICU)
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

qapp = QApplication.instance() or QApplication([])
scr = QGuiApplication.primaryScreen()
g = scr.geometry()
pm = scr.grabWindow(0, g.right() - 600, g.bottom() - 60, 600, 60)
img = pm.toImage()
blue = 0
for y in range(0, img.height(), 2):
    for x in range(0, img.width(), 2):
        c = img.pixelColor(x, y)
        r_, g_, b_ = c.red(), c.green(), c.blue()
        if b_ > 150 and b_ > r_ + 40 and g_ > 90 and g_ < 200:  # 我们的图标蓝 / 任务栏里其它蓝很难区分，仅粗略
            blue += 1
print("blue-ish pixels in tray area (rough):", blue)
out = Path(os.environ.get("TEMP", ROOT)) / "tray_probe.png"
img.save(str(out))
print("saved", out)

proc.terminate()
try:
    proc.wait(5)
except Exception:  # noqa: BLE001
    proc.kill()
print("terminated app")
