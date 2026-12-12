"""输入翻译弹窗与剪贴板操作。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QCloseEvent, QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import LANGUAGES
from ..winutil import FocusBinding, exclude_from_capture, set_clipboard_text
from .style import ERROR, MUTED, SUCCESS, paint_panel


class _InputEdit(QLineEdit):
    ctrlEnterPressed = Signal()
    escapePressed = Signal()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
            self.ctrlEnterPressed.emit()
            return
        if key == Qt.Key_Escape:
            self.escapePressed.emit()
            return
        super().keyPressEvent(event)


class _ResultEdit(QPlainTextEdit):
    enterPressed = Signal()
    ctrlEnterPressed = Signal()
    escapePressed = Signal()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if mods & Qt.ControlModifier:
                self.ctrlEnterPressed.emit()
            elif mods & Qt.ShiftModifier:
                super().keyPressEvent(event)  # Shift+Enter 换行
            else:
                self.enterPressed.emit()
            return
        if key == Qt.Key_Escape:
            self.escapePressed.emit()
            return
        super().keyPressEvent(event)


class _DragBar(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFixedHeight(34)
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


def _single_line(text: str) -> str:
    return " ".join(part.strip() for part in (text or "").replace("\r\n", "\n").split("\n") if part.strip())


class InputPopup(QWidget):
    translateRequested = Signal(str, str)  # 中文, 目标语言代码
    copyAndCloseRequested = Signal(str)    # 译文（复制并关闭，焦点还给游戏）
    closed = Signal()

    def __init__(self, parent: QWidget | None = None, no_focus: bool = False):
        """no_focus=True：弹窗不激活自己，而是把键盘焦点"借"过来（见 winutil.FocusBinding）。"""
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        if no_focus:
            flags |= Qt.WindowDoesNotAcceptFocus
        super().__init__(parent, flags)
        self.setObjectName("InputPopup")
        self.no_focus = no_focus
        self.setAttribute(Qt.WA_TranslucentBackground)
        if no_focus:
            self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("#InputPopup { background-color: transparent; }")
        self._close_after_translate = False
        self._auto_copy = True
        self._busy = False
        self._last_zh: str | None = None
        self._focus = FocusBinding()

        self.title = QLabel("输入翻译")
        self.title.setProperty("role", "sectionTitle")
        self.target = QLabel("")
        self.target.setProperty("role", "caption")
        self.target.setTextFormat(Qt.PlainText)
        self.btn_close = QPushButton("×")
        self.btn_close.setProperty("winbtn", "close")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.setAccessibleName("关闭输入翻译")
        self.btn_close.setToolTip("关闭 (Esc)")

        self._bar = _DragBar(self)
        bar = QHBoxLayout(self._bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        bar.addWidget(self.title)
        bar.addWidget(self.target, 1)
        bar.addWidget(self.btn_close)

        # ---- 中文输入行 ----
        self.input = _InputEdit()
        self.input.setPlaceholderText("输入中文，按 Enter 翻译")
        self.input.setAccessibleName("原文")
        self.input.setClearButtonEnabled(True)
        self.input.setFixedHeight(36)
        self.lang = QComboBox()
        self.lang.setAccessibleName("目标语言")
        self.lang.setToolTip("翻译成哪种语言")
        for code, zh, _en in LANGUAGES:
            self.lang.addItem(zh, code)
        self.lang.setFixedSize(148, 36)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.lang)

        # ---- 译文区 ----
        self.result = _ResultEdit()
        self.result.setPlaceholderText("译文可在这里编辑")
        self.result.setAccessibleName("译文")
        self.result.setStyleSheet("font-size: 14px; padding: 8px 10px;")

        # ---- 底部操作行 ----
        self.btn_translate = QPushButton("翻译")
        self.btn_translate.setProperty("accent", "true")
        self.btn_translate.setToolTip("Enter")
        self.btn_send = QPushButton("复制并关闭")
        self.btn_send.setToolTip("把译文复制到剪贴板并关闭弹窗，回游戏按 Ctrl+V 即可 (Enter / Ctrl+Enter)")
        self.btn_copy = QPushButton("仅复制")
        self.btn_copy.setToolTip("复制当前译文但不关闭弹窗")
        self.status = QLabel("")
        self.status.setProperty("role", "caption")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.btn_copy)
        row.addStretch(1)
        row.addWidget(self.btn_send)
        row.addWidget(self.btn_translate)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 12, 18, 16)
        root.setSpacing(9)
        root.addWidget(self._bar)
        root.addLayout(input_row)
        root.addWidget(self.result, 1)
        root.addWidget(self.status)
        root.addLayout(row)

        # ---- 信号 ----
        self.btn_close.clicked.connect(self.close)
        self.btn_translate.clicked.connect(self.request_translate)
        self.btn_send.clicked.connect(self._do_copy_close)
        self.btn_copy.clicked.connect(self._copy_only)
        self.input.returnPressed.connect(self.request_translate)
        self.input.ctrlEnterPressed.connect(self._ctrl_enter)
        self.input.escapePressed.connect(self.close)
        self.result.enterPressed.connect(self._do_copy_close)
        self.result.ctrlEnterPressed.connect(self._ctrl_enter)
        self.result.escapePressed.connect(self.close)

        self.resize(520, 280)

    # ------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        with QPainter(self) as painter:
            paint_panel(painter, self.rect().toRectF())

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        exclude_from_capture(int(self.winId()))

    def closeEvent(self, event: QCloseEvent):  # noqa: N802
        self._focus.release()
        self.closed.emit()
        super().closeEvent(event)

    # ---- 显示 ----
    def popup(self, target_title: str = "", owner_hwnd: int = 0) -> None:
        self._close_after_translate = False
        self._last_zh = None
        self.input.clear()
        self.result.clear()
        self._set_status("")
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = avail.x() + (avail.width() - self.width()) // 2
        y = avail.y() + int(avail.height() * 0.28)
        self.setGeometry(QRect(QPoint(x, y), self.size()))
        self.set_target(target_title)
        if self.no_focus:
            self.show()
            self.raise_()
            self._focus.bind(int(self.winId()), owner_hwnd)
            QApplication.setActiveWindow(self)
        else:
            self.show()
            self.raise_()
            self.activateWindow()
        self.input.setFocus()

    def set_target(self, title: str) -> None:
        title = (title or "").strip()
        short = (title[:22] + "…") if len(title) > 22 else title
        self.target.setText(f"· {short}" if short else "")
        self.target.setToolTip(title)

    # ---- 取值 / 设值 ----
    def current_lang(self) -> str:
        return self.lang.currentData()

    def set_lang(self, code: str) -> None:
        idx = self.lang.findData(code)
        if idx >= 0:
            self.lang.setCurrentIndex(idx)

    def set_auto_copy(self, enabled: bool) -> None:
        self._auto_copy = bool(enabled)

    # ---- 流程 ----
    def request_translate(self) -> None:
        zh = self.input.text().strip()
        if not zh:
            self._set_status("请先输入中文")
            self.input.setFocus()
            return
        self._last_zh = zh
        self.translateRequested.emit(zh, self.current_lang())

    def _ctrl_enter(self) -> None:
        """Ctrl+Enter：中文有改动就先翻译，译完直接复制并关闭；否则直接复制并关闭。"""
        if self.input.text().strip() and self._result_is_stale():
            self._close_after_translate = True
            self.request_translate()
            return
        self._do_copy_close()

    def _result_is_stale(self) -> bool:
        return self._last_zh is None or self.input.text().strip() != self._last_zh

    def set_translating(self, busy: bool) -> None:
        self._busy = busy
        self.btn_translate.setEnabled(not busy)
        self.btn_send.setEnabled(not busy)
        if busy:
            self._set_status("正在翻译…")
        else:
            self._set_status("")

    def _write_clip(self, text: str) -> None:
        cleaned = _single_line(text)
        if not set_clipboard_text(cleaned):
            QApplication.clipboard().setText(cleaned)

    def set_result(self, text: str) -> None:
        self.set_translating(False)
        cleaned = text.strip()
        self.result.setPlainText(cleaned)
        if self._close_after_translate:
            self._close_after_translate = False
            self._do_copy_close()
            return
        if self._auto_copy and cleaned:
            self._write_clip(cleaned)
            self._set_status("已自动复制 · 回游戏 Ctrl+V（Enter 关闭）", accent=True)
        else:
            self._set_status("Enter 复制并关闭 · 可先修改")
        self.result.setFocus()

    def set_error(self, message: str) -> None:
        self.set_translating(False)
        self._close_after_translate = False
        self.status.setStyleSheet(f"color: {ERROR};")
        self.status.setText(message)
        self.input.setFocus()

    def _set_status(self, text: str, *, accent: bool = False) -> None:
        self.status.setStyleSheet(f"color: {SUCCESS if accent else MUTED};")
        self.status.setText(text)

    def _do_copy_close(self) -> None:
        text = self.result.toPlainText().strip()
        if not text:
            if self.input.text().strip():
                self._close_after_translate = True
                self.request_translate()
                return
            self._set_status("请先输入中文")
            self.input.setFocus()
            return
        self._write_clip(text)
        self.copyAndCloseRequested.emit(_single_line(text))

    def _copy_only(self) -> None:
        text = self.result.toPlainText().strip()
        if text:
            self._write_clip(text)
            self._set_status("已复制到剪贴板，可回游戏 Ctrl+V", accent=True)
