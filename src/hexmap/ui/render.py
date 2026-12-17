"""Drawing hexes: terrain colour plus its pattern, tinted a shade of that colour."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtCore import QRectF
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPolygonF

from hexmap.model.geometry import Orientation, hex_corners
from hexmap.model.patterns import pattern_bytes
from hexmap.model.terrain import TerrainType
from hexmap.model.world import World

PATTERN_MIN_SIZE = 4.0  # below this hex size (px) patterns are too small to see


def hex_polygon(cx: float, cy: float, orientation: Orientation, size: float) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in hex_corners(cx, cy, orientation, size)])


def pattern_shade(colour: QColor) -> QColor:
    """A slightly darker shade on light terrain, a lighter one on dark terrain."""
    lum = 0.299 * colour.red() + 0.587 * colour.green() + 0.114 * colour.blue()
    return colour.darker(135) if lum > 110 else colour.lighter(160)


def text_colour(fill: QColor) -> QColor:
    lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
    return QColor(20, 20, 20) if lum > 140 else QColor(240, 240, 240)


def label_font(pixel_size: float) -> QFont:
    """A clear, slightly heavy sans-serif for small labels such as hex coordinates."""
    f = QFont()
    f.setFamilies(["DejaVu Sans", "Verdana", "Segoe UI", "Arial", "Helvetica"])
    f.setStyleHint(QFont.SansSerif)
    f.setPixelSize(max(1, round(pixel_size)))
    f.setWeight(QFont.DemiBold)
    f.setHintingPreference(QFont.PreferFullHinting)
    return f


# Where the halo copies of a label are drawn, as fractions of the font's pixel size.
_HALO_OFFSETS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
_HALO_WIDTH = 0.11


def draw_halo_text(p: QPainter, rect: QRectF, text: str, colour: QColor) -> None:
    """Draw *text* centred in *rect* with a thin halo in the opposite shade, so each
    digit stands out on any terrain, pattern or hatching.

    The halo is the text drawn eight times, nudged a little in each direction, under
    the text itself. That uses Qt's glyph cache, so it is many times faster than
    stroking an outline path, and PDFs keep real text instead of a path per label."""
    lum = 0.299 * colour.red() + 0.587 * colour.green() + 0.114 * colour.blue()
    halo = QColor(255, 255, 255, 215) if lum < 128 else QColor(0, 0, 0, 170)
    d = max(0.5, p.font().pixelSize() * _HALO_WIDTH)
    p.save()
    p.setPen(halo)
    for dx, dy in _HALO_OFFSETS:
        p.drawText(rect.translated(dx * d, dy * d), Qt.AlignCenter, text)
    p.setPen(colour)
    p.drawText(rect, Qt.AlignCenter, text)
    p.restore()


class TerrainPainter:
    """Caches each terrain's colour and tinted pattern brush for one hex size."""

    def __init__(self, world: World, size: float) -> None:
        self.world = world
        self.size = size
        self.patterns_on = world.settings.patterns_enabled and size >= PATTERN_MIN_SIZE
        self._fills: dict[str, QColor] = {}
        self._brushes: dict[str, QBrush | None] = {}
        self._masks: dict[str, QImage | None] = {}

    def fill(self, t: TerrainType) -> QColor:
        c = self._fills.get(t.id)
        if c is None:
            c = self._fills[t.id] = QColor(t.color)
        return c

    def _mask(self, pattern_id: str) -> QImage | None:
        if pattern_id not in self._masks:
            img = None
            data = pattern_bytes(pattern_id, self.world.pattern_images)
            if data:
                loaded = QImage.fromData(data)
                if not loaded.isNull():
                    img = loaded.convertToFormat(QImage.Format_ARGB32_Premultiplied)
            self._masks[pattern_id] = img
        return self._masks[pattern_id]

    def pattern_brush(self, t: TerrainType) -> QBrush | None:
        if not (self.patterns_on and t.pattern):
            return None
        if t.id in self._brushes:
            return self._brushes[t.id]
        brush = None
        mask = self._mask(t.pattern)
        if mask is not None:
            px = max(4, round(self.size * 2))  # one tile is about one hex across
            tile = mask.scaled(px, px, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p = QPainter(tile)
            p.setCompositionMode(QPainter.CompositionMode_SourceIn)
            p.fillRect(tile.rect(), pattern_shade(self.fill(t)))
            p.end()
            brush = QBrush(tile)
        self._brushes[t.id] = brush
        return brush

    def draw_hex(self, p: QPainter, t: TerrainType, poly: QPolygonF) -> None:
        p.setBrush(self.fill(t))
        p.drawPolygon(poly)
        brush = self.pattern_brush(t)
        if brush is not None:
            pen = p.pen()
            p.setPen(Qt.NoPen)
            p.setBrush(brush)
            p.drawPolygon(poly)
            p.setPen(pen)
