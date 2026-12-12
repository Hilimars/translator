"""屏幕抓取。

优先用 **DXGI Desktop Duplication**（dxcam）：它读的是显卡实际扫描输出，独占全屏 / 硬件覆盖层（MPO）的游戏画面
也能抓到；传统 BitBlt 只能拿到 DWM 合成的桌面，游戏常常抓成黑块或别的窗口。
dxcam 不可用（没安装 / 初始化失败 / 抓取异常）时自动回退到 BitBlt。
"""
from __future__ import annotations

import base64
import logging
import re
import time
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPixmap, QScreen

log = logging.getLogger("translator.capture")

_CAPTURE = {"prefer": "dxgi", "last_method": "bitblt"}
_DXGI = {"camera": None, "output": None, "retry_at": 0.0}


def set_capture_backend(backend: str) -> None:
    """backend: 'dxgi'（默认，失败回退）| 'bitblt'。"""
    _CAPTURE["prefer"] = "dxgi" if backend in ("dxgi", "auto", "") else "bitblt"
    release_dxgi()


def last_capture_method() -> str:
    return _CAPTURE["last_method"]


def release_dxgi() -> None:
    cam = _DXGI["camera"]
    _DXGI["camera"], _DXGI["output"] = None, None
    if cam is not None:
        try:
            cam.release()
        except Exception:  # noqa: BLE001
            pass


# ----------------------------------------------------------------------
# DXGI Desktop Duplication
# ----------------------------------------------------------------------
def _dxgi_output_for_screen(screen: QScreen) -> tuple[int, int] | None:
    import dxcam

    primary = screen == QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio()
    size = screen.geometry().size()
    width, height = round(size.width() * dpr), round(size.height() * dpr)
    matches = []
    for line in (dxcam.output_info() or "").splitlines():
        info = re.search(r"Device\[(\d+)\] Output\[(\d+)\]:.*Res:\((\d+),\s*(\d+)\).*Primary:(True|False)", line)
        if not info:
            continue
        device, output, w, h = map(int, info.groups()[:4])
        if (info[5] == "True") == primary and abs(w - width) <= 1 and abs(h - height) <= 1:
            matches.append((device, output))
    return matches[0] if len(matches) == 1 else None


def _dxgi_camera(output: tuple[int, int]):
    """延迟创建并复用最近使用的相机。近期失败过就先不重试。"""
    now = time.monotonic()
    if now < _DXGI["retry_at"]:
        return None
    cam = _DXGI["camera"]
    if cam is not None and _DXGI["output"] == output:
        return cam
    release_dxgi()
    try:
        import dxcam

        device, index = output
        _DXGI["camera"] = dxcam.create(device_idx=device, output_idx=index, output_color="BGRA")
        _DXGI["output"] = output
        log.info("DXGI 桌面复制已就绪（设备 %s，输出 %s）", device, index)
        return _DXGI["camera"]
    except Exception as e:  # noqa: BLE001
        log.warning("DXGI 桌面复制初始化失败，回退 BitBlt：%s", e)
        _DXGI["camera"] = None
        _DXGI["retry_at"] = now + 60
        return None


def _grab_dxgi(rect: QRect, screen: QScreen) -> QImage | None:
    output = _dxgi_output_for_screen(screen)
    if output is None:
        return None
    cam = _dxgi_camera(output)
    if cam is None:
        return None
    dpr = screen.devicePixelRatio() or 1.0
    origin = screen.geometry().topLeft()
    left = int(round((rect.x() - origin.x()) * dpr))
    top = int(round((rect.y() - origin.y()) * dpr))
    right = left + max(1, int(round(rect.width() * dpr)))
    bottom = top + max(1, int(round(rect.height() * dpr)))
    try:
        frame = cam.grab(region=(left, top, min(cam.width, right), min(cam.height, bottom)))
    except Exception as e:  # noqa: BLE001
        log.warning("DXGI 抓屏失败，回退 BitBlt：%s", e)
        release_dxgi()
        _DXGI["retry_at"] = time.monotonic() + 5
        return None
    if frame is None:
        return None
    import numpy as np

    frame = np.ascontiguousarray(frame)
    height, width = frame.shape[0], frame.shape[1]
    return QImage(frame.data, width, height, frame.strides[0], QImage.Format_ARGB32).convertToFormat(
        QImage.Format_RGB32)


# ----------------------------------------------------------------------
# BitBlt（QScreen.grabWindow）
# ----------------------------------------------------------------------
def _grab_bitblt(rect: QRect, screen: QScreen) -> QImage:
    full = screen.grabWindow(0).toImage()
    if full.isNull():
        return QImage()
    dpr = full.devicePixelRatio() or 1.0
    origin = screen.geometry().topLeft()
    x = int(round((rect.x() - origin.x()) * dpr))
    y = int(round((rect.y() - origin.y()) * dpr))
    w = max(1, int(round(rect.width() * dpr)))
    h = max(1, int(round(rect.height() * dpr)))
    img = full.copy(x, y, w, h)
    img.setDevicePixelRatio(1.0)
    return img


def grab_region(rect: QRect) -> QImage:
    """抓取屏幕上一块区域（全局逻辑坐标），返回物理像素的 QImage。"""
    rect = rect.normalized()
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    if screen is None or rect.isEmpty():
        return QImage()
    if screen.geometry().contains(rect):
        return _grab_on_screen(rect, screen)
    frames = []
    for screen in QGuiApplication.screens():
        overlap = screen.geometry().intersected(rect)
        if not overlap.isEmpty():
            frames.append((overlap, _grab_on_screen(overlap, screen)))
    return DesktopSnapshot(rect, frames).crop(rect)


def _grab_on_screen(rect: QRect, screen: QScreen) -> QImage:
    if _CAPTURE["prefer"] == "dxgi":
        try:
            img = _grab_dxgi(rect, screen)
        except Exception as exc:  # dxcam 可能未随程序打包，或者无法枚举显示器
            log.debug("DXGI 不可用，回退 BitBlt：%s", exc)
        else:
            if img is not None and not img.isNull():
                _CAPTURE["last_method"] = "dxgi"
                return img
    _CAPTURE["last_method"] = "bitblt"
    return _grab_bitblt(rect, screen)


def _pixel_rect(rect: QRect, bounds: QRect, scale_x: float, scale_y: float) -> QRect:
    x = rect.x() - bounds.x()
    y = rect.y() - bounds.y()
    left, top = round(x * scale_x), round(y * scale_y)
    return QRect(left, top, round((x + rect.width()) * scale_x) - left,
                 round((y + rect.height()) * scale_y) - top)


@dataclass
class DesktopSnapshot:
    geometry: QRect
    frames: list[tuple[QRect, QImage]]

    def crop(self, rect: QRect) -> QImage:
        parts = []
        for bounds, image in self.frames:
            overlap = bounds.intersected(rect)
            if overlap.isEmpty() or image.isNull():
                continue
            scale_x = image.width() / bounds.width()
            scale_y = image.height() / bounds.height()
            pixels = _pixel_rect(overlap, bounds, scale_x, scale_y)
            if overlap == rect:
                return image.copy(pixels)
            parts.append((overlap, image, pixels, max(scale_x, scale_y)))
        if not parts:
            return QImage()

        scale = max(part[3] for part in parts)
        size = _pixel_rect(rect, rect, scale, scale).size()
        result = QImage(size, QImage.Format_RGB32)
        result.fill(Qt.black)
        with QPainter(result) as painter:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            for overlap, image, pixels, _ in parts:
                painter.drawImage(_pixel_rect(overlap, rect, scale, scale), image, pixels)
        return result


def grab_desktop() -> DesktopSnapshot:
    """显示框选窗口前保存各个屏幕的画面，坐标使用 Qt 的全局逻辑像素。"""
    geometry = QRect()
    frames = []
    for screen in QGuiApplication.screens():
        bounds = screen.geometry()
        geometry = geometry.united(bounds)
        image = _grab_on_screen(bounds, screen)
        if not image.isNull():
            frames.append((bounds, image))
    return DesktopSnapshot(geometry, frames)


def upscale_image(img: QImage, factor: int) -> QImage:
    """小字体放大后再交给视觉模型，识别率更高。"""
    factor = max(1, int(factor or 1))
    if factor == 1 or img.isNull():
        return img
    return img.scaled(img.width() * factor, img.height() * factor, Qt.KeepAspectRatio,
                      Qt.SmoothTransformation)


def image_to_png_base64(img: QImage) -> str:
    if img.isNull():
        return ""
    if img.format() != QImage.Format_RGB32:
        img = img.convertToFormat(QImage.Format_RGB32)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    ok = img.save(buf, "PNG")
    buf.close()
    if not ok:
        return ""
    return base64.b64encode(bytes(ba)).decode("ascii")


def pixmap_to_png_base64(pm: QPixmap) -> str:
    return image_to_png_base64(pm.toImage())
