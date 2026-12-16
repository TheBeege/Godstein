"""Turns icon type images into the small pictures drawn on the map.

Icon images are drawn as one colour: dark parts become black for visible icons and
purple for hidden ones, light parts stay white, and transparent parts stay
transparent. Every icon gets a thin white outline so it reads on dark terrain.
A type with no usable image is drawn as an empty hexagon.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer

from hexmap.model.icons import IconType

VISIBLE_COLOUR = QColor("#000000")
HIDDEN_COLOUR = QColor("#8A2BE2")
SOURCE_PX = 128  # images are rasterised once at this size, then scaled down
_CACHE_LIMIT = 4000


def _blank(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    return img


def decode_image(data: bytes | None, name: str | None = None) -> QImage | None:
    """Decode an image file's bytes to a square SOURCE_PX image, or None if it is unusable."""
    if not data:
        return None
    is_svg = (name or "").lower().endswith(".svg") or data.lstrip()[:5] in (b"<?xml", b"<svg ")
    if is_svg:
        renderer = QSvgRenderer(QByteArray(data))
        if not renderer.isValid():
            return None
        size = renderer.defaultSize()
        w, h = max(1, size.width()), max(1, size.height())
        img = _blank(SOURCE_PX, SOURCE_PX)
        k = SOURCE_PX / max(w, h)
        target = QRectF((SOURCE_PX - w * k) / 2, (SOURCE_PX - h * k) / 2, w * k, h * k)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        renderer.render(p, target)
        p.end()
        return img
    raw = QImage.fromData(data)
    if raw.isNull():
        return None
    raw = raw.scaled(SOURCE_PX, SOURCE_PX, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    img = _blank(SOURCE_PX, SOURCE_PX)
    p = QPainter(img)
    p.drawImage((SOURCE_PX - raw.width()) // 2, (SOURCE_PX - raw.height()) // 2, raw)
    p.end()
    return img


def placeholder_image() -> QImage:
    img = _blank(SOURCE_PX, SOURCE_PX)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    c = SOURCE_PX / 2
    r = SOURCE_PX * 0.43
    poly = QPolygonF([QPointF(c + r * math.cos(math.radians(60 * i)), c + r * math.sin(math.radians(60 * i))) for i in range(6)])
    p.setPen(QPen(Qt.black, SOURCE_PX * 0.07))
    p.setBrush(Qt.NoBrush)
    p.drawPolygon(poly)
    p.end()
    return img


def tint(src: QImage, colour: QColor) -> QImage:
    """Black parts take `colour`, white parts stay white, alpha is kept."""
    out = src.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_Screen)
    p.fillRect(out.rect(), colour)
    p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    p.drawImage(0, 0, src)
    p.end()
    return out


def silhouette(src: QImage, colour: QColor) -> QImage:
    out = src.copy()
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(out.rect(), colour)
    p.end()
    return out


class IconImages:
    """Caches decoded images and the finished pictures per size and state."""

    def __init__(self) -> None:
        self._sources: dict[tuple, QImage | None] = {}
        self._finished: dict[tuple, QImage] = {}
        self._placeholder = placeholder_image()

    def _key(self, t: IconType | None) -> tuple:
        if t is None or not t.image_data:
            return ("placeholder",)
        return (t.image_name, hash(t.image_data))

    def source(self, t: IconType | None) -> QImage:
        key = self._key(t)
        if key not in self._sources:
            self._sources[key] = decode_image(t.image_data, t.image_name) if t and t.image_data else None
        img = self._sources[key]
        return img if img is not None else self._placeholder

    def is_placeholder(self, t: IconType | None) -> bool:
        return self.source(t) is self._placeholder

    def image(self, t: IconType | None, px: int, hidden: bool = False) -> QImage:
        """The finished picture: px wide, plus a one-pixel white outline on each side."""
        px = max(4, int(px))
        key = (self._key(t), px, hidden)
        img = self._finished.get(key)
        if img is not None:
            return img
        if len(self._finished) > _CACHE_LIMIT:
            self._finished.clear()
        src = self.source(t).scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        o = 1 if px < 40 else 2
        img = _blank(src.width() + 2 * o, src.height() + 2 * o)
        white = silhouette(src, QColor(255, 255, 255))
        p = QPainter(img)
        for dx in (-o, 0, o):
            for dy in (-o, 0, o):
                if dx or dy:
                    p.drawImage(o + dx, o + dy, white)
        p.drawImage(o, o, tint(src, HIDDEN_COLOUR if hidden else VISIBLE_COLOUR))
        p.end()
        self._finished[key] = img
        return img

    def qicon(self, t: IconType | None, px: int = 24, hidden: bool = False) -> QIcon:
        return QIcon(QPixmap.fromImage(self.image(t, px, hidden)))
