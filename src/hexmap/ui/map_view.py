"""The map area: draws the hexmap with zoom and pan, and runs the painting tools.

Zoomed out, it draws from a cached image of the whole map so a 300x300 world
stays responsive; painting redraws only the changed hexes into that image.
Zoomed in, it draws only the hexes on screen and adds coordinate labels once
they are large enough to read.
"""

from __future__ import annotations

import math
from enum import Enum

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from hexmap.model import hexgrid
from hexmap.model.actions import History, SetTerrainAction
from hexmap.model.coords import format_coord
from hexmap.model.geometry import hex_center, map_bounds, pixel_to_hex, visible_range
from hexmap.model.world import World
from hexmap.ui.render import TerrainPainter, hex_polygon, text_colour

CACHE_MAX_PX = 4096  # longest side of the cached whole-map image
LABEL_MIN_SIZE = 22.0  # hex size in screen px from which coordinates are drawn
MIN_SCALE, MAX_SCALE = 0.5, 120.0
MARGIN = 20
CLICK_SLOP = 4  # px a right-click may move and still count as a click (eyedropper)
MAX_RADIUS = 10


class Tool(str, Enum):
    SELECT = "select"
    BRUSH = "brush"
    FILL = "fill"
    RECTANGLE = "rectangle"


class MapView(QWidget):
    hexHovered = Signal(object)  # (col, row) or None
    hexSelected = Signal(object)  # (col, row) or None
    terrainPicked = Signal(str)  # eyedropper
    zoomChanged = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.world: World | None = None
        self.history: History | None = None
        self.scale = 10.0  # screen px per hex size unit (centre to corner)
        self.offset = QPointF(MARGIN, MARGIN)  # screen position of the map origin
        self.selected: tuple[int, int] | None = None
        self.hovered: tuple[int, int] | None = None
        # painting
        self.tool = Tool.SELECT
        self.terrain_id: str | None = None
        self.brush_radius = 0
        self.only_over: str | None = None
        self._stroke: dict[tuple[int, int], str] | None = None
        self._last_paint_pos: QPointF | None = None
        self._rect_start: QPointF | None = None
        self._rect_end: QPointF | None = None
        # cache
        self._cache: QImage | None = None
        self._cache_scale = 1.0
        # panning
        self._drag_button = None
        self._drag_start: QPointF | None = None
        self._drag_offset = QPointF()
        self._dragged = False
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
    def set_world(self, world: World | None, history: History | None = None) -> None:
        self.world = world
        self.history = history
        self.selected = None
        self.hovered = None
        self._stroke = None
        self._rect_start = None
        self.invalidate()
        self.fit()

    def invalidate(self, hexes: list[tuple[int, int]] | None = None) -> None:
        """The map changed. With `hexes`, only those hexes are redrawn in the cache."""
        if hexes is not None and self._cache is not None:
            self._draw_into_cache(hexes)
        else:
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

    def set_tool(self, tool: Tool) -> None:
        self.tool = tool
        self.setCursor(Qt.ArrowCursor if tool is Tool.SELECT else Qt.CrossCursor)
        self.update()

    def set_brush_radius(self, radius: int) -> None:
        self.brush_radius = max(0, min(MAX_RADIUS, radius))
        self.update()

    def hex_at(self, pos: QPointF) -> tuple[int, int] | None:
        if not self.world:
            return None
        x = (pos.x() - self.offset.x()) / self.scale
        y = (pos.y() - self.offset.y()) / self.scale
        c, r = pixel_to_hex(x, y, self.world.orientation)
        return (c, r) if self.world.in_bounds(c, r) else None

    def screen_center(self, col: int, row: int) -> QPointF:
        x, y = hex_center(col, row, self.world.orientation, self.scale)
        return QPointF(x, y) + self.offset

    def brush_hexes(self, hexpos: tuple[int, int]) -> list[tuple[int, int]]:
        return hexgrid.hexes_in_radius(self.world, *hexpos, self.brush_radius)

    def rect_hexes(self, a: QPointF, b: QPointF) -> list[tuple[int, int]]:
        """Hexes whose centres lie inside the screen rectangle a-b."""
        w, s = self.world, self.scale
        x0, x1 = sorted(((a.x() - self.offset.x()) / s, (b.x() - self.offset.x()) / s))
        y0, y1 = sorted(((a.y() - self.offset.y()) / s, (b.y() - self.offset.y()) / s))
        c0, r0, c1, r1 = visible_range(x0, y0, x1, y1, w.width, w.height, w.orientation)
        out = []
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                cx, cy = hex_center(c, r, w.orientation)
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    out.append((c, r))
        return out

    # ---- painting tools ----------------------------------------------------------
    def _can_paint(self) -> bool:
        return (
            self.world is not None and self.history is not None
            and self.terrain_id is not None and self.terrain_id in self.world.terrain_types
        )

    def _paint_at(self, hexpos: tuple[int, int]) -> None:
        w, stroke = self.world, self._stroke
        changed = []
        for h in self.brush_hexes(hexpos):
            if h in stroke:
                continue
            current = w.terrain_at(*h)
            if current == self.terrain_id or (self.only_over is not None and current != self.only_over):
                continue
            stroke[h] = current
            w.set_terrain_at(*h, self.terrain_id)
            changed.append(h)
        if changed:
            self.invalidate(changed)

    def _paint_along(self, pos: QPointF) -> None:
        """Paint every hex between the last mouse position and this one, so fast drags leave no gaps."""
        start = self._last_paint_pos or pos
        dist = math.hypot(pos.x() - start.x(), pos.y() - start.y())
        steps = max(1, int(dist / max(2.0, self.scale * 0.5)))
        last = None
        for i in range(1, steps + 1):
            t = i / steps
            h = self.hex_at(start + (pos - start) * t)
            if h is not None and h != last:
                self._paint_at(h)
                last = h
        self._last_paint_pos = pos

    def _finish_stroke(self) -> None:
        stroke, self._stroke = self._stroke, None
        self._last_paint_pos = None
        if stroke:
            self.history.push(SetTerrainAction.already_applied(stroke, self.terrain_id, "Paint terrain"), already_applied=True)

    def _fill(self, hexpos: tuple[int, int]) -> None:
        w = self.world
        if w.terrain_at(*hexpos) == self.terrain_id:
            return
        hexes = hexgrid.only_over(w, hexgrid.flood_fill(w, *hexpos), self.only_over)
        if hexes:
            self.history.push(SetTerrainAction(hexes, self.terrain_id, "Fill terrain"))

    def _finish_rect(self) -> None:
        a, b = self._rect_start, self._rect_end
        self._rect_start = self._rect_end = None
        self.update()
        if a is None or b is None:
            return
        w = self.world
        hexes = [h for h in self.rect_hexes(a, b) if w.terrain_at(*h) != self.terrain_id]
        hexes = hexgrid.only_over(w, hexes, self.only_over)
        if hexes:
            self.history.push(SetTerrainAction(hexes, self.terrain_id, "Paint rectangle"))

    # ---- drawing -------------------------------------------------------------------
    def _cache_scale_for_world(self) -> float:
        w = self.world
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        return min(8.0, CACHE_MAX_PX / max(bw, bh))

    def _build_cache(self) -> None:
        w = self.world
        s = self._cache_scale_for_world()
        bw, bh = map_bounds(w.width, w.height, w.orientation, s)
        img = QImage(max(1, int(bw) + 1), max(1, int(bh) + 1), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        self._cache, self._cache_scale = img, s
        self._draw_into_cache((c, r) for r in range(w.height) for c in range(w.width))

    def _draw_into_cache(self, hexes) -> None:
        w, s = self.world, self._cache_scale
        p = QPainter(self._cache)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        tp = TerrainPainter(w, s)
        for c, r in hexes:
            cx, cy = hex_center(c, r, w.orientation, s)
            tp.draw_hex(p, w.terrain_type_at(c, r), hex_polygon(cx, cy, w.orientation, s * 1.02))
        p.end()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if not self.world:
            return
        p = QPainter(self)
        w = self.world
        if self.scale <= self._cache_scale_for_world() * 1.5:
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
        for overlay in self.overlays:  # vision fog, icons
            overlay.paint(p, self)
        p.setBrush(Qt.NoBrush)
        self._paint_tool_preview(p)
        for hexpos, colour, width in ((self.selected, QColor("#FFD400"), 3.0),):
            if hexpos and w.in_bounds(*hexpos):
                self._outline(p, hexpos, QPen(colour, width))
        p.end()

    def _outline(self, p: QPainter, hexpos, pen: QPen) -> None:
        c = self.screen_center(*hexpos)
        p.setPen(pen)
        p.drawPolygon(hex_polygon(c.x(), c.y(), self.world.orientation, self.scale))

    def _paint_tool_preview(self, p: QPainter) -> None:
        if self._rect_start is not None and self._rect_end is not None:
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.5, Qt.DashLine))
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRect(QRectF(self._rect_start, self._rect_end).normalized())
            p.setBrush(Qt.NoBrush)
            return
        if not self.hovered:
            return
        if self.tool is Tool.BRUSH:
            pen = QPen(QColor(255, 255, 255, 200), 1.5)
            for h in self.brush_hexes(self.hovered):
                self._outline(p, h, pen)
        else:
            self._outline(p, self.hovered, QPen(QColor(255, 255, 255, 160), 1.5))

    def _paint_vectors(self, p: QPainter) -> None:
        w, s, ox, oy = self.world, self.scale, self.offset.x(), self.offset.y()
        c0, r0, c1, r1 = visible_range(-ox, -oy, self.width() - ox, self.height() - oy, w.width, w.height, w.orientation, s)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrushOrigin(self.offset)
        tp = TerrainPainter(w, s)
        labels = s >= LABEL_MIN_SIZE
        font = QFont()
        font.setPixelSize(max(7, int(s * 0.28)))
        p.setFont(font)
        edge = QPen(QColor(0, 0, 0, 70), 1.0)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                t = w.terrain_type_at(c, r)
                cx, cy = hex_center(c, r, w.orientation, s)
                cx, cy = cx + ox, cy + oy
                p.setPen(edge)
                tp.draw_hex(p, t, hex_polygon(cx, cy, w.orientation, s))
                if labels:
                    p.setPen(text_colour(tp.fill(t)))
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
        pos = event.position()
        if event.button() in (Qt.MiddleButton, Qt.RightButton) and self._drag_button is None:
            self._drag_button = event.button()
            self._drag_start = pos
            self._drag_offset = QPointF(self.offset)
            self._dragged = False
            return
        if event.button() != Qt.LeftButton or not self.world:
            return
        h = self.hex_at(pos)
        if self.tool is Tool.SELECT or not self._can_paint():
            self.selected = h
            self.hexSelected.emit(h)
            self.update()
        elif self.tool is Tool.BRUSH:
            self._stroke = {}
            self._last_paint_pos = pos
            if h is not None:
                self._paint_at(h)
        elif self.tool is Tool.FILL:
            if h is not None:
                self._fill(h)
        elif self.tool is Tool.RECTANGLE:
            self._rect_start = self._rect_end = pos

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        self._to_overlays("mouse_move", event)
        if self._drag_start is not None:
            delta = pos - self._drag_start
            if abs(delta.x()) + abs(delta.y()) > CLICK_SLOP:
                self._dragged = True
            if self._dragged:
                self.offset = self._drag_offset + delta
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
        if self._stroke is not None:
            self._paint_along(pos)
        if self._rect_start is not None:
            self._rect_end = pos
            self.update()
        hov = self.hex_at(pos)
        if hov != self.hovered:
            self.hovered = hov
            self.hexHovered.emit(hov)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._to_overlays("mouse_release", event):
            return
        if event.button() == self._drag_button:
            clicked = not self._dragged
            self._drag_button = self._drag_start = None
            self.set_tool(self.tool)  # restore the tool's cursor
            if clicked and event.button() == Qt.RightButton:
                h = self.hex_at(event.position())
                if h is not None:
                    self.terrainPicked.emit(self.world.terrain_at(*h))
            return
        if event.button() == Qt.LeftButton:
            if self._stroke is not None:
                self._finish_stroke()
            if self._rect_start is not None:
                self._rect_end = event.position()
                self._finish_rect()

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
