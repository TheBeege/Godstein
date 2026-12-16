"""Main window: sidebar, map area, round counter and vision view selector."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox, QDockWidget, QFileDialog, QFormLayout, QGroupBox, QLabel, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QSpinBox, QToolBar, QVBoxLayout, QWidget,
)

from hexmap.model import rules
from hexmap.model.actions import (
    MAP, Action, CompoundAction, History, ResizeAction, SetOrientationAction,
    SetRoundAction, SetSettingsAction, SetWrapAction,
)
from hexmap.model.app_settings import AppDefaults, load_defaults, save_defaults
from hexmap.model.coords import format_coord
from hexmap.model.storage import FILE_EXTENSION, WorldFileError, load_world, save_world
from hexmap.model.world import World, Wrap
from hexmap.ui.dialogs import NewWorldDialog, ResizeDialog, WorldSettingsDialog
from hexmap.ui.icon_panel import IconController
from hexmap.ui.map_view import MapView

FILE_FILTER = f"Hexmap worlds (*{FILE_EXTENSION});;All files (*)"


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
        self._build_sidebar()
        self._build_toolbar()
        self._build_menus()
        self.icons.install_menu(self.menuBar())
        self.statusBar()
        self.hover_label = QLabel()
        self.statusBar().addPermanentWidget(self.hover_label)
        self.map_view.hexHovered.connect(self._on_hover)
        self.map_view.hexSelected.connect(self._show_selected)
        self.resize(1280, 820)
        self.set_world(self._new_world_from_defaults(), None)

    # ---- construction ----------------------------------------------------------
    def _build_sidebar(self) -> None:
        side = QWidget()
        lay = QVBoxLayout(side)
        tools = QGroupBox("Tools")
        tl = QVBoxLayout(tools)
        select_btn = QPushButton("Select")
        select_btn.setCheckable(True)
        select_btn.setChecked(True)
        tl.addWidget(select_btn)
        tl.addWidget(QLabel("Terrain painting arrives in stage 2."))
        lay.addWidget(tools)

        info = QGroupBox("Selected hex")
        form = QFormLayout(info)
        self.sel_coord = QLabel("–")
        self.sel_terrain = QLabel("–")
        form.addRow("Hex", self.sel_coord)
        form.addRow("Terrain", self.sel_terrain)
        lay.addWidget(info)
        lay.addWidget(self.icons.panel)

        players = QGroupBox("Players")
        pl = QVBoxLayout(players)
        self.player_list = QListWidget()
        self.player_list.setEnabled(False)
        pl.addWidget(self.player_list)
        lay.addWidget(players)

        world_box = QGroupBox("World")
        wf = QFormLayout(world_box)
        self.size_label = QLabel()
        self.orient_label = QLabel()
        self.wrap_label = QLabel()
        wf.addRow("Size", self.size_label)
        wf.addRow("Orientation", self.orient_label)
        wf.addRow("Wrap-around", self.wrap_label)
        lay.addWidget(world_box)
        lay.addStretch(1)

        dock = QDockWidget("Sidebar")
        dock.setObjectName("sidebar")
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setWidget(side)
        dock.setMinimumWidth(230)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Round")
        tb.setObjectName("round_toolbar")
        tb.setMovable(False)
        tb.addWidget(QLabel(" Round "))
        self.round_spin = QSpinBox()
        self.round_spin.setRange(1, 9999)
        self.round_spin.valueChanged.connect(self._on_round_changed)
        tb.addWidget(self.round_spin)
        tb.addSeparator()
        tb.addWidget(QLabel(" Vision view "))
        self.vision_combo = QComboBox()
        self.vision_combo.addItem("All (GM view)")
        tb.addWidget(self.vision_combo)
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
        self._act(f, "&Quit", self.close, QKeySequence.Quit)

        e = mb.addMenu("&Edit")
        self.undo_action = self._act(e, "&Undo", self.undo, "Ctrl+Z")
        self.redo_action = self._act(e, "&Redo", self.redo, "Ctrl+Y")
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])

        m = mb.addMenu("&Map")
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
        self._act(m, "World &settings…", self.edit_settings)

        v = mb.addMenu("&View")
        self._act(v, "Zoom &in", lambda: self.map_view.zoom_by(1.25), QKeySequence.ZoomIn)
        self._act(v, "Zoom &out", lambda: self.map_view.zoom_by(0.8), QKeySequence.ZoomOut)
        self._act(v, "&Fit map to window", self.map_view.fit, "Ctrl+0")

    # ---- world lifecycle -----------------------------------------------------
    def _new_world_from_defaults(self) -> World:
        d = self.defaults
        return World(d.width, d.height, d.orientation, d.wrap, d.world)

    def set_world(self, world: World, path: Path | None) -> None:
        self.world = world
        self.path = path
        self.history = History(world)  # a new world gets a fresh, empty undo history
        self.history.subscribe(self._on_world_changed)
        self.map_view.set_world(world)
        self._refresh_all()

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
        self.set_world(World(width, height, orientation, wrap, self.defaults.world), None)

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
        self.set_world(world, path)
        return True

    def save(self) -> bool:
        if self.path is None:
            return self.save_as()
        return self._write(self.path)

    def save_as(self) -> bool:
        start = str(self.path) if self.path else f"world{FILE_EXTENSION}"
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
        else:
            event.ignore()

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
        if plan.lost_icon_hexes and not self._confirm_lost_icons(plan.lost_icon_hexes):
            return
        self.do(main if len(steps) == 1 else CompoundAction(label, steps))

    def _confirm_lost_icons(self, hexes: list[str]) -> bool:
        shown = ", ".join(hexes[:40]) + (" …" if len(hexes) > 40 else "")
        return QMessageBox.warning(
            self, "Icons will be deleted",
            f"Shrinking the map deletes the icons in these hexes:\n\n{shown}\n\nContinue?",
            QMessageBox.Yes | QMessageBox.Cancel,
        ) == QMessageBox.Yes

    def resize_map(self) -> None:
        w = self.world
        if w.round >= 2 and QMessageBox.warning(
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
        if plan.lost_icon_hexes and not self._confirm_lost_icons(plan.lost_icon_hexes):
            return
        # The wrap fix replaces the requested size, so one resize step covers both.
        self.do(ResizeAction(*plan.fixed_size))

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
            self.do(SetRoundAction(value))

    # ---- refresh ----------------------------------------------------------------
    def _on_world_changed(self, affects: frozenset) -> None:
        if MAP in affects:
            self.map_view.invalidate()
        self._refresh_all(map_changed=MAP in affects)

    def _refresh_all(self, map_changed: bool = True) -> None:
        self.round_spin.blockSignals(True)
        self.round_spin.setValue(self.world.round)
        self.round_spin.blockSignals(False)
        self._refresh_world_info()
        self._show_selected(self.map_view.selected)
        self._refresh_undo()
        self._refresh_title()
        self.icons.refresh()

    def _refresh_world_info(self) -> None:
        w = self.world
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
        name = self.path.name if self.path else "Untitled world"
        self.setWindowTitle(f"{name}[*] – Hexmap")
        self.setWindowModified(self.history.is_dirty)

    def _show_selected(self, hexpos) -> None:
        w = self.world
        if hexpos and w.in_bounds(*hexpos):
            self.sel_coord.setText(format_coord(*hexpos, w.width, w.height))
            self.sel_terrain.setText(w.terrain_type_at(*hexpos).name)
        else:
            self.sel_coord.setText("–")
            self.sel_terrain.setText("–")

    def _on_hover(self, hexpos) -> None:
        w = self.world
        if hexpos:
            t = w.terrain_type_at(*hexpos)
            self.hover_label.setText(f"{format_coord(*hexpos, w.width, w.height)}  {t.name}")
        else:
            self.hover_label.setText("")
