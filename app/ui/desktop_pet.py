"""桌宠的交互、动画和按应用隐藏。"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from ntpath import normcase
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from ..config import PET_SIZES, pet_hidden_apps
from ..winutil import flush_desktop_composition, get_foreground_window, get_window_app_path

if TYPE_CHECKING:
    from ..app import TranslatorApp

log = logging.getLogger("translator.pet")
ASSETS = Path(__file__).resolve().parents[1] / "assets" / "whale_pet" / "sprites"
FRAME_SIZE = 256
# 每项为 (帧序号, 毫秒)。点击动作和翻译反馈只播放一次。
ANIMATIONS = {
    "idle": ((0, 2400), (1, 110), (2, 90)),
    "drag": tuple(enumerate((70, 70, 80, 70, 70, 70, 70, 80, 70, 70))),
    "pet_head": tuple(enumerate((40, 50, 50, 50, 50, 120, 90, 180, 80, 70, 60, 60))),
    "pet_body": tuple(enumerate((70, 90, 70, 90, 70, 100, 70, 100, 90, 120))),
    "pet_legs": tuple(enumerate((50, 40, 40, 50, 50, 80, 50, 50, 40, 70, 50, 50, 70, 50, 50, 60, 60, 70))),
    "work": ((0, 360), (1, 300), (2, 330)),
    "success": ((0, 170), (1, 260), (2, 320)),
    "error": ((0, 100), (1, 660)),
}


class PetSprites:
    def __init__(self, directory: Path = ASSETS) -> None:
        self.directory = directory
        self.still = QPixmap(str(directory / "still.png"))
        self._frames: dict[str, list[QPixmap]] = {}

    def frame(self, name: str, index: int) -> QPixmap:
        if name not in self._frames:
            atlas = QPixmap(str(self.directory / f"{name}.png"))
            count = max(index for index, _ in ANIMATIONS[name]) + 1
            frames = []
            if atlas.width() == FRAME_SIZE * count and atlas.height() == FRAME_SIZE:
                frames = [atlas.copy(i * FRAME_SIZE, 0, FRAME_SIZE, FRAME_SIZE) for i in range(count)]
            else:
                log.warning("桌宠动作 %s 无法加载，使用静态立绘", name)
            self._frames[name] = frames
        frames = self._frames[name]
        return frames[index] if frames else self.still


class DesktopPet(QWidget):
    positionSaved = Signal(QPoint)

    def __init__(self, controller: TranslatorApp):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowStaysOnTopHint)
        self.controller = controller
        self.setWindowTitle("鲸鱼娘")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.sprites = PetSprites()
        self._frame = self.sprites.still
        self._animated = False
        self._state = "idle"
        self._step = 0
        self._feedback = ""
        self._reaction = ""
        self._pressed_reaction = ""
        self._pending_reaction = ""
        self._drag_origin: QPoint | None = None
        self._drag_offset = QPoint()
        self._dragging = False
        self._captures = 0
        self._hidden_apps: set[str] = set()
        self._foreground: int | None = None
        self._foreground_app = ""
        self._running = False
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(120)
        self._watch_timer.timeout.connect(self.refresh_visibility)
        self._animation_timer = QTimer(self)
        self._animation_timer.setSingleShot(True)
        self._animation_timer.timeout.connect(self._advance)
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setTimerType(Qt.PreciseTimer)
        self._click_timer.timeout.connect(self._play_pending_reaction)
        self._menu = QMenu(self)
        self._menu.addAction("设置", controller.show_pet_settings)
        self._menu.addSeparator()
        self._menu.addAction("截图翻译", controller.start_capture)
        self._menu.addAction("重翻上次区域", lambda: controller.refresh_last(force=True))
        self._menu.addAction("输入翻译", controller.show_input_popup)
        self._menu.addSeparator()
        self._menu.addAction("隐藏桌宠", controller.toggle_pet)
        self.positionSaved.connect(controller.save_pet_position)

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running or self.sprites.still.isNull():
            return
        self._running = True
        self._foreground_app = ""
        app = self.controller.qapp
        app.screenAdded.connect(self._screen_added)
        app.screenRemoved.connect(self._display_changed)
        for screen in app.screens():
            self._watch_screen(screen)
        self.apply_settings()
        self._watch_timer.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._watch_timer.stop()
        app = self.controller.qapp
        try:
            app.screenAdded.disconnect(self._screen_added)
            app.screenRemoved.disconnect(self._display_changed)
        except (RuntimeError, TypeError):
            pass
        for screen in app.screens():
            try:
                screen.availableGeometryChanged.disconnect(self._display_changed)
            except (RuntimeError, TypeError):
                pass
        self._hide_pet()

    def apply_settings(self) -> None:
        cfg = self.controller.cfg
        self._hidden_apps = {normcase(path) for path in pet_hidden_apps(cfg["pet.hidden_apps"])}
        self._foreground = None
        size = next((pixels for key, _, pixels in PET_SIZES if key == cfg["pet.size"]), 160)
        self.setFixedSize(size, size)
        self._animated = bool(cfg["pet.animated"])
        if not self._animated:
            self._feedback = ""
            self._clear_reaction()
        self._display_changed()
        self._select_animation()

    def _watch_screen(self, screen) -> None:
        screen.availableGeometryChanged.connect(self._display_changed)

    def _screen_added(self, screen) -> None:
        self._watch_screen(screen)
        self._display_changed()

    def _display_changed(self, *_args) -> None:
        if not self._dragging:
            saved = self.controller.cfg["pet.position"]
            point = None
            if isinstance(saved, list) and len(saved) == 2 and all(type(v) is int for v in saved):
                if all(-(2**31) <= v < 2**31 for v in saved):
                    point = QPoint(*saved)
            self.move(self._clamp_position(point))
        self.refresh_visibility()

    def _clamp_position(self, point: QPoint | None) -> QPoint:
        screen = None
        if point is not None:
            screen = QGuiApplication.screenAt(QRect(point, self.size()).center())
            if screen is None:
                screen = QGuiApplication.screenAt(point)
        if screen is None:
            screen = QGuiApplication.primaryScreen()
            point = None
        if screen is None:
            return QPoint()
        area = screen.availableGeometry()
        max_x = max(area.left(), area.right() - self.width() + 1)
        max_y = max(area.top(), area.bottom() - self.height() + 1)
        if point is None:
            return QPoint(max(area.left(), max_x - 14), max(area.top(), max_y - 14))
        return QPoint(max(area.left(), min(max_x, point.x())), max(area.top(), min(max_y, point.y())))

    def refresh_visibility(self) -> None:
        if not self._running:
            return
        cfg = self.controller.cfg
        if not cfg["pet.enabled"]:
            self._hide_pet()
            return
        raise_pet = False
        if QGuiApplication.platformName() == "windows":
            foreground = get_foreground_window()
            if foreground != self._foreground:
                self._foreground = foreground
                # 临时翻译窗口沿用打开前的可见性。
                if not foreground or not self.controller.pet_keeps_visibility_state(foreground):
                    self._foreground_app = normcase(get_window_app_path(foreground)) if self._hidden_apps else ""
                    raise_pet = bool(foreground)
        if self._captures or self._foreground_app in self._hidden_apps:
            self._hide_pet()
        elif not self.isVisible():
            self.show()
            self._select_animation()
        elif raise_pet:
            self.raise_()

    def _hide_pet(self) -> bool:
        visible = self.isVisible() or self._menu.isVisible()
        self._menu.hide()
        self.hide()
        self._drag_origin = None
        self._dragging = False
        self._feedback = ""
        self._clear_reaction()
        self._animation_timer.stop()
        return visible

    @contextmanager
    def hide_for_capture(self, region: QRect | None = None):
        if region is not None and not (
            (self.isVisible() and self.geometry().intersects(region))
            or (self._menu.isVisible() and self._menu.geometry().intersects(region))
        ):
            yield
            return
        self.begin_capture()
        try:
            yield
        finally:
            self.end_capture()

    def begin_capture(self) -> None:
        self._captures += 1
        if self._hide_pet() and QGuiApplication.platformName() == "windows":
            flush_desktop_composition()

    def end_capture(self) -> None:
        self._captures = max(0, self._captures - 1)
        self.refresh_visibility()

    def translation_changed(self, feedback: str = "") -> None:
        if not self.isVisible():
            return
        if feedback and self._animated:
            self._feedback = feedback
        self._select_animation()

    def _select_animation(self, *, restart: bool = False) -> None:
        if not self.isVisible() or not self._animated:
            self._animation_timer.stop()
            self._frame = self.sprites.still
            self.update()
            return
        state = "idle"
        if self._dragging:
            state = "drag"
        elif self._reaction:
            state = self._reaction
        elif self.controller.pet_translation_busy:
            state = "work"
        elif self._feedback:
            state = self._feedback
        if restart or self._state != state or not self._animation_timer.isActive():
            self._state = state
            self._step = 0
            self._show_frame()

    def _show_frame(self) -> None:
        index, delay = ANIMATIONS[self._state][self._step]
        self._frame = self.sprites.frame(self._state, index)
        self.update()
        self._animation_timer.start(delay)

    def _advance(self) -> None:
        self._step += 1
        if self._step == len(ANIMATIONS[self._state]):
            self._step = 0
            if self._state == self._reaction:
                self._reaction = ""
                self._select_animation()
                return
            if self._state in ("success", "error"):
                self._feedback = ""
                self._select_animation()
                return
        self._show_frame()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(self.rect(), self._frame)

    def contextMenuEvent(self, event) -> None:
        self.refresh_visibility()
        if not self.isVisible():
            return
        self.controller._remember_foreground()
        point = event.globalPos()
        area = self.screen().availableGeometry()
        size = self._menu.sizeHint()
        point.setX(max(area.left(), min(point.x(), area.right() - size.width() + 1)))
        point.setY(max(area.top(), min(point.y(), area.bottom() - size.height() + 1)))
        self._menu.popup(point)

    def _reaction_at(self, point: QPoint) -> str:
        if not self._animated or not self.rect().contains(point):
            return ""
        x = point.x() * FRAME_SIZE // self.width()
        y = point.y() * FRAME_SIZE // self.height()
        image = self._frame.toImage()
        if image.isNull() or image.pixelColor(x, y).alpha() < 64:
            return ""
        # 点击区按 256 像素的立绘划分，透明区域和外侧尾巴不触发。
        if y < 142 and 22 <= x < 186:
            return "pet_head"
        if y >= 234 and 66 <= x < 146:
            return "pet_legs"
        if y < 234 and 26 <= x < 165:
            return "pet_body"
        return ""

    def _clear_reaction(self) -> None:
        self._click_timer.stop()
        self._pressed_reaction = self._pending_reaction = self._reaction = ""

    def _play_pending_reaction(self) -> None:
        self._click_timer.stop()
        reaction, self._pending_reaction = self._pending_reaction, ""
        if reaction and self._animated and self.isVisible() and not self._dragging:
            self._reaction = reaction
            self._select_animation(restart=True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            self._drag_offset = event.position().toPoint()
            self._pressed_reaction = self._reaction_at(self._drag_offset)
            if self._click_timer.isActive():
                self._play_pending_reaction()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is None:
            return
        point = event.globalPosition().toPoint()
        if not self._dragging and (point - self._drag_origin).manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
            self._feedback = ""
            self._clear_reaction()
            self._select_animation()
        if self._dragging:
            self.move(point - self._drag_offset)
            self.refresh_visibility()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            origin, self._drag_origin = self._drag_origin, None
            reaction, self._pressed_reaction = self._pressed_reaction, ""
            if self._dragging:
                self._dragging = False
                self.move(self._clamp_position(self.pos()))
                self.positionSaved.emit(self.pos())
                self.refresh_visibility()
                self._select_animation()
            elif origin is not None and reaction:
                distance = (event.globalPosition().toPoint() - origin).manhattanLength()
                if distance < QApplication.startDragDistance():
                    self._pending_reaction = reaction
                    # 等待系统的双击间隔，避免打开输入框前误播点击动作。
                    self._click_timer.start(QApplication.doubleClickInterval())

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_origin = None
            self._clear_reaction()
            self._select_animation()
            self.controller.show_input_popup()
