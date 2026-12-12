"""覆盖整个虚拟桌面的框选蒙层。松开鼠标即返回区域（全局逻辑坐标）。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget

from ..capture import DesktopSnapshot
from ..winutil import release_cursor_clip, set_foreground_window
from .style import ACCENT, APP_FONT_FAMILY, INK


class RegionSelector(QWidget):
    """在冻结的桌面画面上框选，激活窗口以接收鼠标和键盘输入。"""

    regionSelected = Signal(QRect)
    cancelled = Signal()

    HINT = "拖拽框选文字    ·    单击使用上次区域    ·    Esc / 右键取消"
    HINT_NO_LAST = "拖拽框选文字    ·    Esc / 右键取消"

    def __init__(self, snapshot: DesktopSnapshot, last_rect: QRect | None = None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setObjectName("RegionSelector")
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.snapshot = snapshot
        self._last = QRect(last_rect) if last_rect and last_rect.isValid() else None
        self._start: QPoint | None = None
        self._current = QRect()
        self._outline = QColor("#a6b3ff")
        self._font = QFont(APP_FONT_FAMILY, 10)
        self._origin = snapshot.geometry.topLeft()
        self._selected: QRect | None = None

    # ---- 生命周期 ----
    def begin(self) -> bool:
        self.setGeometry(self.snapshot.geometry)
        self.show()
        self.raise_()
        self.activateWindow()
        if QGuiApplication.platformName() == "windows":
            if not set_foreground_window(int(self.winId())):
                self.close()
                return False
            release_cursor_clip()
        self.setFocus(Qt.OtherFocusReason)
        return True

    def _finish(self, rect: QRect | None) -> None:
        self._selected = rect
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.hide()
        if self._selected is None:
            self.cancelled.emit()
        else:
            self.regionSelected.emit(self._selected)
        super().closeEvent(event)

    # ---- 事件 ----
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.black)
        for bounds, image in self.snapshot.frames:
            p.drawImage(self._to_local(bounds), image)

        r = self._to_local(self._current.normalized())
        p.setClipRegion(QRegion(self.rect()).subtracted(QRegion(r)))
        p.fillRect(self.rect(), QColor(12, 14, 18, 128))
        p.setClipping(False)

        if not r.isEmpty():
            p.setPen(QPen(self._outline, 2))
            p.drawRect(r.adjusted(0, 0, -1, -1))
            tag_pos = r.topLeft() - QPoint(0, 30) if r.top() > 36 else QPoint(r.left(), r.bottom() + 8)
            self._tag(p, f"{r.width()} × {r.height()}   松开即翻译", tag_pos)
        elif self._last is not None:
            r = self._to_local(self._last)
            p.setPen(QPen(self._outline, 1.5, Qt.DashLine))
            p.drawRect(r)
            self._tag(p, "上次区域 · 在这里单击即可直接翻译", r.topLeft() + QPoint(8, 8))

        self._tag(p, self.HINT if self._last is not None else self.HINT_NO_LAST, QPoint(16, 14), accent=True)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.RightButton:
            self._finish(None)
        elif event.button() == Qt.LeftButton:
            self._start = event.globalPosition().toPoint()
            self._current = QRect(self._start, self._start)
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._start is not None:
            self._current = QRect(self._start, event.globalPosition().toPoint()).normalized()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or self._start is None:
            return
        r = QRect(self._start, event.globalPosition().toPoint()).normalized()
        self._start = None
        if r.width() >= 8 and r.height() >= 8:
            self._finish(r)
        elif self._last is not None:  # 只是单击：沿用上次区域
            self._finish(QRect(self._last))
        else:
            self._finish(None)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self._finish(None)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._finish(QRect(self._last) if self._last is not None else None)

    # ---- 工具 ----
    def _to_local(self, global_rect: QRect) -> QRect:
        return QRect(global_rect.topLeft() - self._origin, global_rect.size())

    def _tag(self, p: QPainter, text: str, pos: QPoint, accent: bool = False) -> None:
        p.setFont(self._font)
        metrics = p.fontMetrics()
        w = metrics.horizontalAdvance(text) + 24
        h = metrics.height() + 12
        rect = QRect(pos, QPoint(pos.x() + w, pos.y() + h))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT if accent else INK))
        p.drawRoundedRect(rect, 7, 7)
        p.setPen(Qt.white)
        p.drawText(rect, Qt.AlignCenter, text)
