"""Players in the main window: the sidebar list, the vision view selector,
Recalculate vision, and the fog drawn over hexes the chosen player cannot see."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout,
)

from hexmap.model.geometry import hex_center, map_bounds, visible_range
from hexmap.model.rounds import RewindAction
from hexmap.model.icon_actions import DeleteIconsAction, EditIconAction, RemovePlayerOwnershipAction
from hexmap.model.players import (
    AddPlayerAction, DeletePlayerAction, EditPlayerAction, Player, icons_owned_by_count, next_colour,
    next_player_id, player_by_id,
)
from hexmap.model.vision import UNKNOWN_FILL_HEX, UNKNOWN_OUTLINE_HEX, calculate_vision, owners_shown_to
from hexmap.ui.player_dialog import PlayerDialog
from hexmap.model.memory import player_view, view_icons
from hexmap.model.terrain import CORRUPTED_ID
from hexmap.model.coords import format_coord
from hexmap.ui.map_view import LABEL_MIN_SIZE
from hexmap.ui.render import TerrainPainter, hex_polygon, text_colour

# Unknown hexes are white with a thin light grey outline, so player maps print well
# (spec section 6). Exports use the same colours.
UNKNOWN_FILL = QColor(UNKNOWN_FILL_HEX)
UNKNOWN_OUTLINE = QColor(UNKNOWN_OUTLINE_HEX)
FOG_CACHE_MAX_PX = 4096
HATCH = QColor(70, 70, 70, 190)
# Actions after which the players who lost an owner or an icon get their vision recalculated.
_RECALC_AFTER = (DeleteIconsAction, RemovePlayerOwnershipAction, DeletePlayerAction, RewindAction)


def _swatch(colour: str, size: int = 14) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(QColor(colour))
    return pm


def hatch_brush() -> QBrush:
    """Grey diagonal hatch for remembered hexes: bold lines one way, unlike any terrain pattern."""
    tile = QImage(12, 12, QImage.Format_ARGB32_Premultiplied)
    tile.fill(Qt.transparent)
    p = QPainter(tile)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(HATCH, 2.2))
    for k in (-12, 0, 12):
        p.drawLine(QPointF(k, 12), QPointF(k + 12, 0))
    p.end()
    return QBrush(tile)


class VisionOverlay:
    """Draws a player's view over the live map: hexes they remember are drawn from
    their memory with a grey hatch, and hexes they never saw are blank white hexes."""

    def __init__(self, controller: "PlayerController") -> None:
        self.c = controller
        self._img: QImage | None = None
        self._img_key = None
        self._img_scale = 1.0
        self._hatch = hatch_brush()

    def paint(self, p: QPainter, view) -> None:
        w = view.world
        pv = self.c.current_view()
        if pv is None or w is None:
            return
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        cache_s = min(8.0, FOG_CACHE_MAX_PX / max(bw, bh))
        p.save()
        if view.scale <= cache_s * 1.5:
            key = (id(pv), w.width, w.height, w.orientation, w.settings.patterns_enabled)
            if key != self._img_key:
                self._img = self._render(w, pv, cache_s, 0.0, 0.0, None)
                self._img_key, self._img_scale = key, cache_s
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            k = view.scale / self._img_scale
            p.drawImage(QRectF(view.offset.x(), view.offset.y(), self._img.width() * k, self._img.height() * k), self._img)
        else:
            s, ox, oy = view.scale, view.offset.x(), view.offset.y()
            rng = visible_range(-ox, -oy, view.width() - ox, view.height() - oy, w.width, w.height, w.orientation, s)
            self._draw_hexes(p, w, pv, s, ox, oy, rng)
        p.restore()

    def _render(self, w, pv, s, ox, oy, rng) -> QImage:
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        img = QImage(max(1, int(bw * s) + 1), max(1, int(bh * s) + 1), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        self._draw_hexes(p, w, pv, s, 0.0, 0.0, (0, 0, w.width - 1, w.height - 1))
        p.end()
        return img

    def _draw_hexes(self, p: QPainter, w, pv, s: float, ox: float, oy: float, rng) -> None:
        c0, r0, c1, r1 = rng
        terrain = TerrainPainter(w, s)
        unknown_pen = QPen(UNKNOWN_OUTLINE, max(0.5, min(1.0, s * 0.06)))
        edge = QPen(QColor(0, 0, 0, 70), max(0.5, min(1.0, s * 0.06)))
        p.setRenderHint(QPainter.Antialiasing, True)
        labels = s >= LABEL_MIN_SIZE
        if labels:
            font = QFont()
            font.setPixelSize(max(7, int(s * 0.28)))
            p.setFont(font)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                h = (c, r)
                if h in pv.live:
                    continue  # the live map underneath is what they see
                cx, cy = hex_center(c, r, w.orientation, s)
                poly = hex_polygon(cx + ox, cy + oy, w.orientation, s)
                m = pv.known.get(h)
                if m is None:
                    p.setPen(unknown_pen)
                    p.setBrush(UNKNOWN_FILL)
                    p.drawPolygon(poly)
                    continue
                t = w.terrain_types.get(m.terrain) or w.terrain_types[CORRUPTED_ID]
                p.setPen(edge)
                terrain.draw_hex(p, t, poly)
                if pv.remembered(h) is not None:
                    p.setPen(Qt.NoPen)
                    p.setBrush(self._hatch)
                    p.drawPolygon(poly)
                if labels:
                    p.setPen(text_colour(terrain.fill(t)))
                    rect = QRectF(cx + ox - s, cy + oy + s * 0.25, 2 * s, s * 0.45)
                    p.drawText(rect, Qt.AlignCenter, format_coord(c, r, w.width, w.height))

    # no mouse handling
    def mouse_press(self, view, event) -> bool:
        return False

    mouse_move = mouse_release = mouse_double_click = mouse_press


class PlayerController:
    def __init__(self, window) -> None:
        self.window = window
        self.viewer: str | None = None  # None: "All (GM view)"
        self._world = None
        self._calc_marker = None
        self.overlay = VisionOverlay(self)
        window.map_view.overlays.insert(0, self.overlay)  # under the icons
        layer = window.icons.layer
        layer.icon_source = self._icons_shown
        self._pv = None
        self._pv_key = None
        layer.owner_filter = self._owners_shown
        self.panel = self._build_panel()

    @property
    def world(self):
        return self.window.world

    # ---- construction ---------------------------------------------------------------
    def _build_panel(self) -> QGroupBox:
        box = QGroupBox("Players")
        lay = QVBoxLayout(box)
        self.list = QListWidget()
        self.list.setIconSize(QSize(14, 14))
        self.list.setMaximumHeight(140)
        self.list.itemDoubleClicked.connect(lambda item: self.edit_player(item.data(Qt.UserRole)))
        self.list.currentItemChanged.connect(lambda *_: self._refresh_buttons())
        lay.addWidget(self.list)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Add…")
        self.add_btn.clicked.connect(self.add_player)
        self.edit_btn = QPushButton("Edit…")
        self.edit_btn.clicked.connect(lambda: self.edit_player())
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(lambda: self.delete_player())
        for b in (self.add_btn, self.edit_btn, self.delete_btn):
            row.addWidget(b)
        lay.addLayout(row)
        return box

    def build_toolbar(self, tb) -> None:
        self.recalc_btn = QPushButton("Recalculate vision")
        self.recalc_btn.clicked.connect(lambda: self.recalculate(announce=True))
        tb.addWidget(self.recalc_btn)
        self.vision_status = QLabel()
        tb.addWidget(self.vision_status)

    # ---- refresh ----------------------------------------------------------------------
    def refresh(self) -> None:
        if self.world is not self._world:
            self._world = self.world
            self.viewer = None
            self.recalculate()
        self._refresh_list()
        self._refresh_combo()
        self._refresh_status()

    def on_action(self, action) -> None:
        """Called for every change, undo and redo. Losing an owner or an icon recalculates
        the vision of the players affected; everything else waits for Recalculate."""
        acts = getattr(action, "actions", [action])
        if any(isinstance(a, _RECALC_AFTER) or (isinstance(a, EditIconAction) and "owners" in a.changes) for a in acts):
            self.recalculate()

    def _refresh_list(self) -> None:
        current = self._current_id()
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.world.players:
            item = QListWidgetItem(_swatch(p.color), f"{p.name}   (vision {p.vision})")
            item.setData(Qt.UserRole, p.id)
            n = icons_owned_by_count(self.world, p.id)
            item.setToolTip(f"{p.name}: vision {p.vision}, owns {n} icon{'s' if n != 1 else ''}")
            self.list.addItem(item)
            if p.id == current:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        has = self._current_id() is not None
        self.edit_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)

    def _refresh_combo(self) -> None:
        combo = self.window.vision_combo
        if self.viewer is not None and player_by_id(self.world, self.viewer) is None:
            self.viewer = None
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("All (GM view)", None)
        for p in self.world.players:
            combo.addItem(_swatch(p.color, 12), p.name, p.id)
        combo.setCurrentIndex(max(0, combo.findData(self.viewer)))
        combo.blockSignals(False)

    def _refresh_status(self) -> None:
        if not self.world.players:
            self.vision_status.setText("")
            return
        stale = self._calc_marker != self.window.history.changes
        self.vision_status.setText(" Vision may be out of date " if stale else "")
        self.vision_status.setStyleSheet("color: #B5651D; font-weight: bold;" if stale else "")

    def _current_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    # ---- vision -------------------------------------------------------------------------
    def recalculate(self, announce: bool = False) -> None:
        calculate_vision(self.world, self.window.icons.library)
        self._calc_marker = self.window.history.changes if self.window.history else None
        self._refresh_status()
        self.window.map_view.update()
        if announce:
            self.window.statusBar().showMessage("Vision recalculated", 3000)

    def set_viewer(self, player_id: str | None) -> None:
        combo = self.window.vision_combo
        combo.setCurrentIndex(max(0, combo.findData(player_id)))

    def _on_viewer_changed(self, _index: int) -> None:
        self.viewer = self.window.vision_combo.currentData()
        self.window.notes.refresh()  # GM notes are hidden in a player's view
        self.window.map_view.update()

    def current_view(self):
        """The selected player's view (live vision plus memory), or None in the GM view."""
        if self.viewer is None or self.world is None:
            return None
        w = self.world
        key = (id(w), self.viewer, w.round, self.window.history.changes, id(w.vision.get(self.viewer)), w.settings.map_memory)
        if key != self._pv_key:
            self._pv, self._pv_key = player_view(w, self.viewer), key
        return self._pv

    def _icons_shown(self, world):
        pv = self.current_view()
        return None if pv is None else view_icons(world, self.viewer, pv)

    def hover_text(self, hexpos) -> str | None:
        pv = self.current_view()
        if pv is None:
            return None
        if hexpos in pv.live:
            return None
        m = pv.known.get(hexpos)
        if m is None:
            return "unknown"
        t = self.world.terrain_types.get(m.terrain)
        name = t.name if t else "Corrupted land"
        return f"{name}, seen round {m.round}" if pv.remembered(hexpos) else name

    def _owners_shown(self, world, icon) -> list[str]:
        return owners_shown_to(world, icon, self.viewer, self.window.icons.library)

    # ---- commands ---------------------------------------------------------------------
    def add_player(self) -> None:
        w = self.world
        n = len(w.players) + 1
        name = f"Player {n}"
        while any(p.name == name for p in w.players):
            n += 1
            name = f"Player {n}"
        draft = Player(next_player_id(w), name, next_colour(w), vision=min(3, w.settings.vision_max))
        dlg = PlayerDialog(w, draft, True, self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        self.window.do(AddPlayerAction(dlg.result_player()))
        self.recalculate()  # a new player sees nothing yet, but has an entry

    def edit_player(self, player_id: str | None = None) -> None:
        p = player_by_id(self.world, player_id or self._current_id() or "")
        if p is None:
            return
        dlg = PlayerDialog(self.world, p, False, self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        new = dlg.result_player()
        if new != p:
            self.window.do(EditPlayerAction(new))

    def delete_player(self, player_id: str | None = None, confirm: bool = True) -> None:
        p = player_by_id(self.world, player_id or self._current_id() or "")
        if p is None:
            return
        n = icons_owned_by_count(self.world, p.id)
        msg = f"Delete {p.name}?"
        if n:
            msg += f"\n\nThey own {n} icon{'s' if n != 1 else ''}; their ownership will be removed."
        if confirm and QMessageBox.warning(
            self.window, "Delete player", msg, QMessageBox.Yes | QMessageBox.Cancel
        ) != QMessageBox.Yes:
            return
        self.window.do(DeletePlayerAction(p.id))
