"""Export the earlier in-house design without replacing the shipped character."""
from __future__ import annotations

import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app  # noqa: E402,F401  # Preload the Windows ICU before importing Qt.
from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ASSETS = ROOT / "app" / "assets" / "whale_pet"
ORIGINAL = ASSETS / "whale-girl.svg"
LAYER_NAMES = ("tail", "body", "eyes", "book")
SIZE = 384
ET.register_namespace("", "http://www.w3.org/2000/svg")


def render(size: int, *, layer: str | None = None, tail: int = 0, head: float = 0,
           book: int = 0, expression: str = "", page: int = 0) -> QImage:
    document = ET.parse(ORIGINAL).getroot()
    elements = {node.attrib["id"]: node for node in document.iter() if "id" in node.attrib}
    if layer:
        for name in LAYER_NAMES:
            if name != layer:
                document.remove(elements[name])
    elements["tail"].set("transform", f"rotate({tail} 212 291)")
    nod = f"rotate({head} 151 202) translate(0 {abs(head) * 0.45})"
    for name in ("head", "eyes"):
        elements[name].set("transform", nod)
    elements["book"].set("transform", f"rotate({book} 180 255)")
    if expression == "reading":
        elements["look"].set("transform", "translate(0 31) scale(1 .8)")
    elif expression:
        elements[expression].attrib.pop("display")
        if expression != "puzzled":
            elements["look"].set("display", "none")
        if expression != "blink":
            elements["mouth"].set("display", "none")
    if page:
        elements["page-turn"].attrib.pop("display")
        elements["page-turn"].set("d", f"M180 267 Q{178 + page} 235 {180 + page} {218 + page // 5} Q{174 + page // 2} 229 179 239Z")
    svg = QSvgRenderer(QByteArray(ET.tostring(document)))
    if not svg.isValid():
        raise RuntimeError(f"Invalid source: {ORIGINAL}")
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    svg.render(painter)
    painter.end()
    return image


def save(image: QImage, path: Path) -> None:
    if not image.save(str(path)):
        raise OSError(f"Could not save {path}")


def main() -> None:
    layers = ASSETS / "layers"
    sprites = ROOT / "build" / "original-whale-pet"
    for directory in (layers, sprites):
        directory.mkdir(parents=True, exist_ok=True)
    for name in LAYER_NAMES:
        save(render(1024, layer=name), layers / f"{name}.png")
    save(render(SIZE), sprites / "still.png")
    animations = {
        "idle": ({}, {"tail": 4}, {"tail": -4}, {"tail": -6, "expression": "blink"}),
        "drag": ({"tail": 15, "head": -3}, {"tail": 20, "head": -5},
                 {"tail": 16, "head": -3, "expression": "blink"}),
        "work": ({"head": 7, "book": -3, "expression": "reading"},
                 {"head": 10, "book": -7, "expression": "reading", "page": 20},
                 {"head": 12, "book": -10, "expression": "reading", "page": 3},
                 {"head": 8, "book": -4, "expression": "reading", "page": -18}),
        "success": ({"expression": "happy"}, {"head": 6, "tail": -6, "expression": "happy"},
                    {"head": 13, "tail": -9, "book": 3, "expression": "happy"}),
        "error": ({"head": -3, "expression": "puzzled"},
                  {"head": -8, "tail": 3, "expression": "puzzled"},
                  {"head": -13, "tail": 8, "book": 3, "expression": "puzzled"}),
    }
    for name, poses in animations.items():
        atlas = QImage(SIZE * len(poses), SIZE, QImage.Format_ARGB32_Premultiplied)
        atlas.fill(0)
        painter = QPainter(atlas)
        for index, pose in enumerate(poses):
            painter.drawImage(index * SIZE, 0, render(SIZE, **pose))
        painter.end()
        save(atlas, sprites / f"{name}.png")


if __name__ == "__main__":
    main()
