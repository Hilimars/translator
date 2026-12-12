"""轻量无焦点提示条（Toast）：无托盘图标时替代气泡提示，绝不复用截图译文窗。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..winutil import exclude_from_capture
from .style import BORDER, SUCCESS, WARNING, paint_panel


class Toast(QWidget):
    """右下角自动消失的非激活提示条，不抢游戏焦点，点击可提前关闭。"""

    def __init__(self, parent: QWidget | None = None):
        flags = (
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
        )
        super().__init__(parent, flags)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("#Toast { background-color: transparent; }")
        self._border = BORDER

        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(420)
        self.label.setTextFormat(Qt.PlainText)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 11, 16, 11)
        lay.addWidget(self.label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def paintEvent(self, _event):  # noqa: N802
        with QPainter(self) as painter:
            paint_panel(painter, self.rect().toRectF(), radius=9, border=self._border)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        exclude_from_capture(int(self.winId()))

    def mousePressEvent(self, _event):  # noqa: N802
        self._timer.stop()
        self.hide()

    def show_message(self, text: str, *, warning: bool = False, ms: int = 5000) -> None:
        self._border = "#eed6b5" if warning else "#c6dfd5"
        self.label.setStyleSheet(f"color: {WARNING if warning else SUCCESS}; font-weight: 600;")
        self.label.setText(text)
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.right() - self.width() - 18
            y = avail.bottom() - self.height() - 18
            self.move(max(avail.left(), x), max(avail.top(), y))
        self.show()
        self.raise_()
        self.update()
        self._timer.start(max(1000, int(ms)))
