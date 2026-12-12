"""译文悬浮窗：贴在聊天区域旁边，置顶且不抢焦点。"""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .style import ACCENT, ERROR, MUTED, paint_panel


class _TitleBar(QWidget):
    """可拖动的标题条。"""

    def __init__(self, parent: "ResultWindow"):
        super().__init__(parent)
        self.setFixedHeight(30)
        self.setCursor(Qt.OpenHandCursor)
        self._offset: QPoint | None = None

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._offset = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._offset is not None:
            self.window().move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._offset = None
        self.setCursor(Qt.OpenHandCursor)


class ResultWindow(QWidget):
    refreshRequested = Signal()
    autoRefreshChanged = Signal(int)  # 秒；0 = 关闭
    closed = Signal()

    AUTO_CHOICES = (0, 5, 10, 30)

    def __init__(self, font_size: int = 13):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setObjectName("ResultWindow")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        self.setMinimumWidth(360)
        self.setMinimumHeight(110)
        self.setStyleSheet("#ResultWindow { background-color: transparent; }")
        self._pinned = True
        self._auto_idx = 0
        self._region: QRect | None = None
        self.title = QLabel("译文")
        self.title.setProperty("role", "sectionTitle")
        self.status = QLabel("")
        self.status.setProperty("role", "caption")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.btn_refresh = self._flat("刷新")
        self.btn_copy = self._flat("复制")
        self.btn_pin = self._flat("取消置顶")
        self.btn_auto = self._flat("自动刷新：关")
        self.btn_close = QPushButton("×")
        self.btn_close.setProperty("winbtn", "close")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.setAccessibleName("关闭译文")
        self.btn_close.setToolTip("关闭")
        self._bar = _TitleBar(self)
        bar_lay = QHBoxLayout(self._bar)
        bar_lay.setContentsMargins(0, 0, 0, 0)
        bar_lay.setSpacing(5)
        bar_lay.addWidget(self.title)
        bar_lay.addStretch(1)
        for b in (self.btn_refresh, self.btn_copy, self.btn_pin, self.btn_auto, self.btn_close):
            bar_lay.addWidget(b)

        # ---- 译文 ----
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setUndoRedoEnabled(False)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text.setAccessibleName("截图译文")
        self.set_font_size(font_size)
        self.text.setPlainText("")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 14)
        root.setSpacing(6)
        root.addWidget(self._bar)
        root.addWidget(self.text, 1)
        root.addWidget(self.status)

        self.btn_refresh.clicked.connect(self.refreshRequested.emit)
        self.btn_copy.clicked.connect(self.copy_text)
        self.btn_pin.clicked.connect(self.toggle_pin)
        self.btn_auto.clicked.connect(self._cycle_auto)
        self.btn_close.clicked.connect(self.close)

    # ------------------------------------------------------------------
    @staticmethod
    def _flat(text: str) -> QPushButton:
        b = QPushButton(text)
        b.setProperty("flat", "true")
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedHeight(26)
        b.setStyleSheet("padding: 0 5px; font-size: 12px;")
        return b

    def set_font_size(self, size: int) -> None:
        self.text.setStyleSheet(f"font-size: {max(9, int(size))}pt; padding: 6px 8px;")

    # ---- 外观 ----
    def paintEvent(self, _event):  # noqa: N802
        with QPainter(self) as painter:
            paint_panel(painter, self.rect().toRectF())

    def show_result(self) -> None:
        self.show()
        if self._pinned:
            self.raise_()

    def closeEvent(self, event: QCloseEvent):  # noqa: N802
        self.closed.emit()
        super().closeEvent(event)

    # ---- 状态 ----
    def set_busy(self, busy: bool, message: str = "正在识别并翻译…") -> None:
        self.btn_refresh.setEnabled(not busy)
        if busy:
            self.text.clear()
            self.btn_copy.setEnabled(False)
            self.status.setStyleSheet(f"color: {ACCENT};")
            self.status.setText(message)
            self._fit_height()

    def set_error(self, message: str) -> None:
        self.btn_refresh.setEnabled(True)
        self.text.clear()
        self.btn_copy.setEnabled(False)
        self.status.setText(f"出错：{message}")
        self.status.setStyleSheet(f"color: {ERROR};")
        self._fit_height()

    def set_result(self, text: str, note: str = "") -> None:
        self.status.setStyleSheet(f"color: {MUTED};")
        self.text.setPlainText(text.strip())
        self.btn_copy.setEnabled(bool(text.strip()))
        stamp = time.strftime("%H:%M:%S")
        self.status.setText(f"已翻译 {stamp}" + (f" · {note}" if note else ""))
        self.btn_refresh.setEnabled(True)
        self._fit_height()

    def set_unchanged(self) -> None:
        """画面和上次一样，没有重新请求模型。"""
        self.status.setStyleSheet(f"color: {MUTED};")
        self.status.setText(f"画面无变化，沿用上次译文 {time.strftime('%H:%M:%S')}")

    def set_region(self, rect: QRect) -> None:
        self._region = QRect(rect)
        self._place_near(self._region)

    @property
    def region(self) -> QRect | None:
        return QRect(self._region) if self._region else None

    def copy_text(self) -> None:
        QApplication.clipboard().setText(self.text.toPlainText())
        self.status.setStyleSheet(f"color: {MUTED};")
        self.status.setText("已复制到剪贴板")

    # ---- 置顶 ----
    def toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self.btn_pin.setText("取消置顶" if self._pinned else "置顶")
        self.btn_pin.setProperty("toggle", "on" if not self._pinned else "off")
        self.btn_pin.style().unpolish(self.btn_pin)
        self.btn_pin.style().polish(self.btn_pin)
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self._pinned)
        if visible:
            self.show()

    # ---- 自动刷新 ----
    def _cycle_auto(self) -> None:
        """用户点击按钮：切换档位并通知外部。"""
        self._auto_idx = (self._auto_idx + 1) % len(self.AUTO_CHOICES)
        self._update_auto_button()
        self.autoRefreshChanged.emit(self.AUTO_CHOICES[self._auto_idx])

    def set_auto_refresh(self, seconds: int) -> None:
        """外部（配置 / 托盘菜单）设置档位：只更新显示，不再回发信号，避免互相触发。"""
        seconds = int(seconds or 0)
        if seconds in self.AUTO_CHOICES:
            self._auto_idx = self.AUTO_CHOICES.index(seconds)
        else:
            self._auto_idx = 0
        self._update_auto_button()

    def _update_auto_button(self) -> None:
        sec = self.AUTO_CHOICES[self._auto_idx]
        self.btn_auto.setText(f"自动刷新：{sec}s" if sec else "自动刷新：关")
        self.btn_auto.setProperty("toggle", "on" if sec else "off")
        self.btn_auto.style().unpolish(self.btn_auto)
        self.btn_auto.style().polish(self.btn_auto)

    # ---- 布局 ----
    def _place_near(self, region: QRect) -> None:
        """放在聊天区域正下方；放不下就放上方。"""
        screen = QGuiApplication.screenAt(region.center()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        width = max(self.minimumWidth(), min(region.width(), 1000))
        self._fit_height(width_hint=width)
        x = region.x()
        y = region.y() + region.height() + 8
        if y + self.height() > avail.bottom() + 1:
            y = region.y() - self.height() - 8
        if y < avail.top():
            y = avail.top()
        if x + width > avail.right() + 1:
            x = avail.right() + 1 - width
        self.setGeometry(QRect(QPoint(max(x, avail.left()), y), self.size()))

    def _fit_height(self, width_hint: int | None = None) -> None:
        if width_hint:
            self.resize(width_hint, self.height())
        screen = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        available = screen.availableGeometry()
        max_h = int(available.height() * 0.6)
        margins = self.layout().contentsMargins()
        content_width = self.width() - margins.left() - margins.right()
        status_height = max(0, self.status.heightForWidth(content_width))
        chrome = (margins.top() + margins.bottom() + self._bar.height()
                  + 2 * self.layout().spacing() + status_height + 14)
        doc = self.text.document()
        doc.setTextWidth(max(100, self.text.viewport().width()))
        layout = doc.documentLayout()
        block = doc.begin()
        doc_h = 0.0
        while block.isValid() and doc_h < max_h:
            doc_h += layout.blockBoundingRect(block).height()
            block = block.next()
        target = max(self.minimumHeight(), min(round(doc_h) + chrome + 6, max_h))
        self.resize(self.width(), target)
        if width_hint is None and self.isVisible() and self.geometry().bottom() > available.bottom():
            self.move(self.x(), available.bottom() + 1 - self.height())
