"""The map area: draws the hexmap with zoom and pan.

Zoomed out, it draws from a cached image of the whole map so a 300x300 world
stays responsive. Zoomed in, it draws only the hexes on screen as vectors and
adds coordinate labels once they are large enough to read.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from hexmap.model.coords import format_coord
from hexmap.model.geometry import hex_center, hex_corners, map_bounds, pixel_to_hex, visible_range
from hexmap.model.world import World

CACHE_MAX_PX = 4096  # longest side of the cached whole-map image
LABEL_MIN_SIZE = 22.0  # hex size in screen px from which coordinates are drawn
MIN_SCALE, MAX_SCALE = 0.5, 120.0
MARGIN = 20


def _polygon(cx: float, cy: float, world: World, size: float) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in hex_corners(cx, cy, world.orientation, size)])


def _text_colour(fill: QColor) -> QColor:
    lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
    return QColor(20, 20, 20) if lum > 140 else QColor(240, 240, 240)


class MapView(QWidget):
    hexHovered = Signal(object)  # (col, row) or None
    hexSelected = Signal(object)  # (col, row) or None
    zoomChanged = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.world: World | None = None
        self.scale = 10.0  # screen px per hex size unit (centre to corner)
        self.offset = QPointF(MARGIN, MARGIN)  # screen position of the map origin
        self.selected: tuple[int, int] | None = None
        self.hovered: tuple[int, int] | None = None
        self._cache: QImage | None = None
        self._cache_scale = 1.0
        self._drag_start: QPointF | None = None
        self._drag_offset = QPointF()
        # Layers drawn over the terrain that may also take mouse input (icons, ...).
        # Each has paint(painter, view) and mouse_press/move/release/double_click(view, event),
        # which return True when they used the event.
        self.overlays: list = []
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(300, 200)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(self.backgroundRole(), QColor(60, 60, 66))
        self.setPalette(pal)

    # ---- public --------------------------------------------------------------
    def set_world(self, world: World | None) -> None:
        self.world = world
        self.selected = None
        self.hovered = None
        self.invalidate()
        self.fit()

    def invalidate(self) -> None:
        """The map changed: rebuild the cached image on the next paint."""
        self._cache = None
        if self.selected and self.world and not self.world.in_bounds(*self.selected):
            self.selected = None
            self.hexSelected.emit(None)
        self.update()

    def fit(self) -> None:
        if not self.world:
            return
        bw, bh = map_bounds(self.world.width, self.world.height, self.world.orientation)
        avail_w = max(1, self.width() - 2 * MARGIN)
        avail_h = max(1, self.height() - 2 * MARGIN)
        self.scale = max(MIN_SCALE, min(MAX_SCALE, min(avail_w / bw, avail_h / bh)))
        self.offset = QPointF(
            (self.width() - bw * self.scale) / 2, (self.height() - bh * self.scale) / 2
        )
        self.zoomChanged.emit(self.scale)
        self.update()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        new = max(MIN_SCALE, min(MAX_SCALE, self.scale * factor))
        real = new / self.scale
        self.offset = anchor - (anchor - self.offset) * real
        self.scale = new
        self.zoomChanged.emit(self.scale)
        self.update()

    def pan_by(self, dx: float, dy: float) -> None:
        self.offset += QPointF(dx, dy)
        self.update()

    def hex_at(self, pos: QPointF) -> tuple[int, int] | None:
        if not self.world:
            return None
        x = (pos.x() - self.offset.x()) / self.scale
        y = (pos.y() - self.offset.y()) / self.scale
        c, r = pixel_to_hex(x, y, self.world.orientation)
        return (c, r) if self.world.in_bounds(c, r) else None

    # ---- painting ------------------------------------------------------------
    def _build_cache(self) -> None:
        w = self.world
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        s = min(8.0, CACHE_MAX_PX / max(bw, bh))
        img = QImage(max(1, int(bw * s) + 1), max(1, int(bh * s) + 1), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        colours: dict[str, QColor] = {}
        for r in range(w.height):
            for c in range(w.width):
                t = w.terrain_type_at(c, r)
                col = colours.get(t.id)
                if col is None:
                    col = colours[t.id] = QColor(t.color)
                p.setBrush(col)
                cx, cy = hex_center(c, r, w.orientation, s)
                p.drawPolygon(_polygon(cx, cy, w, s * 1.02))
        p.end()
        self._cache, self._cache_scale = img, s

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if not self.world:
            return
        p = QPainter(self)
        w = self.world
        if self.scale <= self._cache_scale_hint() * 1.5:
            if self._cache is None:
                self._build_cache()
            target = QRectF(
                self.offset.x(), self.offset.y(),
                self._cache.width() * self.scale / self._cache_scale,
                self._cache.height() * self.scale / self._cache_scale,
            )
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(target, self._cache)
        else:
            self._paint_vectors(p)
        p.setRenderHint(QPainter.Antialiasing, True)
        for hexpos, colour, width in ((self.hovered, QColor(255, 255, 255, 160), 1.5), (self.selected, QColor("#FFD400"), 3.0)):
            if hexpos and w.in_bounds(*hexpos):
                cx, cy = hex_center(*hexpos, w.orientation, self.scale)
                p.setPen(QPen(colour, width))
                p.setBrush(Qt.NoBrush)
                p.drawPolygon(_polygon(cx + self.offset.x(), cy + self.offset.y(), w, self.scale))
        for overlay in self.overlays:
            overlay.paint(p, self)
        p.end()

    def _cache_scale_hint(self) -> float:
        w = self.world
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        return min(8.0, CACHE_MAX_PX / max(bw, bh))

    def _paint_vectors(self, p: QPainter) -> None:
        w, s, ox, oy = self.world, self.scale, self.offset.x(), self.offset.y()
        c0, r0, c1, r1 = visible_range(-ox, -oy, self.width() - ox, self.height() - oy, w.width, w.height, w.orientation, s)
        p.setRenderHint(QPainter.Antialiasing, True)
        labels = s >= LABEL_MIN_SIZE
        font = QFont()
        font.setPixelSize(max(7, int(s * 0.28)))
        p.setFont(font)
        edge = QPen(QColor(0, 0, 0, 70), 1.0)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                t = w.terrain_type_at(c, r)
                fill = QColor(t.color)
                cx, cy = hex_center(c, r, w.orientation, s)
                cx, cy = cx + ox, cy + oy
                p.setPen(edge)
                p.setBrush(fill)
                p.drawPolygon(_polygon(cx, cy, w, s))
                if labels:
                    p.setPen(_text_colour(fill))
                    rect = QRectF(cx - s, cy + s * 0.25, 2 * s, s * 0.45)
                    p.drawText(rect, Qt.AlignCenter, format_coord(c, r, w.width, w.height))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() <= 0 and self.world:
            self.fit()

    # ---- input ---------------------------------------------------------------
    def wheelEvent(self, event) -> None:  # noqa: N802
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.15 ** steps, event.position())

    def _to_overlays(self, hook: str, event) -> bool:
        return any(getattr(o, hook)(self, event) for o in self.overlays)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if not self._to_overlays("mouse_double_click", event):
            self.mousePressEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._to_overlays("mouse_press", event):
            return
        if event.button() in (Qt.MiddleButton, Qt.RightButton):
            self._drag_start = event.position()
            self._drag_offset = QPointF(self.offset)
            self.setCursor(Qt.ClosedHandCursor)
        elif event.button() == Qt.LeftButton:
            self.selected = self.hex_at(event.position())
            self.hexSelected.emit(self.selected)
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._to_overlays("mouse_move", event)
        if self._drag_start is not None:
            self.offset = self._drag_offset + (event.position() - self._drag_start)
            self.update()
        hov = self.hex_at(event.position())
        if hov != self.hovered:
            self.hovered = hov
            self.hexHovered.emit(hov)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._to_overlays("mouse_release", event)
        if event.button() in (Qt.MiddleButton, Qt.RightButton):
            self._drag_start = None
            self.unsetCursor()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.hovered is not None:
            self.hovered = None
            self.hexHovered.emit(None)
            self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = 60
        moves = {Qt.Key_Left: (step, 0), Qt.Key_Right: (-step, 0), Qt.Key_Up: (0, step), Qt.Key_Down: (0, -step)}
        if event.key() in moves:
            self.pan_by(*moves[event.key()])
        elif event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_by(1.25)
        elif event.key() == Qt.Key_Minus:
            self.zoom_by(0.8)
        else:
            super().keyPressEvent(event)
