"""Player and world map exports as PNG, PDF or JPEG (spec section 9).

A page has a header with the player's name and the round, the map cropped to what
the player sees or remembers (the whole map for the world export) with hex
coordinates, "seen round N" labels in the left margin next to each remembered
area, and a legend of terrain, icons and players on the right.

GM hex notes (world.hex_notes) are never drawn on any export, the world map included.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPageSize, QPainter, QPdfWriter, QPen

from hexmap.model.coords import format_coord
from hexmap.model.exports import crop_range, export_filename, remembered_areas, world_folder_name, world_map_filename
from hexmap.model.geometry import hex_center
from hexmap.model.icons import resolve_type
from hexmap.model.memory import player_view, view_icons
from hexmap.model.players import player_by_id
from hexmap.model.terrain import CORRUPTED_ID
from hexmap.model.vision import UNKNOWN_FILL_HEX, UNKNOWN_OUTLINE_HEX, owners_shown_to
from hexmap.ui.icon_layer import IconLayer
from hexmap.ui.player_panel import hatch_brush
from hexmap.ui.render import TerrainPainter, draw_halo_text, hex_polygon, label_font, text_colour

PDF_DPI = 150
RASTER_SCALE = 2  # PNG/JPEG are drawn at twice the layout size so small text stays crisp
# ...unless that image would be bigger than this; then they are drawn at the layout size.
# 64 megapixels is about 256 MB of memory while drawing.
MAX_RASTER_PIXELS = 64_000_000
INK = QColor(30, 30, 30)


class _Canvas:
    """Stands in for the map view so the icon layer can draw onto a page."""

    def __init__(self, world, scale: float, offset: QPointF, w: float, h: float) -> None:
        self.world, self.scale, self.offset = world, scale, offset
        self._w, self._h = w, h

    def width(self) -> float:
        return self._w

    def height(self) -> float:
        return self._h


class MapExport:
    """One exported map. `viewer` is a player id, or None for the full world map."""

    def __init__(self, world, viewer: str | None, library: dict, images) -> None:
        self.world, self.viewer, self.library, self.images = world, viewer, library, images
        w = world
        self.s = s = max(4.0, w.settings.export_px_per_hex / 2.0)  # hex size: centre to corner
        self.unit = max(11.0, min(28.0, s * 0.45))  # base text size
        if viewer is None:
            self.pv = None
            hexes = None
            self.title = f"{w.name} – world map – round {w.round}"
            self.subtitle = "Game master's view: everything, all owners"
            self.icons = list(w.icons)
        else:
            self.pv = player_view(w, viewer)
            hexes = set(self.pv.live) | set(self.pv.known)
            p = player_by_id(w, viewer)
            self.title = f"{p.name if p else viewer} – {w.name} – round {w.round}"
            self.subtitle = "What this player sees now, and remembers"
            self.icons = view_icons(w, viewer, self.pv)
        self.rng = c0, r0, c1, r1 = crop_range(w, hexes)
        self.hexes = [(c, r) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        xs, ys = zip(*(hex_center(c, r, w.orientation, s) for c, r in self.hexes))
        self.map_x0, self.map_y0 = min(xs) - s, min(ys) - s
        self.map_w = max(xs) + s - self.map_x0
        self.map_h = max(ys) + s - self.map_y0
        # remembered areas, labelled in the left margin
        remembered = {}
        if self.pv is not None:
            for h in self.hexes:
                m = self.pv.remembered(h)
                if m is not None:
                    remembered[h] = m.round
        self.areas = remembered_areas(w, remembered)
        u = self.unit
        self.header_h = u * 4.2
        self.left_w = u * 8.5 if self.areas else u * 1.5
        self.legend_w = u * 15
        self.legend = self._legend_entries()
        legend_h = (len(self.legend) + 1) * u * 1.8
        self.width = math.ceil(self.left_w + self.map_w + u * 1.5 + self.legend_w)
        self.height = math.ceil(self.header_h + max(self.map_h, legend_h) + u * 1.5)

    # ---- what is in the legend ---------------------------------------------------------
    def _drawn_terrain(self, h) -> str | None:
        pv = self.pv
        if pv is None or h in pv.live:
            return self.world.terrain_at(*h)
        m = pv.known.get(h)
        return m.terrain if m else None

    def _legend_entries(self) -> list[tuple]:
        w = self.world
        used_terrain = {self._drawn_terrain(h) for h in self.hexes} - {None}
        entries: list[tuple] = [("heading", "Terrain")]
        for t in w.terrain_types.values():
            if t.id in used_terrain:
                entries.append(("terrain", t))
        if any(tid not in w.terrain_types for tid in used_terrain):
            entries.append(("terrain", w.terrain_types[CORRUPTED_ID]))
        c0, r0, c1, r1 = self.rng
        in_crop = [i for i in self.icons if c0 <= i.col <= c1 and r0 <= i.row <= r1]
        type_ids = list(dict.fromkeys(i.type_id for i in in_crop))
        if type_ids:
            entries.append(("heading", "Icons"))
            for tid in type_ids:
                entries.append(("icon", resolve_type(w, self.library, tid), tid))
            if any(i.hidden for i in in_crop):
                entries.append(("hidden_note",))
        owners = list(dict.fromkeys(
            pid for i in in_crop for pid in owners_shown_to(w, i, self.viewer, self.library)
        ))
        if self.viewer is not None and self.viewer not in owners:
            owners.insert(0, self.viewer)
        players = [player_by_id(w, pid) for pid in owners]
        players = [p for p in players if p is not None] if self.viewer else list(w.players)
        if players:
            entries.append(("heading", "Players"))
            entries += [("player", p) for p in players]
        if self.pv is not None:
            entries.append(("heading", "Map"))
            entries.append(("remembered",))
            entries.append(("unknown",))
        return entries

    # ---- painting --------------------------------------------------------------------------
    def paint(self, p: QPainter) -> None:
        w, s, u = self.world, self.s, self.unit
        p.fillRect(QRectF(0, 0, self.width, self.height), Qt.white)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self._paint_header(p)
        mx, my = self.left_w, self.header_h
        p.save()
        p.translate(mx, my)
        p.setClipRect(QRectF(0, 0, self.map_w, self.map_h))
        self._paint_hexes(p)
        layer = IconLayer(self.images, lambda: self.library, lambda a: None)
        layer.icon_source = lambda world: self.icons
        layer.owner_names_min_px = 8  # exports always name owners when there is any room
        layer.owner_filter = lambda world, icon: owners_shown_to(world, icon, self.viewer, self.library)
        layer.paint(p, _Canvas(w, s, QPointF(-self.map_x0, -self.map_y0), self.map_w, self.map_h))
        p.setFont(label_font(max(7.0, s * 0.30)))
        for rect, text, colour in self._top_labels:
            draw_halo_text(p, rect, text, colour)
        p.restore()
        p.setPen(QPen(QColor(120, 120, 120), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(mx, my, self.map_w, self.map_h))
        self._paint_round_labels(p)
        self._paint_legend(p, mx + self.map_w + u * 1.5, my)

    def _font(self, scale: float = 1.0, bold: bool = False) -> QFont:
        f = QFont()
        f.setPixelSize(max(6, int(self.unit * scale)))
        f.setBold(bold)
        return f

    def _paint_header(self, p: QPainter) -> None:
        u = self.unit
        p.setPen(INK)
        p.setFont(self._font(1.8, True))
        p.drawText(QRectF(u, u * 0.4, self.width - 2 * u, u * 2.2), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(self._font(1.0))
        p.setPen(QColor(90, 90, 90))
        p.drawText(QRectF(u, u * 2.5, self.width - 2 * u, u * 1.4), Qt.AlignLeft | Qt.AlignVCenter, self.subtitle)

    def _paint_hexes(self, p: QPainter) -> None:
        w, s = self.world, self.s
        ox, oy = -self.map_x0, -self.map_y0
        terrain = TerrainPainter(w, s)
        hatch = hatch_brush()
        edge = QPen(QColor(0, 0, 0, 70), 0.8)
        unknown_pen = QPen(QColor(UNKNOWN_OUTLINE_HEX), 0.8)
        unknown_fill = QColor(UNKNOWN_FILL_HEX)
        p.setFont(label_font(max(7.0, s * 0.32)))
        # owner names go under icons, so those hexes get their coordinate at the top,
        # drawn after the icons so it stays on top
        with_icons = {(i.col, i.row) for i in self.icons}
        self._top_labels: list[tuple[QRectF, str, QColor]] = []
        for c, r in self.hexes:
            cx, cy = hex_center(c, r, w.orientation, s)
            poly = hex_polygon(cx + ox, cy + oy, w.orientation, s)
            tid = self._drawn_terrain((c, r))
            if tid is None:
                p.setPen(unknown_pen)
                p.setBrush(unknown_fill)
                p.drawPolygon(poly)
                fill = unknown_fill
            else:
                t = w.terrain_types.get(tid) or w.terrain_types[CORRUPTED_ID]
                p.setPen(edge)
                terrain.draw_hex(p, t, poly)
                fill = terrain.fill(t)
                if self.pv is not None and self.pv.remembered((c, r)) is not None:
                    p.setPen(Qt.NoPen)
                    p.setBrush(hatch)
                    p.drawPolygon(poly)
            colour = text_colour(fill) if tid is not None else QColor(105, 105, 105)
            text = format_coord(c, r, w.width, w.height)
            if (c, r) in with_icons:
                self._top_labels.append((QRectF(cx + ox - s, cy + oy - s * 0.86, 2 * s, s * 0.42), text, colour))
            else:
                draw_halo_text(p, QRectF(cx + ox - s, cy + oy + s * 0.22, 2 * s, s * 0.5), text, colour)

    def _paint_round_labels(self, p: QPainter) -> None:
        if not self.areas:
            return
        w, s, u = self.world, self.s, self.unit
        mx, my = self.left_w, self.header_h
        p.setFont(self._font(0.9, True))
        fm = QFontMetricsF(p.font())
        line_h = fm.height() * 1.15
        placed: list[tuple[float, int, QPointF]] = []
        for rnd, area in self.areas:
            pts = [hex_center(c, r, w.orientation, s) for c, r in area]
            x, y = min(pts)  # the left-most hex of the area
            anchor = QPointF(mx + x - self.map_x0, my + y - self.map_y0)
            placed.append((anchor.y(), rnd, anchor))
        placed.sort(key=lambda t: t[0])
        last = my - line_h
        for y, rnd, anchor in placed:
            y = max(y, last + line_h)  # never overlap the label above
            last = y
            text = f"seen round {rnd}"
            right = mx - u * 0.6
            p.setPen(QPen(QColor(110, 110, 110), 0.8, Qt.DashLine))
            p.drawLine(QPointF(right + 2, y), anchor)
            p.setPen(INK)
            p.drawText(QRectF(2, y - line_h / 2, right - 2, line_h), Qt.AlignRight | Qt.AlignVCenter, text)

    def _paint_legend(self, p: QPainter, x: float, y: float) -> None:
        u = self.unit
        row = u * 1.8
        sw = u * 1.3  # swatch size
        w = self.world
        terrain = TerrainPainter(w, sw / 2)
        hatch = hatch_brush()
        for entry in self.legend:
            kind = entry[0]
            cy = y + row / 2
            text_rect = QRectF(x + sw + u * 0.6, y, self.legend_w - sw - u * 0.6, row)
            p.setPen(INK)
            if kind == "heading":
                p.setFont(self._font(1.1, True))
                p.drawText(QRectF(x, y, self.legend_w, row), Qt.AlignLeft | Qt.AlignBottom, entry[1])
                y += row
                continue
            p.setFont(self._font(0.95))
            label = ""
            if kind == "terrain":
                t = entry[1]
                p.setPen(QPen(QColor(0, 0, 0, 90), 0.8))
                terrain.draw_hex(p, t, hex_polygon(x + sw / 2, cy, w.orientation, sw / 2))
                label = t.name
            elif kind == "icon":
                t, tid = entry[1], entry[2]
                img = self.images.image(t, round(sw), False)
                p.drawImage(QRectF(x, cy - img.height() / 2, img.width(), img.height()), img)
                label = t.name if t else f"Unknown ({tid})"
            elif kind == "hidden_note":
                img = self.images.image(None, round(sw), True)
                p.drawImage(QRectF(x, cy - img.height() / 2, img.width(), img.height()), img)
                label = "Purple: hidden"
            elif kind == "player":
                pl = entry[1]
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pl.color))
                p.drawEllipse(QPointF(x + sw / 2, cy), sw * 0.4, sw * 0.4)
                label = pl.name
            elif kind == "remembered":
                poly = hex_polygon(x + sw / 2, cy, w.orientation, sw / 2)
                p.setPen(QPen(QColor(0, 0, 0, 90), 0.8))
                p.setBrush(QColor(235, 235, 235))
                p.drawPolygon(poly)
                p.setBrush(hatch)
                p.drawPolygon(poly)
                label = "Remembered (hatched)"
            elif kind == "unknown":
                p.setPen(QPen(QColor(UNKNOWN_OUTLINE_HEX), 0.8))
                p.setBrush(QColor(UNKNOWN_FILL_HEX))
                p.drawPolygon(hex_polygon(x + sw / 2, cy, w.orientation, sw / 2))
                label = "Not seen"
            p.setPen(INK)
            p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, label)
            y += row

    # ---- files -------------------------------------------------------------------------------
    def raster_scale(self) -> int:
        """Twice the layout size for crisp text, or the layout size for maps so big that
        doubling would make an image too large to draw quickly or keep in memory."""
        if self.width * self.height * RASTER_SCALE**2 <= MAX_RASTER_PIXELS:
            return RASTER_SCALE
        return 1

    def to_image(self, scale: int | None = None) -> QImage:
        if scale is None:
            scale = self.raster_scale()
        img = QImage(self.width * scale, self.height * scale, QImage.Format_RGB32)
        img.setDotsPerMeterX(round(PDF_DPI * scale / 0.0254))
        img.setDotsPerMeterY(round(PDF_DPI * scale / 0.0254))
        p = QPainter(img)
        p.scale(scale, scale)
        self.paint(p)
        p.end()
        return img

    def save(self, path: Path, fmt: str) -> None:
        path = Path(path)
        if fmt == "pdf":
            writer = QPdfWriter(str(path))
            writer.setResolution(PDF_DPI)
            writer.setPageSize(QPageSize(QSizeF(self.width / PDF_DPI, self.height / PDF_DPI), QPageSize.Inch, "Map"))
            writer.setPageMargins(QMarginsF(0, 0, 0, 0))
            writer.setTitle(self.title)
            writer.setCreator("Hexmap")
            p = QPainter(writer)
            if not p.isActive():
                raise OSError(f"Could not write {path}")
            # page units are device pixels at PDF_DPI; fit the layout exactly
            k = min(writer.width() / self.width, writer.height() / self.height)
            p.scale(k, k)
            self.paint(p)
            p.end()
        elif fmt == "png":
            if not self.to_image().save(str(path), "PNG"):
                raise OSError(f"Could not write {path}")
        else:
            if not self.to_image().save(str(path), "JPG", 92):
                raise OSError(f"Could not write {path}")


def world_export_folder(world, export_folder: Path) -> Path:
    """Exports go into a folder named after the world, inside the chosen export folder."""
    return Path(export_folder) / world_folder_name(world.name)


def export_all(world, export_folder: Path, fmt: str, library: dict, images) -> list[Path]:
    """Every player's map and the full world map, in a folder named after the world,
    named worldname_round#_playername and worldname_round#_world."""
    folder = world_export_folder(world, export_folder)
    folder.mkdir(parents=True, exist_ok=True)
    world_file = world_map_filename(world.name, world.round, fmt)
    taken: set[str] = {world_file.lower()}  # keep this name for the world map
    out = []
    for pl in world.players:
        path = folder / export_filename(world.name, world.round, pl.name, fmt, taken)
        MapExport(world, pl.id, library, images).save(path, fmt)
        out.append(path)
    path = folder / world_file
    MapExport(world, None, library, images).save(path, fmt)
    out.append(path)
    return out
