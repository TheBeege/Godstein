"""Everything icon-related in the main window: the sidebar panel, the Icons menu and
the map layer. MainWindow creates one IconController and calls refresh() whenever
the world changes and before_save() before writing a file."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from hexmap.model.icon_actions import DeleteIconsAction, EditIconAction, SetIconTypeAction, set_hidden
from hexmap.model.icons import (
    embed_used_types, icon_by_id, icons_at, load_library, merged_types, player_choices, player_info, resolve_type,
    unique_type_id, user_icons_dir, write_icon_type,
)
from hexmap.model.placement import choose_hexes, placement_action
from hexmap.ui.icon_dialogs import IconDialog, IconTypeDialog
from hexmap.ui.icon_images import IconImages
from hexmap.ui.icon_layer import IconLayer
from hexmap.ui.placement_dialog import PlacementDialog


class IconController:
    def __init__(self, window) -> None:
        self.window = window
        self.images = IconImages()
        self.library, self.library_problems = load_library()
        self.layer = IconLayer(self.images, lambda: self.library, lambda action: self.window.do(action))
        self.layer.place_owner = lambda: self.owner_combo.currentData()
        self._world = None
        view = window.map_view
        view.overlays.append(self.layer)
        self.panel = self._build_panel()
        view.hexSelected.connect(lambda _h: self._refresh_hex_list())
        self.layer.selectionChanged.connect(self._on_layer_selection)
        self.layer.editRequested.connect(self.edit_icon)
        self.layer.placingChanged.connect(self._on_placing_changed)

    @property
    def world(self):
        return self.window.world

    @property
    def view(self):
        return self.window.map_view

    def types(self) -> dict:
        return merged_types(self.world, self.library)

    # ---- construction ---------------------------------------------------------------
    def _build_panel(self) -> QWidget:
        panel = QWidget()
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)

        place = QGroupBox("Icons")
        pl = QVBoxLayout(place)
        self.palette = QListWidget()
        self.palette.setIconSize(QSize(22, 22))
        self.palette.setMinimumHeight(150)
        self.palette.itemClicked.connect(self._on_palette_click)
        pl.addWidget(self.palette)
        owner_row = QHBoxLayout()
        owner_row.addWidget(QLabel("Owner"))
        self.owner_combo = QComboBox()
        self.owner_combo.setToolTip("New icons you place get this owner")
        owner_row.addWidget(self.owner_combo, 1)
        pl.addLayout(owner_row)
        self.place_hint = QLabel("Pick a type, then click hexes to place it.")
        self.place_hint.setWordWrap(True)
        pl.addWidget(self.place_hint)
        row = QHBoxLayout()
        add_btn = QPushButton("Add type…")
        add_btn.setToolTip("Add a custom icon type from an image file")
        add_btn.clicked.connect(self.import_type)
        edit_type_btn = QPushButton("Edit type…")
        edit_type_btn.clicked.connect(self.edit_type)
        row.addWidget(add_btn)
        row.addWidget(edit_type_btn)
        pl.addLayout(row)
        random_btn = QPushButton("Random placement…")
        random_btn.setToolTip("Place icons at random on hexes that fit rules: monsters, beasts, dragons, demons…")
        random_btn.clicked.connect(self.random_placement)
        pl.addWidget(random_btn)
        lay.addWidget(place)

        here = QGroupBox("Icons in selected hex")
        hl = QVBoxLayout(here)
        self.hex_list = QListWidget()
        self.hex_list.setIconSize(QSize(20, 20))
        self.hex_list.setMaximumHeight(120)
        self.hex_list.currentItemChanged.connect(self._on_hex_list_current)
        self.hex_list.itemDoubleClicked.connect(lambda item: self.edit_icon(item.data(Qt.UserRole)))
        hl.addWidget(self.hex_list)
        self.icon_info = QLabel()
        self.icon_info.setWordWrap(True)
        self.icon_info.setTextFormat(Qt.RichText)
        hl.addWidget(self.icon_info)
        row = QHBoxLayout()
        self.edit_btn = QPushButton("Edit…")
        self.edit_btn.clicked.connect(lambda: self.edit_icon())
        self.hide_btn = QPushButton("Hide")
        self.hide_btn.clicked.connect(self.toggle_hidden)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_icon)
        for b in (self.edit_btn, self.hide_btn, self.delete_btn):
            row.addWidget(b)
        hl.addLayout(row)
        lay.addWidget(here)
        return panel

    def install_menu(self, menubar) -> None:
        w = self.window
        m = menubar.addMenu("&Icons")

        def act(text, slot, shortcut=None):
            a = QAction(text, w)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.triggered.connect(slot)
            m.addAction(a)
            return a

        self.edit_action = act("&Edit selected icon…", lambda: self.edit_icon(), "Ctrl+E")
        self.hide_action = act("Toggle &hidden", self.toggle_hidden, "Ctrl+H")
        self.delete_action = act("&Delete selected icon", self.delete_icon, QKeySequence.Delete)
        self.stop_action = act("&Stop placing icons (Esc)", lambda: self.layer.set_placing(None, self.view))
        m.addSeparator()
        act("&Random placement…", self.random_placement, "Ctrl+Shift+R")
        m.addSeparator()
        act("&Add icon type from image…", self.import_type)
        act("Edit icon &type…", self.edit_type)
        act("&Open my icons folder", self.open_folder)
        act("&Reload icons folder", self.reload_library)
        self.stop_action.setEnabled(self.layer.placing is not None)
        self._refresh_buttons()

    # ---- refresh ----------------------------------------------------------------------
    def refresh(self) -> None:
        if self.world is not self._world:
            self._world = self.world
            self.layer.reset()
            self.layer.set_placing(None, self.view)
        elif self.layer.selected_id is not None and icon_by_id(self.world, self.layer.selected_id) is None:
            self.layer.select(None)
        self._refresh_palette()
        self._refresh_owner_combo()
        self._refresh_hex_list()
        self.view.update()

    def _refresh_owner_combo(self) -> None:
        """'No owner' plus every player; keeps the choice unless that player is gone."""
        current = self.owner_combo.currentData()
        self.owner_combo.blockSignals(True)
        self.owner_combo.clear()
        self.owner_combo.addItem("No owner", None)
        for pid, name, colour in player_choices(self.world):
            pm = QPixmap(12, 12)
            pm.fill(QColor(colour))
            self.owner_combo.addItem(QIcon(pm), name, pid)
        self.owner_combo.setCurrentIndex(max(0, self.owner_combo.findData(current)))
        self.owner_combo.blockSignals(False)

    def set_place_owner(self, player_id: str | None) -> None:
        self.owner_combo.setCurrentIndex(max(0, self.owner_combo.findData(player_id)))

    def before_save(self) -> None:
        embed_used_types(self.world, self.library)

    def _refresh_palette(self) -> None:
        current = self.layer.placing
        self.palette.blockSignals(True)
        self.palette.clear()
        for t in self.types().values():
            item = QListWidgetItem(self.images.qicon(t, 22, t.hidden_by_default), t.name)
            item.setData(Qt.UserRole, t.id)
            tips = [t.shape.capitalize()]
            if t.hidden_by_default:
                tips.append("hidden by default")
            tips.append("gives vision" if t.gives_vision else "no vision")
            if t.vision_bonus:
                tips.append(f"vision bonus {t.vision_bonus:+g}")
            if self.images.is_placeholder(t):
                tips.append("image missing")
            item.setToolTip(", ".join(tips))
            self.palette.addItem(item)
            if t.id == current:
                item.setSelected(True)
                self.palette.setCurrentItem(item)
        if current is None:
            self.palette.clearSelection()
        self.palette.blockSignals(False)

    def _refresh_hex_list(self) -> None:
        w = self.world
        hexpos = self.view.selected
        self.hex_list.blockSignals(True)
        self.hex_list.clear()
        icons = icons_at(w, *hexpos) if hexpos else []
        for icon in icons:
            t = resolve_type(w, self.library, icon.type_id)
            tname = t.name if t else f"Missing type ({icon.type_id})"
            label = f"{icon.name} ({tname})" if icon.name else tname
            if icon.hidden:
                label += " – hidden"
            item = QListWidgetItem(self.images.qicon(t, 20, icon.hidden), label)
            item.setData(Qt.UserRole, icon.id)
            self.hex_list.addItem(item)
            if icon.id == self.layer.selected_id:
                self.hex_list.setCurrentItem(item)
        self.hex_list.blockSignals(False)
        if self.layer.selected_id is not None and all(i.id != self.layer.selected_id for i in icons):
            self.layer.select(None)  # the selected icon is not in the selected hex any more
        self._refresh_buttons()

    def _selected_icon(self):
        if self.layer.selected_id is None:
            return None
        return icon_by_id(self.world, self.layer.selected_id)

    def _refresh_buttons(self) -> None:
        icon = self._selected_icon()
        has = icon is not None
        for b in (self.edit_btn, self.hide_btn, self.delete_btn):
            b.setEnabled(has)
        for name in ("edit_action", "hide_action", "delete_action"):
            if hasattr(self, name):
                getattr(self, name).setEnabled(has)
        self.hide_btn.setText("Show" if has and icon.hidden else "Hide")
        if not has:
            self.icon_info.setText("")
            return
        w = self.world
        t = resolve_type(w, self.library, icon.type_id)
        lines = []
        owners = []
        for pid in icon.owners:
            info = player_info(w, pid)
            name, colour = info if info else (f"unknown ({pid})", "#888888")
            owners.append(f'<span style="color:{colour}">■</span> {_esc(name)}')
        lines.append("Owners: " + (", ".join(owners) if owners else "none"))
        bonus = icon.vision_bonus if icon.vision_bonus is not None else (t.vision_bonus if t else 0)
        if t and t.gives_vision:
            lines.append(f"Gives vision, bonus {bonus:+g}" + (" (own)" if icon.vision_bonus is not None else ""))
        if icon.notes.strip():
            lines.append("<i>" + _esc(icon.notes.strip()[:200]).replace("\n", "<br>") + "</i>")
        self.icon_info.setText("<br>".join(lines))

    # ---- events -----------------------------------------------------------------------
    def _on_palette_click(self, item) -> None:
        tid = item.data(Qt.UserRole)
        if tid == self.layer.placing:
            self.layer.set_placing(None, self.view)
        else:
            self._start_placing(tid)

    def _start_placing(self, tid: str) -> None:
        from hexmap.ui.map_view import Tool

        self.window.set_tool(Tool.SELECT)  # placing icons replaces any terrain tool
        self.layer.set_placing(tid, self.view)

    def _on_placing_changed(self, tid) -> None:
        self._refresh_palette()
        self._show_tool_buttons(placing=tid is not None)
        t = self.types().get(tid) if tid else None
        if t:
            owner = self.owner_combo.currentText() if self.owner_combo.currentData() else "no owner"
            self.place_hint.setText(
                f"Placing {t.name} ({owner}): click hexes. Double-click to place and open its settings. "
                "Click the type again or press Esc to stop."
            )
            self.window.statusBar().showMessage(f"Placing {t.name}. Esc to stop.")
        else:
            self.place_hint.setText("Pick a type, then click hexes to place it.")
            self.window.statusBar().clearMessage()
        self.stop_action.setEnabled(tid is not None)

    def _show_tool_buttons(self, placing: bool) -> None:
        """While placing icons no terrain tool is in use, so no tool button is shown as on."""
        group = getattr(self.window, "tool_group", None)
        if group is None:
            return
        if placing:
            group.setExclusive(False)
            for b in group.buttons():
                b.setChecked(False)
            group.setExclusive(True)
        else:
            self.window.tool_buttons[self.view.tool].setChecked(True)

    def _on_layer_selection(self, icon_id) -> None:
        for i in range(self.hex_list.count()):
            item = self.hex_list.item(i)
            if item.data(Qt.UserRole) == icon_id:
                self.hex_list.blockSignals(True)
                self.hex_list.setCurrentItem(item)
                self.hex_list.blockSignals(False)
                break
        else:
            self.hex_list.clearSelection()
        self._refresh_buttons()

    def _on_hex_list_current(self, item, _prev=None) -> None:
        self.layer.select(item.data(Qt.UserRole) if item else None, self.view)

    # ---- commands ---------------------------------------------------------------------
    def edit_icon(self, icon_id=None) -> None:
        icon = icon_by_id(self.world, icon_id) if icon_id is not None else self._selected_icon()
        if icon is None:
            return
        self.layer.select(icon.id, self.view)
        types = self.types()
        dlg = IconDialog(self.world, icon, types, self.images, self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        changes = dlg.changes()
        if not changes:
            return
        new_type = types.get(changes["type_id"]) if "type_id" in changes else None
        label = "Change icon type" if list(changes) == ["type_id"] else "Edit icon"
        self.window.do(EditIconAction(icon.id, label, icon_type=new_type, **changes))

    def random_placement(self) -> None:
        self.layer.set_placing(None, self.view)
        types = self.types()
        dlg = PlacementDialog(self.world, types, self.images, self.window.do, self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        self.place_by_rule(dlg.rule(), types)

    def place_by_rule(self, rule, types=None) -> int:
        """Place icons for a rule as one undo step. Returns how many were placed."""
        types = types or self.types()
        icon_type = types.get(rule.type_id)
        result = choose_hexes(self.world, rule)
        action = placement_action(self.world, rule, result.hexes, icon_type)
        name = icon_type.name if icon_type else rule.type_id
        if action is None:
            QMessageBox.information(self.window, "Random placement", f"No hex fits the rules, so no {name} was placed.")
            return 0
        self.window.do(action)
        placed = len(result.hexes)
        if result.short:
            QMessageBox.information(
                self.window, "Random placement",
                f"Only {placed} of {result.requested} × {name} could be placed: no more hexes fit the rules.",
            )
        self.window.statusBar().showMessage(f"Placed {placed} × {name} at random. Undo removes them all.", 6000)
        return placed

    def toggle_hidden(self) -> None:
        icon = self._selected_icon()
        if icon is not None:
            self.window.do(set_hidden(icon, not icon.hidden))

    def delete_icon(self) -> None:
        icon = self._selected_icon()
        if icon is not None:
            self.window.do(DeleteIconsAction([icon.id]))

    def import_type(self) -> None:
        dlg = IconTypeDialog(self.images, None, parent=self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        t = dlg.result_type()
        t.id = unique_type_id(t.name, set(self.types()))
        try:
            write_icon_type(user_icons_dir(), t)
        except OSError as exc:
            QMessageBox.warning(self.window, "Could not save icon", str(exc))
            return
        self.reload_library(quiet=True)
        self._start_placing(t.id)

    def edit_type(self) -> None:
        item = self.palette.currentItem()
        tid = item.data(Qt.UserRole) if item else None
        if tid is None and self._selected_icon() is not None:
            tid = self._selected_icon().type_id
        t = self.types().get(tid) if tid else None
        if t is None:
            QMessageBox.information(self.window, "Edit icon type", "Pick an icon type in the sidebar first.")
            return
        dlg = IconTypeDialog(self.images, t, in_world=t.id in self.world.icon_types, parent=self.window)
        if dlg.exec() != QDialog.Accepted:
            return
        new = dlg.result_type()
        if dlg.save_to_folder.isChecked():
            try:
                write_icon_type(user_icons_dir(), new.copy())
            except OSError as exc:
                QMessageBox.warning(self.window, "Could not save icon", str(exc))
            self.reload_library(quiet=True)
        if new != t:
            self.window.do(SetIconTypeAction(new))
        else:
            self.refresh()

    def open_folder(self) -> None:
        folder = user_icons_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def reload_library(self, quiet: bool = False) -> None:
        self.library, self.library_problems = load_library()
        self.refresh()
        if not quiet and self.library_problems:
            QMessageBox.warning(
                self.window, "Icons folder",
                "Some icon files could not be used:\n\n" + "\n".join(self.library_problems[:20]),
            )


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
