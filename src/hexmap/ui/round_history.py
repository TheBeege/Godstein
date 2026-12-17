"""The Round history panel: every recorded round with what changed in it, going back
to the end of an earlier round, comparing two rounds (with the changed hexes
highlighted on the map), and taking back a random placement run.

MainWindow creates one RoundHistoryController and calls refresh() whenever the world
changes. The panel is a dock on the right, hidden until opened from View → Round
history or the toolbar.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDockWidget, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from hexmap.model.coords import format_coord
from hexmap.model.icons import player_info, resolve_type
from hexmap.model.rounds import (
    MapDiff, MapSnapshot, RewindAction, compare, previous_round, run_by_id, state, undo_run_action,
)
from hexmap.model.world import Icon

NOW = -1  # combo/tree data for "the live map"
HEX_ROLE = Qt.UserRole
ROUND_ROLE = Qt.UserRole + 1

TERRAIN_COLOUR = QColor("#FF8C00")
ADDED_COLOUR = QColor("#00C853")
REMOVED_COLOUR = QColor("#E53935")
CHANGED_COLOUR = QColor("#2979FF")
NOTE_COLOUR = QColor("#B000D8")
NOTE_CHARS = 60  # how much of a hex note the change list shows


def _key(rnd: int | None) -> int:
    return NOW if rnd is None else rnd


def _rnd(key) -> int | None:
    return None if key is None or key == NOW else int(key)


def _stretch_first(tree: QTreeWidget, stretch: int) -> None:
    """Column `stretch` takes the spare width; the others fit their contents."""
    header = tree.header()
    header.setStretchLastSection(False)
    for col in range(tree.columnCount()):
        header.setSectionResizeMode(col, QHeaderView.Stretch if col == stretch else QHeaderView.ResizeToContents)


def _short(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= NOTE_CHARS else line[: NOTE_CHARS - 1].rstrip() + "…"


class HighlightOverlay:
    """Outlines the hexes that changed between the two compared rounds."""

    def __init__(self) -> None:
        self.enabled = False
        self.hexes: dict[tuple[int, int], QColor] = {}

    def paint(self, p, view) -> None:
        if not self.enabled or not self.hexes or view.world is None:
            return
        p.setBrush(Qt.NoBrush)
        width = max(2.0, min(5.0, view.scale * 0.18))
        for h, colour in self.hexes.items():
            if view.world.in_bounds(*h):
                view._outline(p, h, QPen(colour, width))

    def mouse_press(self, view, event) -> bool:
        return False

    mouse_move = mouse_release = mouse_double_click = mouse_press


class RoundHistoryController:
    def __init__(self, window) -> None:
        self.window = window
        self.overlay = HighlightOverlay()
        window.map_view.overlays.append(self.overlay)
        self._diff_cache: dict[tuple[int, int], MapDiff] = {}  # (id(a), id(b)) of recorded snapshots
        self._refresh_timer = QTimer(window)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(150)
        self._refresh_timer.timeout.connect(self._refresh_now)
        self.dock = self._build_dock()

    @property
    def world(self):
        return self.window.world

    # ---- construction -------------------------------------------------------------------
    def _build_dock(self) -> QDockWidget:
        body = QWidget()
        lay = QVBoxLayout(body)

        rounds = QGroupBox("Rounds")
        rl = QVBoxLayout(rounds)
        self.rounds_tree = QTreeWidget()
        self.rounds_tree.setHeaderLabels(["Round", "Terrain", "+ Icons", "− Icons", "Edited", "Notes"])
        self.rounds_tree.setRootIsDecorated(False)
        _stretch_first(self.rounds_tree, 0)
        self.rounds_tree.setToolTip(
            "Each round's map is saved when the round ends. The numbers are what changed "
            "since the round before: terrain hexes, icons added, removed or changed, and GM hex notes changed."
        )
        self.rounds_tree.currentItemChanged.connect(self._on_round_selected)
        rl.addWidget(self.rounds_tree)
        self.rewind_btn = QPushButton("Go back to the end of this round…")
        self.rewind_btn.setToolTip(
            "Put the map back as it was when this round ended and continue from there. Undo brings it back."
        )
        self.rewind_btn.clicked.connect(self.rewind_selected)
        rl.addWidget(self.rewind_btn)
        lay.addWidget(rounds, 2)

        cmp_box = QGroupBox("Compare")
        cl = QVBoxLayout(cmp_box)
        row = QHBoxLayout()
        self.from_combo = QComboBox()
        self.to_combo = QComboBox()
        self._picked = False  # the GM picked the rounds to compare (else they follow the selected row)
        for combo in (self.from_combo, self.to_combo):
            combo.currentIndexChanged.connect(self._on_combo_picked)
        row.addWidget(QLabel("From"))
        row.addWidget(self.from_combo, 1)
        row.addWidget(QLabel("to"))
        row.addWidget(self.to_combo, 1)
        cl.addLayout(row)
        self.highlight_check = QCheckBox("Highlight changes on the map")
        self.highlight_check.setToolTip(
            "Outline changed hexes: orange for terrain, green for icons added, "
            "red for icons removed, blue for icons changed, purple for GM hex notes"
        )
        self.highlight_check.toggled.connect(self._on_highlight_toggled)
        cl.addWidget(self.highlight_check)
        self.changes_tree = QTreeWidget()
        self.changes_tree.setHeaderHidden(True)
        self.changes_tree.setToolTip("Click a change to go to its hex")
        self.changes_tree.itemClicked.connect(self._on_change_clicked)
        cl.addWidget(self.changes_tree)
        lay.addWidget(cmp_box, 3)

        runs = QGroupBox("Random placement runs")
        ul = QVBoxLayout(runs)
        self.runs_tree = QTreeWidget()
        self.runs_tree.setHeaderLabels(["Round", "Run", "On map"])
        self.runs_tree.setRootIsDecorated(False)
        _stretch_first(self.runs_tree, 1)
        self.runs_tree.currentItemChanged.connect(lambda *_: self._refresh_run_buttons())
        ul.addWidget(self.runs_tree)
        self.take_back_btn = QPushButton("Take back this run…")
        self.take_back_btn.setToolTip("Remove the icons this run placed that are still on the map. Undo brings them back.")
        self.take_back_btn.clicked.connect(self.take_back_selected)
        ul.addWidget(self.take_back_btn)
        lay.addWidget(runs, 2)

        dock = QDockWidget("Round history", self.window)
        dock.setObjectName("round_history")
        dock.setWidget(body)
        dock.setMinimumWidth(300)
        dock.visibilityChanged.connect(self._on_visibility)
        self.window.addDockWidget(Qt.RightDockWidgetArea, dock)
        dock.hide()
        return dock

    def install_menu(self, view_menu) -> None:
        a = self.dock.toggleViewAction()
        a.setText("Round &history")
        a.setShortcut(QKeySequence("Ctrl+Shift+H"))
        a.setToolTip("Show each round's map changes, compare rounds, go back to an earlier round")
        view_menu.addSeparator()
        view_menu.addAction(a)

    def build_toolbar(self, tb) -> None:
        self.toolbar_btn = QPushButton("Round history")
        self.toolbar_btn.setToolTip("Compare rounds, go back to an earlier round, take back a random placement run")
        self.toolbar_btn.clicked.connect(self.show)
        tb.addWidget(self.toolbar_btn)

    def show(self) -> None:
        self.dock.show()
        self.dock.raise_()

    # ---- refresh ---------------------------------------------------------------------------
    def refresh(self) -> None:
        """Called after every change; the panel updates shortly after, if it is open."""
        if self.dock.isVisible():
            self._refresh_timer.start()
        elif self.overlay.enabled:
            self._refresh_comparison()

    def set_world(self) -> None:
        self._diff_cache.clear()
        self._refresh_now()

    def _on_visibility(self, visible: bool) -> None:
        if visible:
            self._refresh_now()
        else:
            self.highlight_check.setChecked(False)

    def _refresh_now(self) -> None:
        if self.world is None:
            return
        self._refresh_rounds()
        self._refresh_combos()
        self._refresh_comparison()
        self._refresh_runs()

    def _diff(self, a: int | None, b: int | None) -> MapDiff:
        sa, sb = state(self.world, a), state(self.world, b)
        if a is None or b is None:
            return compare(sa, sb)
        key = (id(sa), id(sb))
        if key not in self._diff_cache:
            if len(self._diff_cache) > 500:
                self._diff_cache.clear()
            self._diff_cache[key] = compare(sa, sb)
        return self._diff_cache[key]

    def _rows(self) -> list[int | None]:
        w = self.world
        return sorted(w.snapshots) + [None]  # None: the round being played, the live map

    def _round_label(self, rnd: int | None) -> str:
        if rnd is None:
            return f"Now (round {self.world.round})"
        return f"Round {rnd}" + (" (setup)" if rnd == 0 else "")

    def _refresh_rounds(self) -> None:
        tree = self.rounds_tree
        current = tree.currentItem().data(0, ROUND_ROLE) if tree.currentItem() else NOW
        tree.blockSignals(True)
        tree.clear()
        select = None
        for rnd in self._rows():
            prev = previous_round(self.world, rnd)
            item = QTreeWidgetItem([self._round_label(rnd)])
            item.setData(0, ROUND_ROLE, _key(rnd))
            if prev is None:
                item.setText(1, "–")
                item.setToolTip(0, "The first recorded round: nothing to compare it with")
            else:
                d = self._diff(prev, rnd)
                for col, n in enumerate((len(d.terrain), len(d.added), len(d.removed), len(d.changed), len(d.notes)), 1):
                    item.setText(col, str(n) if n else "")
                    item.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
                what = "the map now" if rnd is None else f"the map as round {rnd} ended"
                item.setToolTip(0, f"Changes from the end of round {prev} to {what}")
            tree.addTopLevelItem(item)
            if item.data(0, ROUND_ROLE) == current:
                select = item
        if select is None and tree.topLevelItemCount():
            select = tree.topLevelItem(tree.topLevelItemCount() - 1)
        if select is not None:
            tree.setCurrentItem(select)
        tree.blockSignals(False)
        self._refresh_rewind_button()

    def _selected_round(self) -> int | None:
        item = self.rounds_tree.currentItem()
        return _rnd(item.data(0, ROUND_ROLE)) if item else None

    def _refresh_rewind_button(self) -> None:
        rnd = self._selected_round()
        self.rewind_btn.setEnabled(rnd is not None)
        self.rewind_btn.setText(
            f"Go back to the end of round {rnd}…" if rnd is not None else "Go back to the end of this round…"
        )

    def _on_round_selected(self, item, _prev=None) -> None:
        self._refresh_rewind_button()
        if item is None:
            return
        rnd = _rnd(item.data(0, ROUND_ROLE))
        prev = previous_round(self.world, rnd)
        self._picked = False
        self._set_combos(prev if prev is not None else rnd, rnd)

    def _on_combo_picked(self, _index: int) -> None:
        self._picked = True
        self._refresh_comparison()

    def _refresh_combos(self) -> None:
        keep = (self.from_combo.currentData(), self.to_combo.currentData())
        for combo in (self.from_combo, self.to_combo):
            combo.blockSignals(True)
            combo.clear()
            for rnd in sorted(self.world.snapshots):
                combo.addItem(f"end of round {rnd}", rnd)
            combo.addItem(f"now (round {self.world.round})", NOW)
            combo.blockSignals(False)
        if self._picked and self.from_combo.findData(keep[0]) >= 0 and self.to_combo.findData(keep[1]) >= 0:
            self._set_combos(_rnd(keep[0]), _rnd(keep[1]), refresh=False)
        else:
            self._on_round_selected(self.rounds_tree.currentItem())

    def _set_combos(self, a: int | None, b: int | None, refresh: bool = True) -> None:
        for combo, rnd in ((self.from_combo, a), (self.to_combo, b)):
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(_key(rnd))))
            combo.blockSignals(False)
        if refresh:
            self._refresh_comparison()

    # ---- comparison ------------------------------------------------------------------------
    def _refresh_comparison(self, *_) -> None:
        tree = self.changes_tree
        tree.clear()
        if self.from_combo.count() == 0:
            self.overlay.hexes = {}
            return
        a, b = _rnd(self.from_combo.currentData()), _rnd(self.to_combo.currentData())
        d = self._diff(a, b)
        new_state = state(self.world, b)
        self._fill_changes(d, new_state)
        hexes: dict[tuple[int, int], QColor] = {h: NOTE_COLOUR for h in d.notes}
        hexes.update({h: TERRAIN_COLOUR for h in d.terrain})
        for old, new, _ in d.changed:
            hexes[(old.col, old.row)] = hexes[(new.col, new.row)] = CHANGED_COLOUR
        hexes.update({(i.col, i.row): REMOVED_COLOUR for i in d.removed})
        hexes.update({(i.col, i.row): ADDED_COLOUR for i in d.added})
        self.overlay.hexes = hexes
        if self.overlay.enabled:
            self.window.map_view.update()

    def _coord(self, h, snap: MapSnapshot) -> str:
        return format_coord(h[0], h[1], snap.width, snap.height)

    def _terrain_name(self, tid: str) -> str:
        t = self.world.terrain_types.get(tid)
        return t.name if t else tid

    def _icon_text(self, icon: Icon, snap: MapSnapshot) -> str:
        t = resolve_type(self.world, self.window.icons.library, icon.type_id)
        text = t.name if t else icon.type_id
        if icon.name:
            text += f" “{icon.name}”"
        text += f" at {self._coord((icon.col, icon.row), snap)}"
        owners = [(player_info(self.world, o) or (o, ""))[0] for o in icon.owners]
        if owners:
            text += f" ({', '.join(owners)})"
        if icon.hidden:
            text += ", hidden"
        return text

    def _hex_item(self, parent, text: str, h) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent, [text])
        item.setData(0, HEX_ROLE, h)
        return item

    def _fill_changes(self, d: MapDiff, snap: MapSnapshot) -> None:
        tree = self.changes_tree
        if d.empty:
            QTreeWidgetItem(tree, ["No changes"])
            return
        if d.resized:
            (ow, oh), (nw, nh) = d.old_size, d.new_size
            QTreeWidgetItem(tree, [f"Map resized from {ow} × {oh} to {nw} × {nh}"])
        if d.terrain:
            top = QTreeWidgetItem(tree, [f"Terrain changed in {len(d.terrain)} hex{'es' if len(d.terrain) != 1 else ''}"])
            top.setForeground(0, TERRAIN_COLOUR.darker(130))
            groups: dict[tuple[str, str], list] = {}
            for h, pair in sorted(d.terrain.items(), key=lambda kv: (kv[0][1], kv[0][0])):
                groups.setdefault(pair, []).append(h)
            for (old, new), hexes in sorted(groups.items(), key=lambda kv: -len(kv[1])):
                g = QTreeWidgetItem(top, [f"{self._terrain_name(old)} → {self._terrain_name(new)}: {len(hexes)}"])
                g.setData(0, HEX_ROLE, hexes[0])
                for h in hexes[:200]:
                    self._hex_item(g, self._coord(h, snap), h)
                if len(hexes) > 200:
                    QTreeWidgetItem(g, [f"… and {len(hexes) - 200} more"])
            top.setExpanded(len(groups) <= 6)
        for icons, title, colour in (
            (d.added, "Icons added", ADDED_COLOUR), (d.removed, "Icons removed", REMOVED_COLOUR),
        ):
            if icons:
                top = QTreeWidgetItem(tree, [f"{title}: {len(icons)}"])
                top.setForeground(0, colour.darker(130))
                for icon in sorted(icons, key=lambda i: (i.row, i.col, i.id)):
                    self._hex_item(top, self._icon_text(icon, snap), (icon.col, icon.row))
                top.setExpanded(len(icons) <= 30)
        if d.changed:
            top = QTreeWidgetItem(tree, [f"Icons changed: {len(d.changed)}"])
            top.setForeground(0, CHANGED_COLOUR.darker(130))
            for old, new, fields in d.changed:
                what = ", ".join(self._field_change(f, old, new) for f in fields)
                self._hex_item(top, f"{self._icon_text(new, snap)}: {what}", (new.col, new.row))
            top.setExpanded(len(d.changed) <= 30)
        if d.notes:
            top = QTreeWidgetItem(tree, [f"GM hex notes changed: {len(d.notes)}"])
            top.setForeground(0, NOTE_COLOUR.darker(130))
            for h, (old, new) in d.notes.items():
                what = "added" if not old else "removed" if not new else "changed"
                item = self._hex_item(top, f"{self._coord(h, snap)}: {what}: “{_short(new or old)}”", h)
                item.setToolTip(0, f"Before: {old or '(no note)'}\nAfter: {new or '(no note)'}")
            top.setExpanded(len(d.notes) <= 30)

    def _field_change(self, f: str, old: Icon, new: Icon) -> str:
        if f == "owners":
            gone = [o for o in old.owners if o not in new.owners]
            came = [o for o in new.owners if o not in old.owners]
            name = lambda o: (player_info(self.world, o) or (o, ""))[0]  # noqa: E731
            parts = [f"+{name(o)}" for o in came] + [f"−{name(o)}" for o in gone]
            return "owners " + " ".join(parts) if parts else "owners reordered"
        if f == "hidden":
            return "now hidden" if new.hidden else "now visible"
        if f == "type_id":
            t = resolve_type(self.world, self.window.icons.library, old.type_id)
            return f"was {t.name if t else old.type_id}"
        if f == "name":
            return f"renamed from “{old.name}”" if old.name else "named"
        if f in ("col", "row"):
            return "moved"
        return {"notes": "notes", "vision_bonus": "vision bonus", "blocks_vision": "blocks vision"}[f]

    def _on_highlight_toggled(self, on: bool) -> None:
        self.overlay.enabled = on
        if on:
            self._refresh_comparison()
        self.window.map_view.update()

    def _on_change_clicked(self, item, _col=0) -> None:
        h = item.data(0, HEX_ROLE)
        if h is None:
            return
        h = tuple(h)
        view = self.window.map_view
        if not self.world.in_bounds(*h):
            return
        c = view.screen_center(*h)
        view.offset = view.offset + QPointF(view.width() / 2 - c.x(), view.height() / 2 - c.y())
        view.selected = h
        view.hexSelected.emit(h)
        view.update()

    # ---- going back ------------------------------------------------------------------------
    def rewind_selected(self) -> None:
        rnd = self._selected_round()
        if rnd is not None:
            self.rewind(rnd)

    def rewind(self, rnd: int, confirm: bool = True) -> bool:
        w = self.world
        if rnd not in w.snapshots:
            return False
        later = [r for r in w.snapshots if r > rnd]
        lost = f"the saved maps of round{'s' if len(later) != 1 else ''} {', '.join(map(str, sorted(later)))}, " if later else ""
        if confirm and QMessageBox.question(
            self.window, "Go back to an earlier round",
            f"Go back to the end of round {rnd}?\n\n"
            f"The terrain, icons and GM hex notes return to how they were when round {rnd} ended, and the round "
            f"counter goes to {rnd + 1}. Every change since then, {lost}the players' memory of later "
            "rounds and later random placement runs are removed.\n\n"
            "Players, terrain types and settings stay as they are. Edit → Undo brings everything back.",
        ) != QMessageBox.Yes:
            return False
        self.window.do(RewindAction(rnd))
        self.window.players.recalculate()
        self.window.statusBar().showMessage(f"Back at the end of round {rnd}. Undo brings the later rounds back.", 8000)
        return True

    # ---- placement runs ----------------------------------------------------------------------
    def _refresh_runs(self) -> None:
        tree = self.runs_tree
        current = tree.currentItem().data(0, Qt.UserRole) if tree.currentItem() else None
        tree.blockSignals(True)
        tree.clear()
        for run in reversed(self.world.placement_runs):
            on_map = len(run.icons_on_map(self.world))
            item = QTreeWidgetItem([str(run.round), run.label, f"{on_map} of {len(run.icon_ids)}"])
            item.setData(0, Qt.UserRole, run.id)
            item.setToolTip(1, run.label)
            if on_map == 0:
                for col in range(3):
                    item.setForeground(col, QColor("gray"))
                item.setToolTip(2, "None of its icons is on the map any more")
            tree.addTopLevelItem(item)
            if run.id == current:
                tree.setCurrentItem(item)
        tree.blockSignals(False)
        self._refresh_run_buttons()

    def _selected_run(self):
        item = self.runs_tree.currentItem()
        return run_by_id(self.world, item.data(0, Qt.UserRole)) if item else None

    def _refresh_run_buttons(self) -> None:
        run = self._selected_run()
        self.take_back_btn.setEnabled(bool(run and run.icons_on_map(self.world)))

    def take_back_selected(self) -> None:
        run = self._selected_run()
        if run is not None:
            self.take_back(run.id)

    def take_back(self, run_id: int, confirm: bool = True) -> bool:
        run = run_by_id(self.world, run_id)
        action = undo_run_action(self.world, run_id)
        if run is None or action is None:
            return False
        n = len(run.icons_on_map(self.world))
        edited = sum(
            1 for i in run.icons_on_map(self.world) if i.name or i.notes or i.owners
        )
        extra = f"\n\n{edited} of them were named, given notes or owners since." if edited else ""
        if confirm and QMessageBox.question(
            self.window, "Take back placement run",
            f"Take back “{run.label}” from round {run.round}?\n\n"
            f"This removes the {n} icon{'s' if n != 1 else ''} it placed that {'are' if n != 1 else 'is'} "
            f"still on the map.{extra} Edit → Undo brings them back.",
        ) != QMessageBox.Yes:
            return False
        self.window.do(action)
        self.window.statusBar().showMessage(f"Took back {n} icon{'s' if n != 1 else ''} from “{run.label}”.", 6000)
        return True
