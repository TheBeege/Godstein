"""Draws icons on the map and handles clicking, placing and dragging them.

MapView calls the overlay hooks (paint, mouse_press, mouse_move, mouse_release,
mouse_double_click); a hook returns True when it used the event.
"""

from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from hexmap.model.geometry import hex_center, visible_range
from hexmap.model.icons import (
    ICON_FILL, IconType, icon_by_id, icon_slots, next_icon_id, player_info, resolve_type,
)
from hexmap.model.icon_actions import MoveIconAction, PlaceIconAction
from hexmap.model.memory import RememberedIcon
from hexmap.model.world import Icon

ICON_MIN_HEX_PX = 7.0  # hex size in screen px below which icons are not drawn
OWNER_NAMES_MIN_ICON_PX = 18.0  # icon size from which owner names are written out
SELECT_COLOUR = QColor("#FFD400")


class IconLayer(QObject):
    selectionChanged = Signal(object)  # icon id or None
    editRequested = Signal(int)
    placingChanged = Signal(object)  # type id or None

    def __init__(self, images, library: Callable[[], dict[str, IconType]], do: Callable) -> None:
        super().__init__()
        self.images = images
        self.library = library  # returns the app's icon library
        self.do = do  # pushes an action onto the world's history
        self.selected_id: int | None = None
        self.owner_names_min_px = OWNER_NAMES_MIN_ICON_PX  # smaller icons get owner dots instead
        # Set by the vision view: the icons the current viewer sees (live and remembered)
        # and which owner names they see. None means the GM view: everything.
        self.icon_source: Callable | None = None  # (world) -> list of icons, or None
        self.owner_filter: Callable | None = None  # (world, icon) -> list of player ids
        self.placing: str | None = None  # type id being placed
        self.place_owner: Callable[[], str | None] = lambda: None  # owner given to new icons
        self._drag_id: int | None = None
        self._drag_from: tuple[int, int] | None = None
        self._drag_to: tuple[int, int] | None = None

    # ---- state -------------------------------------------------------------------
    def select(self, icon_id: int | None, view=None) -> None:
        if icon_id != self.selected_id:
            self.selected_id = icon_id
            self.selectionChanged.emit(icon_id)
        if view is not None:
            view.update()

    def set_placing(self, type_id: str | None, view=None) -> None:
        if type_id != self.placing:
            self.placing = type_id
            self.placingChanged.emit(type_id)
        if view is not None:
            if type_id:
                view.setCursor(Qt.CrossCursor)
            else:
                view.unsetCursor()

    def reset(self) -> None:
        self._drag_id = self._drag_from = self._drag_to = None
        self.select(None)

    # ---- geometry ----------------------------------------------------------------
    @staticmethod
    def icon_px(view, n: int) -> float:
        cell, _ = icon_slots(n)
        return cell * ICON_FILL * view.scale

    def _slot_rects(self, view, col: int, row: int, icons: list[Icon]) -> list[tuple[Icon, QRectF]]:
        w = view.world
        cx, cy = hex_center(col, row, w.orientation, view.scale)
        cx, cy = cx + view.offset.x(), cy + view.offset.y()
        cell, slots = icon_slots(len(icons))
        size = cell * ICON_FILL * view.scale
        return [
            (icon, QRectF(cx + dx * view.scale - size / 2, cy + dy * view.scale - size / 2, size, size))
            for icon, (dx, dy) in zip(icons, slots)
        ]

    def icon_at(self, view, pos: QPointF) -> Icon | None:
        if view.world is None or view.scale < ICON_MIN_HEX_PX:
            return None
        hexpos = view.hex_at(pos)
        if hexpos is None:
            return None
        icons = self._shown_by_hex(view.world).get(hexpos, [])
        cell, _ = icon_slots(len(icons))
        pad = (cell * (1 - ICON_FILL) / 2) * view.scale  # the whole grid cell counts
        for icon, rect in self._slot_rects(view, *hexpos, icons):
            if isinstance(icon, RememberedIcon):
                continue  # a player's memory of an icon cannot be selected or edited
            if rect.adjusted(-pad, -pad, pad, pad).contains(pos):
                return icon
        return None

    def displayed(self, world) -> list:
        icons = self.icon_source(world) if self.icon_source is not None else None
        return world.icons if icons is None else icons

    def owners_of(self, world, icon) -> list[str]:
        return list(icon.owners) if self.owner_filter is None else self.owner_filter(world, icon)

    def _shown_by_hex(self, world) -> dict:
        out: dict = {}
        for icon in self.displayed(world):
            out.setdefault((icon.col, icon.row), []).append(icon)
        return out

    # ---- painting ----------------------------------------------------------------
    def paint(self, p: QPainter, view) -> None:
        w = view.world
        if w is None or not w.icons:
            return
        lib = self.library()
        s, ox, oy = view.scale, view.offset.x(), view.offset.y()
        show_icons = s >= ICON_MIN_HEX_PX
        c0, r0, c1, r1 = visible_range(-ox, -oy, view.width() - ox, view.height() - oy, w.width, w.height, w.orientation, s)
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        font = QFont()
        names: list[tuple[QRectF, Icon]] = []  # drawn after every icon, so they stay readable
        for (col, row), icons in self._shown_by_hex(w).items():
            if not (c0 <= col <= c1 and r0 <= row <= r1):
                continue
            if not show_icons:
                self._paint_owner_dots(p, view, col, row, icons)
                continue
            rects = self._slot_rects(view, col, row, icons)
            size = rects[0][1].width()
            for icon, rect in rects:
                remembered = isinstance(icon, RememberedIcon)
                if remembered and icon.faded:
                    p.setOpacity(0.45)  # remembered, out of sight now
                elif icon.id == self._drag_id and self._drag_to not in (None, self._drag_from):
                    p.setOpacity(0.35)
                t = resolve_type(w, lib, icon.type_id)
                img = self.images.image(t, round(size), icon.hidden)
                o = (img.width() - round(size)) / 2
                p.drawImage(QRectF(rect.x() - o, rect.y() - o, img.width(), img.height()), img)
                p.setOpacity(1.0)
                if icon.id == self.selected_id and not remembered:
                    p.setPen(QPen(SELECT_COLOUR, 2.0))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 3, 3)
                owners = self.owners_of(w, icon)
                if owners:
                    if size >= self.owner_names_min_px:
                        names.append((rect, owners))
                    else:
                        self._paint_owner_dots_for(p, rect, owners, w)
        for rect, owners in names:
            self._paint_owner_names(p, font, rect, owners, w)
        if self._drag_id is not None and self._drag_to not in (None, self._drag_from):
            icon = icon_by_id(w, self._drag_id)
            if icon is not None:
                cx, cy = hex_center(*self._drag_to, w.orientation, s)
                size = self.icon_px(view, 1)
                img = self.images.image(resolve_type(w, lib, icon.type_id), round(size), icon.hidden)
                p.setOpacity(0.7)
                p.drawImage(QPointF(cx + ox - img.width() / 2, cy + oy - img.height() / 2), img)
                p.setOpacity(1.0)
        p.restore()

    def _paint_owner_names(self, p: QPainter, font: QFont, rect: QRectF, owners: list[str], world) -> None:
        """Each owner's name on its own line under the icon, in the player's colour."""
        px = max(8.0, min(14.0, rect.width() * 0.3))
        font.setPixelSize(int(px))
        font.setBold(True)
        fm = QFontMetricsF(font)
        halo = QPen(QColor(0, 0, 0, 170), max(1.5, px / 5), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        y = rect.bottom() + 1
        for pid in owners:
            info = player_info(world, pid)
            name, colour = info if info else (f"? {pid}", "#DDDDDD")
            y += fm.ascent()
            path = QPainterPath()
            path.addText(QPointF(rect.center().x() - fm.horizontalAdvance(name) / 2, y), font, name)
            p.strokePath(path, halo)  # dark halo so names read on any terrain
            p.fillPath(path, QColor(colour))
            y += fm.descent()

    def _paint_owner_dots_for(self, p: QPainter, rect: QRectF, owners: list[str], world) -> None:
        r = max(1.5, min(4.0, rect.width() * 0.16))
        n = len(owners)
        y = rect.bottom() + r + 1
        for i, pid in enumerate(owners):
            info = player_info(world, pid)
            x = rect.center().x() + (i - (n - 1) / 2) * (2 * r + 1)
            p.setPen(QPen(QColor(0, 0, 0, 180), 0.8))
            p.setBrush(QColor(info[1] if info else "#DDDDDD"))
            p.drawEllipse(QPointF(x, y), r, r)

    def _paint_owner_dots(self, p: QPainter, view, col: int, row: int, icons: list[Icon]) -> None:
        """Zoomed out too far for icons: a small dot in each owner's colour."""
        w = view.world
        owners = list(dict.fromkeys(pid for icon in icons for pid in self.owners_of(w, icon)))
        if not owners:
            return
        cx, cy = hex_center(col, row, w.orientation, view.scale)
        cx, cy = cx + view.offset.x(), cy + view.offset.y()
        r = max(1.2, view.scale * 0.3)
        p.setPen(Qt.NoPen)
        for i, pid in enumerate(owners[:3]):
            info = player_info(w, pid)
            p.setBrush(QColor(info[1] if info else "#DDDDDD"))
            a = 2 * math.pi * i / max(1, len(owners[:3]))
            off = 0 if len(owners) == 1 else view.scale * 0.35
            p.drawEllipse(QPointF(cx + off * math.cos(a), cy + off * math.sin(a)), r, r)

    # ---- input -------------------------------------------------------------------
    def mouse_press(self, view, event) -> bool:
        if event.button() != Qt.LeftButton or view.world is None:
            return False
        pos = event.position()
        if self.placing:
            hexpos = view.hex_at(pos)
            if hexpos is None:
                return True
            w = view.world
            t = resolve_type(w, self.library(), self.placing)
            if t is None:
                self.set_placing(None, view)
                return True
            owner = self.place_owner()
            icon = Icon(next_icon_id(w), t.id, *hexpos, hidden=t.hidden_by_default, owners=[owner] if owner else [])
            self.do(PlaceIconAction(icon, t))
            self.select(icon.id, view)
            view.selected = hexpos
            view.hexSelected.emit(hexpos)
            return True
        if getattr(getattr(view, "tool", None), "value", "select") != "select":
            return False  # a terrain tool is in use
        icon = self.icon_at(view, pos)
        if icon is not None:
            self._drag_id = icon.id
            self._drag_from = self._drag_to = (icon.col, icon.row)
            self.select(icon.id, view)
        else:
            self.select(None, view)
        return False  # the view still selects the hex

    def mouse_move(self, view, event) -> bool:
        if self._drag_id is None or not (event.buttons() & Qt.LeftButton):
            return False
        hexpos = view.hex_at(event.position())
        if hexpos is not None and hexpos != self._drag_to:
            self._drag_to = hexpos
            view.update()
        return False

    def mouse_release(self, view, event) -> bool:
        if event.button() != Qt.LeftButton or self._drag_id is None:
            return False
        icon_id, start, end = self._drag_id, self._drag_from, self._drag_to
        self._drag_id = self._drag_from = self._drag_to = None
        if end is not None and end != start and icon_by_id(view.world, icon_id) is not None:
            self.do(MoveIconAction(icon_id, *end))
            view.selected = end
            view.hexSelected.emit(end)
        view.update()
        return True

    def mouse_double_click(self, view, event) -> bool:
        if event.button() != Qt.LeftButton:
            return False
        if self.placing:
            # The first click placed an icon; the double-click opens its settings
            # instead of placing a second one.
            icon = icon_by_id(view.world, self.selected_id) if self.selected_id is not None else None
            if icon is not None and view.hex_at(event.position()) == (icon.col, icon.row):
                self.editRequested.emit(icon.id)
            return True
        if getattr(getattr(view, "tool", None), "value", "select") != "select":
            return False
        icon = self.icon_at(view, event.position())
        if icon is None:
            return False
        self.editRequested.emit(icon.id)
        return True
