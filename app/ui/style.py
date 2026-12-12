"""桌面客户端的控件样式、配色和图标。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF

APP_FONT_FAMILY = "Microsoft YaHei UI"
INK = "#192438"
MUTED = "#55637a"
ACCENT = "#404bce"
BORDER = "#dce2eb"
SUCCESS = "#147451"
WARNING = "#8a4b16"
ERROR = "#a62a3a"

APP_QSS = """
QWidget {
    font-family: "Microsoft YaHei UI", "Noto Sans SC", "Microsoft YaHei", sans-serif;
    font-size: 13px;
    color: #192438;
}
QDialog, QMessageBox, QFrame#Shell, QWidget[page="true"] { background: #f5f7fb; }
QFrame#Shell { border: 1px solid #dce2eb; border-radius: 14px; }
QFrame[titlebar="true"] {
    background: #ffffff;
    border-bottom: 1px solid #e5e9f1;
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
}
QFrame[sidebar="true"] {
    background: #ffffff;
    border-right: 1px solid #e5e9f1;
    border-bottom-left-radius: 13px;
}
QFrame[surface="true"] {
    background: #ffffff;
    border: 1px solid #dce2eb;
    border-radius: 12px;
}
QScrollArea, QStackedWidget, QWidget#qt_scrollarea_viewport { background: transparent; border: none; }
QLabel { background: transparent; }
QLabel[role="brand"] { font-size: 14px; font-weight: 700; }
QLabel[role="pageTitle"] { font-size: 29px; font-weight: 700; }
QLabel[role="sectionTitle"] { font-size: 15px; font-weight: 700; }
QLabel[role="cardTitle"] { font-size: 16px; font-weight: 700; }
QLabel[role="primaryTitle"] { color: #ffffff; font-size: 20px; font-weight: 700; }
QLabel[role="primaryHelp"] { color: #f0f1ff; }
QLabel[role="muted"] { color: #55637a; }
QLabel[role="caption"] { color: #55637a; font-size: 12px; }
QLabel[role="value"] { font-weight: 600; }
QLabel[role="shortcut"], QLabel[role="primaryShortcut"] {
    font-family: "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
    border-radius: 5px;
    padding: 3px 8px;
}
QLabel[role="shortcut"] { color: #404b9a; background: #eef0ff; border: 1px solid #dde1ff; }
QLabel[role="primaryShortcut"] {
    color: #ffffff;
    background: rgba(255, 255, 255, 30);
    border: 1px solid rgba(255, 255, 255, 90);
}
QLabel[role="notice"], QLabel[role="error"] { padding: 8px 11px; border-radius: 8px; }
QLabel[role="notice"] { color: #8a4b16; background: #fff5e6; border: 1px solid #eed6b5; }
QLabel[role="error"] { color: #a62a3a; background: #fff1f2; border: 1px solid #f2cdd4; }

QPushButton {
    background: #ffffff;
    border: 1px solid #d5dce8;
    border-radius: 7px;
    padding: 5px 12px;
    font-weight: 600;
}
QPushButton:hover { background: #f1f3ff; border-color: #949ded; }
QPushButton:pressed { background: #e6eaff; }
QPushButton:focus { border-color: #5967df; }
QPushButton[accent="true"] { background: #404bce; border-color: #404bce; color: #ffffff; }
QPushButton[accent="true"]:hover { background: #3440bf; border-color: #3440bf; }
QPushButton[accent="true"]:pressed { background: #2b35a5; }
QPushButton[accent="true"]:focus { border-color: #a1aaf9; }
QPushButton:disabled, QPushButton[accent="true"]:disabled {
    background: #edf0f5;
    border-color: #e1e6ee;
    color: #69778d;
}
QPushButton[flat="true"], QPushButton[winbtn] { background: transparent; border-color: transparent; }
QPushButton[winbtn] { padding: 0; font-size: 17px; font-weight: 400; }
QPushButton[flat="true"]:hover, QPushButton[winbtn]:hover { background: #eaf0fa; }
QPushButton[winbtn="close"]:hover { background: #fae3e7; color: #a62a3a; }
QPushButton[flat="true"]:focus, QPushButton[winbtn]:focus { border-color: #5967df; }
QPushButton[flat="true"]:disabled { background: transparent; color: #69778d; }
QPushButton[toggle="on"] { color: #3440bf; background: #edf0ff; border-color: #c7cff5; }
QPushButton[nav="true"] {
    text-align: left;
    border-color: transparent;
    background: transparent;
    color: #55637a;
    padding: 5px 11px;
}
QPushButton[nav="true"]:hover { background: #f1f3f9; color: #192438; }
QPushButton[nav="true"][active="true"] { background: #e9edff; color: #3642be; }
QPushButton[nav="true"]:focus { border-color: #909bef; }

QPushButton[action="true"] { background: #ffffff; border: 1px solid #dce2eb; border-radius: 12px; padding: 0; }
QPushButton[action="true"]:hover { background: #f9faff; border-color: #949ded; }
QPushButton[action="true"]:pressed { background: #e9edff; }
QPushButton[action="true"]:focus { border: 2px solid #5967df; }
QPushButton[action="true"][primary="true"] { background: #404bce; border-color: #404bce; }
QPushButton[action="true"][primary="true"]:hover { background: #3440bf; border-color: #3440bf; }
QPushButton[action="true"][primary="true"]:pressed { background: #2b35a5; }
QPushButton[action="true"][primary="true"]:focus { border: 2px solid #9ca7ff; }

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {
    background: #ffffff;
    border: 1px solid #cfd7e5;
    border-radius: 7px;
    padding: 6px 9px;
    selection-background-color: #404bce;
    selection-color: #ffffff;
    placeholder-text-color: #64728a;
}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover { border-color: #a6b2c7; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: #5967df; }
QLineEdit:read-only, QPlainTextEdit:read-only { background: #f7f9fc; }
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #cfd7e5;
    selection-background-color: #e9edff;
    selection-color: #3440bf;
    padding: 4px;
}
QListWidget#petAppList {
    background: #ffffff;
    color: #192438;
    border: 1px solid #cfd7e5;
    border-radius: 7px;
    selection-background-color: #e9edff;
    selection-color: #3440bf;
    padding: 4px;
}
QListWidget#petAppList:focus { border-color: #5967df; }
QListWidget#petAppList::item { padding: 4px; }
QCheckBox { spacing: 8px; }
QCheckBox:focus { color: #3440bf; }

QTabWidget::pane { background: #f5f7fb; border: 1px solid #dce2eb; border-radius: 8px; }
QTabBar::tab { padding: 8px 16px; color: #55637a; }
QTabBar::tab:selected { color: #3440bf; font-weight: 700; border-bottom: 2px solid #404bce; }

QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0; }
QScrollBar::handle:vertical { background: #b9c5d6; border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #8e9cb4; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QMenu { background: #ffffff; border: 1px solid #dce2eb; padding: 5px; }
QMenu::item { padding: 7px 18px; border-radius: 5px; }
QMenu::item:selected { background: #e9edff; color: #3440bf; }
QMenu::separator { background: #e5e9f1; height: 1px; margin: 4px 8px; }
QToolTip { color: #ffffff; background: #25314a; border: 1px solid #25314a; padding: 4px; }
"""

# 旧版启动诊断脚本使用这个名称。
DARK_QSS = APP_QSS

# 坐标基于 24 × 24 画布，图标随系统缩放绘制。
_ICON_STROKES = {
    "home": (((3, 11), (12, 3), (21, 11)), ((5, 9), (5, 21), (10, 21), (10, 15),
             (14, 15), (14, 21), (19, 21), (19, 9))),
    "model": (((8, 6), (2, 12), (8, 18)), ((16, 6), (22, 12), (16, 18)), ((14, 4), (10, 20))),
    "keyboard": (((3, 6), (21, 6), (21, 18), (3, 18), (3, 6)), ((7, 10), (8, 10)),
                 ((11.5, 10), (12.5, 10)), ((16, 10), (17, 10)), ((8, 14), (16, 14))),
    "settings": (((3, 6), (9, 6)), ((13, 6), (21, 6)), ((9, 3), (9, 9)),
                 ((3, 12), (15, 12)), ((19, 12), (21, 12)), ((15, 9), (15, 15)),
                 ((3, 18), (7, 18)), ((11, 18), (21, 18)), ((7, 15), (7, 21))),
    "help": (((4, 5), (20, 5), (20, 20), (4, 20), (4, 5)), ((8, 9), (16, 9)), ((8, 13), (16, 13)),
             ((8, 16), (13, 16))),
    "capture": (((9, 3), (3, 3), (3, 9)), ((15, 3), (21, 3), (21, 9)), ((3, 15), (3, 21), (9, 21)),
                ((15, 21), (21, 21), (21, 15)), ((8, 12), (16, 12)), ((12, 8), (12, 16))),
    "refresh": (((20, 7), (20, 11), (16, 11)),),
    "text": (((5, 7), (5, 4), (19, 4), (19, 7)), ((12, 4), (12, 20)), ((9, 20), (15, 20))),
    "arrow": (((4, 12), (20, 12)), ((14, 6), (20, 12), (14, 18))),
}


def icon_pixmap(name: str, size: int = 18, color: str = ACCENT) -> QPixmap:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(size / 24, size / 24)
        painter.setPen(QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for stroke in _ICON_STROKES[name]:
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in stroke]))
        if name == "refresh":
            painter.drawArc(QRectF(4, 4, 16, 16), 10 * 16, -305 * 16)
    return pixmap


def paint_panel(painter: QPainter, rect: QRectF, *, radius: int = 12, border: str = BORDER) -> None:
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(border), 1))
    painter.setBrush(QColor("#ffffff"))
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


def make_app_pixmap(size: int = 64) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(ACCENT))
        painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
        font = QFont(APP_FONT_FAMILY)
        font.setPixelSize(max(10, round(size * 0.57)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "译")
    return pixmap


def make_app_icon(size: int = 64) -> QIcon:
    return QIcon(make_app_pixmap(size))
