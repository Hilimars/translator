"""生成应用图标 app.ico，供 PyInstaller 和快捷方式使用。

Qt 负责把「译」字渲染成各尺寸 PNG；Pillow 负责合成多尺寸 ico（没有 Pillow 时退回 Qt 的单帧 ico）。
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402,F401  先预加载系统 ICU，再导入 PySide6

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QRadialGradient  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

SIZES = [16, 24, 32, 48, 64, 128, 256]


def render(size: int) -> QImage:
    from app.ui.style import make_app_pixmap

    return make_app_pixmap(size).toImage()


def png_bytes(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def main() -> int:
    QApplication.instance() or QApplication([])
    images = {s: png_bytes(render(s)) for s in SIZES}
    ico = ROOT / "app.ico"

    # 首选：Pillow 合成多尺寸 ico
    try:
        from PIL import Image

        big = Image.open(io.BytesIO(images[256])).convert("RGBA")
        frames = {s: Image.open(io.BytesIO(images[s])).convert("RGBA") for s in SIZES if s != 256}
        big.save(ico, format="ICO", sizes=[(s, s) for s in SIZES], append_images=[frames[s] for s in SIZES if s != 256])
        print("已生成", ico, f"({ico.stat().st_size} bytes, Pillow 多尺寸)")
        return 0
    except ImportError:
        print("未安装 Pillow，退回 Qt 单帧 ico（pip install pillow 可生成多尺寸图标）")
    except Exception as e:  # noqa: BLE001
        print("Pillow 生成失败，退回 Qt：", e)

    # 退路：Qt 单帧 ico
    ok = QImage.fromData(images[256]).save(str(ico), "ICO")
    if not ok:
        (ROOT / "app.png").write_bytes(images[256])
        print("已退回生成 app.png")
        return 2
    print("已生成", ico, f"({ico.stat().st_size} bytes, Qt 单帧)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
