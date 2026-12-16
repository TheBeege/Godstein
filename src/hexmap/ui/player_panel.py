"""Players in the main window: the sidebar list, the vision view selector,
Recalculate vision, and the fog drawn over hexes the chosen player cannot see."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout,
)

from hexmap.model.geometry import hex_center, map_bounds, visible_range
from hexmap.model.icon_actions import DeleteIconsAction, EditIconAction, RemovePlayerOwnershipAction
from hexmap.model.players import (
    AddPlayerAction, DeletePlayerAction, EditPlayerAction, Player, icons_owned_by_count, next_colour,
    next_player_id, player_by_id,
)
from hexmap.model.vision import UNKNOWN_FILL_HEX, UNKNOWN_OUTLINE_HEX, calculate_vision, icon_seen_by, owners_shown_to
from hexmap.ui.player_dialog import PlayerDialog
from hexmap.ui.render import hex_polygon

# Unknown hexes are white with a thin light grey outline, so player maps print well
# (spec section 6). Exports use the same colours.
UNKNOWN_FILL = QColor(UNKNOWN_FILL_HEX)
UNKNOWN_OUTLINE = QColor(UNKNOWN_OUTLINE_HEX)
FOG_CACHE_MAX_PX = 4096
# Actions after which the players who lost an owner or an icon get their vision recalculated.
_RECALC_AFTER = (DeleteIconsAction, RemovePlayerOwnershipAction, DeletePlayerAction)


def _swatch(colour: str, size: int = 14) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(QColor(colour))
    return pm


class VisionOverlay:
    """Draws every hex the selected player cannot see as a blank white hex."""

    def __init__(self, controller: "PlayerController") -> None:
        self.c = controller
        self._img: QImage | None = None
        self._img_key = None
        self._img_scale = 1.0

    def paint(self, p: QPainter, view) -> None:
        pid = self.c.viewer
        w = view.world
        if pid is None or w is None:
            return
        vis = w.vision.get(pid)
        hexes = vis.hexes if vis else set()
        bw, bh = map_bounds(w.width, w.height, w.orientation)
        cache_s = min(8.0, FOG_CACHE_MAX_PX / max(bw, bh))
        p.save()
        if view.scale <= cache_s * 1.5:
            key = (id(vis), w.width, w.height, w.orientation, len(hexes))
            if key != self._img_key:
                self._build(w, hexes, cache_s, bw, bh)
                self._img_key = key
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            k = view.scale / self._img_scale
            p.drawImage(QRectF(view.offset.x(), view.offset.y(), self._img.width() * k, self._img.height() * k), self._img)
        else:
            s, ox, oy = view.scale, view.offset.x(), view.offset.y()
            c0, r0, c1, r1 = visible_range(-ox, -oy, view.width() - ox, view.height() - oy, w.width, w.height, w.orientation, s)
            p.setPen(QPen(UNKNOWN_OUTLINE, 1.0))
            p.setBrush(UNKNOWN_FILL)
            p.setRenderHint(QPainter.Antialiasing, True)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (c, r) not in hexes:
                        cx, cy = hex_center(c, r, w.orientation, s)
                        p.drawPolygon(hex_polygon(cx + ox, cy + oy, w.orientation, s))
        p.restore()

    def _build(self, w, hexes, s: float, bw: float, bh: float) -> None:
        img = QImage(max(1, int(bw * s) + 1), max(1, int(bh * s) + 1), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        # zoomed out the outline is a hairline, so the map still reads as hexes
        p.setPen(QPen(UNKNOWN_OUTLINE, max(0.5, s * 0.06)))
        p.setBrush(UNKNOWN_FILL)
        for r in range(w.height):
            for c in range(w.width):
                if (c, r) not in hexes:
                    cx, cy = hex_center(c, r, w.orientation, s)
                    p.drawPolygon(hex_polygon(cx, cy, w.orientation, s))
        p.end()
        self._img, self._img_scale = img, s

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
        layer.icon_filter = self._icon_shown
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
        self.window.map_view.update()

    def _icon_shown(self, world, icon) -> bool:
        if self.viewer is None:
            return True
        return icon_seen_by(world, icon, self.viewer, world.vision.get(self.viewer))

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
