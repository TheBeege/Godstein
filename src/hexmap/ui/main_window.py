"""Main window: sidebar, map area, round counter and vision view selector."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDockWidget, QFileDialog, QFormLayout, QGridLayout,
    QGroupBox, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QToolBar, QVBoxLayout, QWidget,
)

from hexmap.model import rules
from hexmap.model.actions import (
    MAP, Action, CompoundAction, History, ResizeAction, SetOrientationAction,
    SetRoundAction, SetSettingsAction, SetWorldNameAction, SetWrapAction,
)
from hexmap.model import autosave
from hexmap.model.app_settings import AppDefaults, load_defaults, save_defaults
from hexmap.model.coords import format_coord
from hexmap.model.storage import FILE_EXTENSION, WorldFileError, load_world, save_world
from hexmap.model.world import World, Wrap
from hexmap.ui.dialogs import NewWorldDialog, ResizeDialog, WorldSettingsDialog
from hexmap.model.memory import advance_round_action
from hexmap.model.notes import NOTES, note_at
from hexmap.model.exports import world_folder_name
from hexmap.ui.export_actions import ExportController
from hexmap.ui.hex_notes import NotesController
from hexmap.ui.icon_panel import IconController
from hexmap.ui.player_panel import PlayerController
from hexmap.ui.round_history import RoundHistoryController
from hexmap.ui.map_view import MAX_RADIUS, MapView, Tool
from hexmap.ui.terrain_dialog import TerrainTypesDialog, swatch

FILE_FILTER = f"Hexmap worlds (*{FILE_EXTENSION});;All files (*)"
AUTOSAVE_CHECK_MS = 15_000


class MainWindow(QMainWindow):
    def __init__(self, defaults: AppDefaults | None = None) -> None:
        super().__init__()
        self.defaults = defaults or load_defaults()
        self.path: Path | None = None
        self.world: World | None = None
        self.history: History | None = None
        self.map_view = MapView()
        self.setCentralWidget(self.map_view)
        self.icons = IconController(self)
        self.players = PlayerController(self)
        self.exports = ExportController(self)
        self.rounds = RoundHistoryController(self)
        self.notes = NotesController(self)
        self._build_sidebar()
        self._build_toolbar()
        self._build_menus()
        self.icons.install_menu(self.menuBar())
        self.statusBar()
        self.hover_label = QLabel()
        self.statusBar().addPermanentWidget(self.hover_label)
        self.map_view.hexHovered.connect(self._on_hover)
        self.map_view.hexSelected.connect(self._show_selected)
        self.map_view.terrainPicked.connect(self.pick_terrain)
        self.resize(1280, 820)
        self._autosave_changes = 0
        self._autosave_time = time.monotonic()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave_if_due)
        self.autosave_timer.start(AUTOSAVE_CHECK_MS)
        self.set_world(self._new_world_from_defaults(), None)

    # ---- construction ----------------------------------------------------------
    def _build_sidebar(self) -> None:
        side = QWidget()
        lay = QVBoxLayout(side)
        tools = QGroupBox("Tools")
        grid = QGridLayout(tools)
        self.tool_group = QButtonGroup(self)
        self.tool_buttons: dict[Tool, QPushButton] = {}
        for n, (tool, text, tip) in enumerate((
            (Tool.SELECT, "Select", "Click a hex to see its details (Esc)"),
            (Tool.BRUSH, "Brush", "Click or drag to paint (B)"),
            (Tool.FILL, "Fill", "Change a connected area of the same terrain (F)"),
            (Tool.RECTANGLE, "Rectangle", "Drag a box to paint every hex inside it (R)"),
        )):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, t=tool: self.set_tool(t))
            self.tool_group.addButton(b)
            self.tool_buttons[tool] = b
            grid.addWidget(b, n // 2, n % 2)
        self.tool_buttons[Tool.SELECT].setChecked(True)
        grid.addWidget(QLabel("Brush size"), 2, 0)
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(0, MAX_RADIUS)
        self.radius_spin.setSpecialValueText("1 hex")
        self.radius_spin.setPrefix("radius ")
        self.radius_spin.setToolTip("Brush radius in hexes. Shortcuts: [ and ]")
        self.radius_spin.valueChanged.connect(self.map_view.set_brush_radius)
        grid.addWidget(self.radius_spin, 2, 1)
        self.only_over_check = QCheckBox("Only paint over")
        self.only_over_combo = QComboBox()
        self.only_over_combo.setEnabled(False)
        self.only_over_check.toggled.connect(self.only_over_combo.setEnabled)
        self.only_over_check.toggled.connect(self._update_only_over)
        self.only_over_combo.currentIndexChanged.connect(self._update_only_over)
        grid.addWidget(self.only_over_check, 3, 0)
        grid.addWidget(self.only_over_combo, 3, 1)
        lay.addWidget(tools)

        terrain = QGroupBox("Terrain")
        tl = QVBoxLayout(terrain)
        self.terrain_list = QListWidget()
        self.terrain_list.setToolTip("Pick a terrain to paint with. Right-click a hex on the map to pick up its terrain.")
        self.terrain_list.itemClicked.connect(self._on_terrain_clicked)
        tl.addWidget(self.terrain_list)
        edit_terrain = QPushButton("Edit terrain types…")
        edit_terrain.clicked.connect(self.edit_terrain_types)
        tl.addWidget(edit_terrain)
        lay.addWidget(terrain, 1)

        info = QGroupBox("Selected hex")
        form = QFormLayout(info)
        self.sel_coord = QLabel("–")
        self.sel_terrain = QLabel("–")
        form.addRow("Hex", self.sel_coord)
        form.addRow("Terrain", self.sel_terrain)
        form.addRow("Note", self.notes.sidebar_row())
        lay.addWidget(info)
        lay.addWidget(self.icons.panel)

        lay.addWidget(self.players.panel)

        world_box = QGroupBox("World")
        wf = QFormLayout(world_box)
        self.name_label = QLabel()
        self.name_label.setWordWrap(True)
        wf.addRow("Name", self.name_label)
        self.size_label = QLabel()
        self.orient_label = QLabel()
        self.wrap_label = QLabel()
        wf.addRow("Size", self.size_label)
        wf.addRow("Orientation", self.orient_label)
        wf.addRow("Wrap-around", self.wrap_label)
        lay.addWidget(world_box)

        scroll = QScrollArea()
        scroll.setWidget(side)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        dock = QDockWidget("Sidebar")
        dock.setObjectName("sidebar")
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setWidget(scroll)
        dock.setMinimumWidth(260)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Round")
        tb.setObjectName("round_toolbar")
        tb.setMovable(False)
        tb.addWidget(QLabel(" Round "))
        self.round_spin = QSpinBox()
        self.round_spin.setRange(0, 9999)
        self.round_spin.valueChanged.connect(self._on_round_changed)
        tb.addWidget(self.round_spin)
        tb.addSeparator()
        tb.addWidget(QLabel(" Vision view "))
        self.vision_combo = QComboBox()
        self.vision_combo.addItem("All (GM view)", None)
        self.vision_combo.setMinimumContentsLength(14)
        self.vision_combo.currentIndexChanged.connect(self.players._on_viewer_changed)
        tb.addWidget(self.vision_combo)
        tb.addSeparator()
        self.players.build_toolbar(tb)
        tb.addSeparator()
        self.exports.build_toolbar(tb)
        self.rounds.build_toolbar(tb)
        self.addToolBar(Qt.TopToolBarArea, tb)

    def _act(self, menu, text, slot, shortcut=None) -> QAction:
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_menus(self) -> None:
        mb = self.menuBar()
        f = mb.addMenu("&File")
        self._act(f, "&New world…", self.new_world, QKeySequence.New)
        self._act(f, "&Open…", self.open_world, QKeySequence.Open)
        self._act(f, "&Save", self.save, QKeySequence.Save)
        self._act(f, "Save &as…", self.save_as, QKeySequence.SaveAs)
        f.addSeparator()
        quit_action = self._act(f, "&Quit", self.close, QKeySequence.Quit)
        self.exports.install_menu(f, quit_action)

        e = mb.addMenu("&Edit")
        self.undo_action = self._act(e, "&Undo", self.undo, "Ctrl+Z")
        self.redo_action = self._act(e, "&Redo", self.redo, "Ctrl+Y")
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        e.addSeparator()
        self._act(e, "Edit &terrain types…", self.edit_terrain_types)

        t = mb.addMenu("&Tools")
        self._act(t, "&Select", lambda: self.set_tool(Tool.SELECT), "Esc")
        self._act(t, "&Brush", lambda: self.set_tool(Tool.BRUSH), "B")
        self._act(t, "&Fill", lambda: self.set_tool(Tool.FILL), "F")
        self._act(t, "&Rectangle", lambda: self.set_tool(Tool.RECTANGLE), "R")
        t.addSeparator()
        self._act(t, "Smaller brush", lambda: self.radius_spin.setValue(self.radius_spin.value() - 1), "[")
        self._act(t, "Larger brush", lambda: self.radius_spin.setValue(self.radius_spin.value() + 1), "]")

        m = mb.addMenu("&Map")
        self._act(m, "Re&name world…", self.rename_world)
        self._act(m, "&Resize…", self.resize_map)
        self._act(m, "Toggle hex &orientation", self.toggle_orientation, "Ctrl+T")
        wrap_menu = m.addMenu("&Wrap-around")
        self.wrap_group = QActionGroup(self)
        self.wrap_actions: dict[Wrap, QAction] = {}
        for w in Wrap:
            a = QAction(w.label, self, checkable=True)
            a.triggered.connect(lambda _=False, w=w: self.set_wrap(w))
            self.wrap_group.addAction(a)
            wrap_menu.addAction(a)
            self.wrap_actions[w] = a
        m.addSeparator()
        self.notes.install_menu(m)
        m.addSeparator()
        self._act(m, "World &settings…", self.edit_settings)

        v = mb.addMenu("&View")
        self._act(v, "Zoom &in", lambda: self.map_view.zoom_by(1.25), QKeySequence.ZoomIn)
        self._act(v, "Zoom &out", lambda: self.map_view.zoom_by(0.8), QKeySequence.ZoomOut)
        self._act(v, "&Fit map to window", self.map_view.fit, "Ctrl+0")
        self.rounds.install_menu(v)

    # ---- world lifecycle -----------------------------------------------------
    def _new_world_from_defaults(self) -> World:
        d = self.defaults
        return World(d.width, d.height, d.orientation, d.wrap, d.world)

    def set_world(self, world: World, path: Path | None) -> None:
        self.world = world
        self.path = path
        self.history = History(world)  # a new world gets a fresh, empty undo history
        self.history.subscribe(self._on_world_changed)
        self.map_view.set_world(world, self.history)
        self._autosave_changes = self.history.changes
        self._autosave_time = time.monotonic()
        self._refresh_all()
        self.rounds.set_world()

    def _maybe_save(self) -> bool:
        """Ask about unsaved changes. Returns False if the GM cancels."""
        if not self.history or not self.history.is_dirty:
            return True
        r = QMessageBox.question(
            self, "Unsaved changes", "Save changes to this world first?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        )
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_world(self) -> None:
        if not self._maybe_save():
            return
        dlg = NewWorldDialog(self.defaults, self)
        if dlg.exec() != NewWorldDialog.Accepted:
            return
        width, height, orientation, wrap = dlg.values()
        add_c, add_r = rules.wrap_fix(orientation, width, height, wrap)
        if add_c or add_r:
            if not self._confirm_wrap_fix(add_c, add_r):
                wrap = Wrap.OFF
            else:
                width, height = width + add_c, height + add_r
        world = World(width, height, orientation, wrap, self.defaults.world)
        world.name = dlg.world_name()
        self.set_world(world, None)

    def open_world(self) -> None:
        if not self._maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open world", "", FILE_FILTER)
        if path:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> bool:
        try:
            world = load_world(path)
        except WorldFileError as exc:
            QMessageBox.critical(self, "Could not open world", str(exc))
            return False
        if not world.name:
            world.name = Path(path).stem  # files from before worlds had names
        self.set_world(world, path)
        return True

    def save(self) -> bool:
        if self.path is None:
            return self.save_as()
        return self._write(self.path)

    def save_as(self) -> bool:
        start = str(self.path) if self.path else f"{world_folder_name(self.world.name)}{FILE_EXTENSION}"
        path, _ = QFileDialog.getSaveFileName(self, "Save world", start, FILE_FILTER)
        if not path:
            return False
        p = Path(path)
        if not p.suffix:
            p = p.with_suffix(FILE_EXTENSION)
        return self._write(p)

    def _write(self, path: Path) -> bool:
        self.icons.before_save()
        try:
            save_world(self.world, path)
        except OSError as exc:
            QMessageBox.critical(self, "Could not save world", str(exc))
            return False
        self.path = path
        self.history.mark_clean()
        self.statusBar().showMessage(f"Saved {path.name}", 4000)
        self._refresh_title()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._maybe_save():
            event.accept()
            autosave.mark_clean_exit()
        else:
            event.ignore()

    # ---- autosave ---------------------------------------------------------------
    def autosave_if_due(self, force: bool = False) -> Path | None:
        """Write a backup if the world changed and the autosave interval has passed."""
        if self.history.changes == self._autosave_changes:
            return None
        due = time.monotonic() - self._autosave_time >= self.world.settings.autosave_minutes * 60
        if not (due or force):
            return None
        name = self.path.stem if self.path else world_folder_name(self.world.name)
        try:
            path = autosave.write_backup(self.world, name, self.world.settings.autosave_keep)
        except OSError as exc:
            self.statusBar().showMessage(f"Autosave failed: {exc}", 8000)
            return None
        self._autosave_changes = self.history.changes
        self._autosave_time = time.monotonic()
        self.statusBar().showMessage("Autosaved a backup", 3000)
        return path

    def offer_restore(self) -> bool:
        """At startup: if the last run did not close cleanly, offer the newest backup."""
        crashed = autosave.previous_run_crashed()
        autosave.mark_running()
        backups = autosave.list_backups() if crashed else []
        if not backups:
            return False
        newest = backups[0]
        r = QMessageBox.question(
            self, "Restore backup",
            "The app did not close properly last time.\n\n"
            f"Restore the newest autosave backup ({newest.name})?",
        )
        if r != QMessageBox.Yes:
            return False
        try:
            world = load_world(newest)
        except WorldFileError as exc:
            QMessageBox.critical(self, "Could not restore backup", str(exc))
            return False
        self.set_world(world, None)
        self.history.mark_dirty()  # it has not been saved as a world file yet
        self._refresh_title()
        return True

    # ---- painting -----------------------------------------------------------------
    def set_tool(self, tool: Tool) -> None:
        if tool is not Tool.SELECT and self.map_view.terrain_id is None:
            first = next(iter(self.world.terrain_types))
            self.select_terrain(first)
        self.icons.layer.set_placing(None, self.map_view)  # any tool choice stops placing icons
        self.map_view.set_tool(tool)
        self.tool_buttons[tool].setChecked(True)

    def select_terrain(self, terrain_id: str) -> None:
        self.map_view.terrain_id = terrain_id
        for n in range(self.terrain_list.count()):
            item = self.terrain_list.item(n)
            if item.data(Qt.UserRole) == terrain_id:
                self.terrain_list.setCurrentItem(item)

    def _on_terrain_clicked(self, item: QListWidgetItem) -> None:
        self.select_terrain(item.data(Qt.UserRole))
        if self.map_view.tool is Tool.SELECT:
            self.set_tool(Tool.BRUSH)  # picking a terrain turns the mouse into a brush

    def pick_terrain(self, terrain_id: str) -> None:
        """Eyedropper: right-click a hex to pick up its terrain."""
        if terrain_id not in self.world.terrain_types:
            return
        self.select_terrain(terrain_id)
        name = self.world.terrain_types[terrain_id].name
        self.statusBar().showMessage(f"Picked up {name}", 3000)

    def _update_only_over(self, *_) -> None:
        self.map_view.only_over = self.only_over_combo.currentData() if self.only_over_check.isChecked() else None

    def edit_terrain_types(self) -> None:
        TerrainTypesDialog(self.world, self.do, self).exec()

    # ---- edits ------------------------------------------------------------------
    def do(self, action: Action) -> None:
        self.history.push(action)

    def undo(self) -> None:
        self.history.undo()

    def redo(self) -> None:
        self.history.redo()

    def _confirm_wrap_fix(self, add_cols: int, add_rows: int) -> bool:
        msg = (
            f"For the hexes to line up across the wrapped edge, {rules.describe_fix(add_cols, add_rows)}.\n\n"
            "Add it now?"
        )
        return QMessageBox.question(self, "Wrap-around", msg) == QMessageBox.Yes

    def _apply_plan(self, plan: rules.ChangePlan, main: Action, label: str) -> None:
        """Run a change after its warnings, adding a wrap-fix resize if the GM agrees."""
        if not plan.possible:
            QMessageBox.warning(
                self, "Not possible",
                f"This change needs {rules.describe_fix(plan.add_cols, plan.add_rows)}, "
                "but the map is already at its maximum size.",
            )
            return
        steps: list[Action] = [main]
        if plan.needs_fix:
            if not self._confirm_wrap_fix(plan.add_cols, plan.add_rows):
                return
            steps.append(ResizeAction(*plan.fixed_size))
        if not self._confirm_lost(plan):
            return
        self.do(main if len(steps) == 1 else CompoundAction(label, steps))

    def _confirm_lost(self, plan: rules.ChangePlan) -> bool:
        """Warn before shrinking the map deletes icons or hex notes."""
        parts = []
        for what, hexes in (("icons", plan.lost_icon_hexes), ("hex notes", plan.lost_note_hexes)):
            if hexes:
                shown = ", ".join(hexes[:40]) + (" …" if len(hexes) > 40 else "")
                parts.append(f"Shrinking the map deletes the {what} in these hexes:\n\n{shown}")
        if not parts:
            return True
        title = "Icons will be deleted" if plan.lost_icon_hexes else "Hex notes will be deleted"
        return QMessageBox.warning(
            self, title, "\n\n".join(parts) + "\n\nContinue?",
            QMessageBox.Yes | QMessageBox.Cancel,
        ) == QMessageBox.Yes

    def resize_map(self) -> None:
        w = self.world
        if w.round >= 1 and QMessageBox.warning(
            self, "Resize during play",
            f"The round counter is {w.round}. Resizing now changes the map players already know.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.Cancel,
        ) != QMessageBox.Yes:
            return
        dlg = ResizeDialog(w.width, w.height, self)
        if dlg.exec() != ResizeDialog.Accepted:
            return
        width, height = dlg.values()
        if (width, height) == (w.width, w.height):
            return
        plan = rules.plan_resize(w, width, height)
        if not plan.possible:
            return  # cannot happen: an odd size is at most 299, so +1 still fits
        if plan.needs_fix and not self._confirm_wrap_fix(plan.add_cols, plan.add_rows):
            return  # keep the previous size
        if not self._confirm_lost(plan):
            return
        # The wrap fix replaces the requested size, so one resize step covers both.
        self.do(ResizeAction(*plan.fixed_size))

    def rename_world(self) -> None:
        name, ok = QInputDialog.getText(self, "Rename world", "World name:", text=self.world.name)
        if ok and name.strip() and name.strip() != self.world.name:
            self.do(SetWorldNameAction(name))

    def toggle_orientation(self) -> None:
        new = self.world.orientation.toggled()
        self._apply_plan(rules.plan_orientation(self.world, new), SetOrientationAction(new), "Switch hex orientation")

    def set_wrap(self, wrap: Wrap) -> None:
        if wrap is self.world.wrap:
            return
        self._apply_plan(rules.plan_wrap(self.world, wrap), SetWrapAction(wrap), "Change wrap-around")
        self._refresh_world_info()  # puts the radio back if the GM cancelled

    def edit_settings(self) -> None:
        dlg = WorldSettingsDialog(self.world.settings, self)
        if dlg.exec() != WorldSettingsDialog.Accepted:
            return
        new = dlg.values()
        if new != self.world.settings:
            self.do(SetSettingsAction(new))
        if dlg.save_default.isChecked():
            self.defaults.world = new.copy()
            self.defaults.width, self.defaults.height = self.world.width, self.world.height
            self.defaults.orientation, self.defaults.wrap = self.world.orientation, self.world.wrap
            try:
                save_defaults(self.defaults)
            except OSError as exc:
                QMessageBox.warning(self, "Could not save defaults", str(exc))

    def _on_round_changed(self, value: int) -> None:
        if self.world and value != self.world.round:
            if value > self.world.round:
                # recalculate vision, record the memory of the round being left, advance,
                # then recalculate again for the new round (one undo step)
                self.players.recalculate()
                self.do(advance_round_action(self.world, value))
                self.players.recalculate()
            else:
                self.do(SetRoundAction(value))

    # ---- refresh ----------------------------------------------------------------
    def _on_world_changed(self, affects: frozenset, action: Action) -> None:
        self.players.on_action(action)
        if MAP in affects:
            self.map_view.invalidate(action.changed_hexes)
        if NOTES in affects:
            self.map_view.update()
        self._refresh_all(terrain_types_changed=action.changed_hexes is None)

    def _refresh_all(self, terrain_types_changed: bool = True) -> None:
        if terrain_types_changed:
            self._refresh_terrain_lists()
        self.round_spin.blockSignals(True)
        self.round_spin.setValue(self.world.round)
        self.round_spin.blockSignals(False)
        self._refresh_world_info()
        self._show_selected(self.map_view.selected)
        self._refresh_undo()
        self._refresh_title()
        self.icons.refresh()
        self.players.refresh()
        self.rounds.refresh()
        self.notes.refresh()  # after players: the vision view may have gone back to the GM view

    def _refresh_terrain_lists(self) -> None:
        w = self.world
        current = self.map_view.terrain_id
        if current not in w.terrain_types:
            current = self.map_view.terrain_id = None
        only = self.only_over_combo.currentData()
        self.terrain_list.clear()
        self.only_over_combo.blockSignals(True)
        self.only_over_combo.clear()
        for t in w.terrain_types.values():
            tip = f"{t.name}: default vision cost {'impassable' if t.vision_cost >= 99 else f'{t.vision_cost:g}'}"
            item = QListWidgetItem(swatch(t.color), t.name)
            item.setData(Qt.UserRole, t.id)
            item.setToolTip(tip)
            self.terrain_list.addItem(item)
            if t.id == current:
                self.terrain_list.setCurrentItem(item)
            self.only_over_combo.addItem(swatch(t.color), t.name, t.id)
        idx = self.only_over_combo.findData(only)
        self.only_over_combo.setCurrentIndex(max(0, idx))
        self.only_over_combo.blockSignals(False)
        self._update_only_over()

    def _refresh_world_info(self) -> None:
        w = self.world
        self.name_label.setText(w.name)
        self.size_label.setText(f"{w.width} × {w.height}")
        self.orient_label.setText(w.orientation.label)
        self.wrap_label.setText(w.wrap.label)
        self.wrap_actions[w.wrap].setChecked(True)

    def _refresh_undo(self) -> None:
        u, r = self.history.undo_label(), self.history.redo_label()
        self.undo_action.setEnabled(u is not None)
        self.undo_action.setText(f"&Undo {u}" if u else "&Undo")
        self.redo_action.setEnabled(r is not None)
        self.redo_action.setText(f"&Redo {r}" if r else "&Redo")

    def _refresh_title(self) -> None:
        file = f" ({self.path.name})" if self.path else " (not saved yet)"
        self.setWindowTitle(f"{self.world.name}{file}[*] – Hexmap")
        self.setWindowModified(self.history.is_dirty)

    def _show_selected(self, hexpos) -> None:
        w = self.world
        if hexpos and w.in_bounds(*hexpos):
            self.sel_coord.setText(format_coord(*hexpos, w.width, w.height))
            self.sel_terrain.setText(w.terrain_type_at(*hexpos).name)
        else:
            self.sel_coord.setText("–")
            self.sel_terrain.setText("–")
        self.notes.refresh()

    def _on_hover(self, hexpos) -> None:
        w = self.world
        if hexpos:
            t = w.terrain_type_at(*hexpos)
            what = self.players.hover_text(hexpos)  # in a player's view: what they know
            note = "  · GM note" if self.players.viewer is None and note_at(w, hexpos) else ""
            self.hover_label.setText(f"{format_coord(*hexpos, w.width, w.height)}  {what or t.name}{note}")
        else:
            self.hover_label.setText("")
