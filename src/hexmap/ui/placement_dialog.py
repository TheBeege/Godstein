"""The Random placement dialog: set the rules for placing icons at random, see how many
hexes fit, save the rules for later rounds, and place."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QRadioButton, QSpinBox, QToolButton,
    QVBoxLayout, QWidget,
)

from hexmap.model.placement import (
    AT_LEAST, WITHIN, DistanceRule, PlacementRule, SetPlacementRulesAction, choose_hexes, describe,
)
from hexmap.ui.terrain_dialog import swatch

SETTLEMENT_IDS = ("hamlet", "village", "town", "city", "metropolis")
HIDDEN_CHOICES = (("Type's default", None), ("Visible", False), ("Hidden", True))


def _check_list(items, checked=(), icon=None) -> QListWidget:
    """A short list of check boxes. items: (id, name)."""
    lst = QListWidget()
    lst.setMaximumHeight(110)
    for item_id, name in items:
        it = QListWidgetItem(name)
        if icon:
            it.setIcon(icon(item_id))
        it.setData(Qt.UserRole, item_id)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if item_id in checked else Qt.Unchecked)
        lst.addItem(it)
    return lst


def _checked(lst: QListWidget) -> list[str]:
    return [lst.item(i).data(Qt.UserRole) for i in range(lst.count()) if lst.item(i).checkState() == Qt.Checked]


def _set_checked(lst: QListWidget, ids) -> None:
    ids = set(ids)
    for i in range(lst.count()):
        lst.item(i).setCheckState(Qt.Checked if lst.item(i).data(Qt.UserRole) in ids else Qt.Unchecked)


class TypePicker(QToolButton):
    """A button with a menu of icon types to tick; its text names the ticked ones."""

    def __init__(self, types: dict, images, on_change, parent=None) -> None:
        super().__init__(parent)
        self.types = types
        self.on_change = on_change
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        menu = QMenu(self)
        settlements = [t for t in SETTLEMENT_IDS if t in types]
        if settlements:
            menu.addAction("Settlements (hamlet to metropolis)", lambda: self.set_ids(settlements))
            menu.addSeparator()
        self.actions_by_id = {}
        for t in types.values():
            a = menu.addAction(images.qicon(t, 18, False), t.name)
            a.setCheckable(True)
            a.toggled.connect(self._changed)
            self.actions_by_id[t.id] = a
        self.setMenu(menu)
        self._changed()

    def ids(self) -> list[str]:
        return [tid for tid, a in self.actions_by_id.items() if a.isChecked()]

    def set_ids(self, ids) -> None:
        ids = set(ids)
        for tid, a in self.actions_by_id.items():
            a.blockSignals(True)
            a.setChecked(tid in ids)
            a.blockSignals(False)
        self._changed()

    def _changed(self, *_):
        names = [self.types[t].name for t in self.ids()]
        text = ", ".join(names) if names else "pick icon types…"
        self.setText(text if len(text) < 48 else text[:45] + "…")
        self.setToolTip(", ".join(names))
        self.on_change()


class DistanceRow(QWidget):
    def __init__(self, types, images, on_change, on_remove, rule: DistanceRule | None = None) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.mode = QComboBox()
        self.mode.addItem("At least", AT_LEAST)
        self.mode.addItem("Within", WITHIN)
        self.distance = QSpinBox()
        self.distance.setRange(0, 999)
        self.distance.setValue(5)
        self.distance.setSuffix(" hexes")
        self.picker = TypePicker(types, images, on_change)
        self.word = QLabel("from")
        remove = QPushButton("✕")
        remove.setToolTip("Remove this condition")
        remove.setFixedWidth(28)
        remove.clicked.connect(lambda: on_remove(self))
        for wdg in (self.mode, self.distance, self.word):
            lay.addWidget(wdg)
        lay.addWidget(self.picker, 1)
        lay.addWidget(remove)
        if rule:
            self.mode.setCurrentIndex(max(0, self.mode.findData(rule.mode)))
            self.distance.setValue(rule.distance)
            self.picker.set_ids(rule.type_ids)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.distance.valueChanged.connect(on_change)
        self._mode_changed()
        self.on_change = on_change

    def _mode_changed(self, *_):
        self.word.setText("from" if self.mode.currentData() == AT_LEAST else "of")
        if hasattr(self, "on_change"):
            self.on_change()

    def rule(self) -> DistanceRule:
        return DistanceRule(self.mode.currentData(), self.distance.value(), self.picker.ids())


class PlacementDialog(QDialog):
    """Returns the rule to place with rule() after exec() is Accepted. Saving and
    deleting saved rules go through `do` straight away, so undo covers them."""

    def __init__(self, world, types: dict, images, do, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Random placement")
        self.world = world
        self.types = types
        self.images = images
        self.do = do
        self.distance_rows: list[DistanceRow] = []
        self._loading = False
        lay = QVBoxLayout(self)

        saved_row = QHBoxLayout()
        saved_row.addWidget(QLabel("Saved rules"))
        self.saved_combo = QComboBox()
        self.saved_combo.currentIndexChanged.connect(self._load_saved)
        saved_row.addWidget(self.saved_combo, 1)
        self.save_btn = QPushButton("Save…")
        self.save_btn.setToolTip("Keep these rules in the world, to run them again in a later round")
        self.save_btn.clicked.connect(self.save_rule)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_rule)
        saved_row.addWidget(self.save_btn)
        saved_row.addWidget(self.delete_btn)
        lay.addLayout(saved_row)

        what = QGroupBox("What to place")
        form = QFormLayout(what)
        self.type_combo = QComboBox()
        for t in types.values():
            self.type_combo.addItem(images.qicon(t, 18, t.hidden_by_default), t.name, t.id)
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData("monster")))
        self.type_combo.currentIndexChanged.connect(self._update)
        form.addRow("Icon type", self.type_combo)
        count_row = QHBoxLayout()
        self.count_group = QButtonGroup(self)
        self.count_radio = QRadioButton("Number")
        self.all_radio = QRadioButton("Every hex that fits")
        self.count_group.addButton(self.count_radio)
        self.count_group.addButton(self.all_radio)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 9999)
        self.count_spin.setValue(10)
        self.count_radio.setChecked(True)
        self.count_radio.toggled.connect(self.count_spin.setEnabled)
        self.count_radio.toggled.connect(self._update)
        self.count_spin.valueChanged.connect(self._update)
        count_row.addWidget(self.count_radio)
        count_row.addWidget(self.count_spin)
        count_row.addWidget(self.all_radio)
        count_row.addStretch(1)
        form.addRow("How many", count_row)
        self.hidden_combo = QComboBox()
        for text, value in HIDDEN_CHOICES:
            self.hidden_combo.addItem(text, value)
        form.addRow("Placed icons are", self.hidden_combo)
        self.skip_same = QCheckBox("Skip hexes that already hold this icon type")
        self.skip_same.setChecked(True)
        self.skip_same.toggled.connect(self._update)
        form.addRow(self.skip_same)
        lay.addWidget(what)

        where = QGroupBox("Where it may go")
        wl = QVBoxLayout(where)
        terrain_items = [(t.id, t.name) for t in world.terrain_types.values()]
        terrain_icon = lambda tid: swatch(world.terrain_types[tid].color)  # noqa: E731
        lists = QHBoxLayout()
        self.required_terrain = _check_list(terrain_items, icon=terrain_icon)
        self.banned_terrain = _check_list(terrain_items, icon=terrain_icon)
        self.required_icons = _check_list(
            [(t.id, t.name) for t in types.values()], icon=lambda tid: images.qicon(types[tid], 18, False)
        )
        for title, lst, tip in (
            ("Required terrain", self.required_terrain, "The hex must be one of these. None ticked: any terrain."),
            ("Banned terrain", self.banned_terrain, "The hex must not be any of these."),
            ("Hex must hold", self.required_icons, "The hex must already hold one of these icons. "
                                                    "None ticked: no need."),
        ):
            col = QVBoxLayout()
            label = QLabel(title)
            label.setToolTip(tip)
            lst.setToolTip(tip)
            lst.itemChanged.connect(self._update)
            col.addWidget(label)
            col.addWidget(lst)
            lists.addLayout(col)
        wl.addLayout(lists)
        wl.addWidget(QLabel("Distance from icons already on the map (icons placed now count too)"))
        self.distance_box = QVBoxLayout()
        wl.addLayout(self.distance_box)
        add = QPushButton("Add distance condition")
        add.clicked.connect(lambda: self.add_distance())
        wl.addWidget(add, 0, Qt.AlignLeft)
        lay.addWidget(where)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.fit_label = QLabel()
        lay.addWidget(self.fit_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.place_btn = buttons.addButton("Place", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._refresh_saved()
        self._update()

    # ---- building the rule ---------------------------------------------------------
    def add_distance(self, rule: DistanceRule | None = None) -> DistanceRow:
        row = DistanceRow(self.types, self.images, self._update, self._remove_distance, rule)
        self.distance_rows.append(row)
        self.distance_box.addWidget(row)
        self._update()
        return row

    def _remove_distance(self, row: DistanceRow) -> None:
        self.distance_rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self._update()

    def rule(self) -> PlacementRule:
        return PlacementRule(
            type_id=self.type_combo.currentData(),
            count=self.count_spin.value() if self.count_radio.isChecked() else None,
            name=self.saved_combo.currentText() if self.saved_combo.currentData() is not None else "",
            required_terrain=_checked(self.required_terrain),
            banned_terrain=_checked(self.banned_terrain),
            required_icons=_checked(self.required_icons),
            distances=[r.rule() for r in self.distance_rows],
            skip_same_type=self.skip_same.isChecked(),
            hidden=self.hidden_combo.currentData(),
        )

    def set_rule(self, rule: PlacementRule) -> None:
        self._loading = True
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(rule.type_id)))
        if rule.count is None:
            self.all_radio.setChecked(True)
        else:
            self.count_radio.setChecked(True)
            self.count_spin.setValue(max(1, rule.count))
        self.hidden_combo.setCurrentIndex(max(0, self.hidden_combo.findData(rule.hidden)))
        self.skip_same.setChecked(rule.skip_same_type)
        _set_checked(self.required_terrain, rule.required_terrain)
        _set_checked(self.banned_terrain, rule.banned_terrain)
        _set_checked(self.required_icons, rule.required_icons)
        for row in list(self.distance_rows):
            self._remove_distance(row)
        for d in rule.distances:
            self.add_distance(d)
        self._loading = False
        self._update()

    def _update(self, *_) -> None:
        if self._loading or not hasattr(self, "fit_label"):
            return
        rule = self.rule()
        # How many hexes fit before anything is placed. Conditions on the type being
        # placed only thin out the hexes as icons go down, so they are left out here.
        result = choose_hexes(self.world, replace(rule, count=None, distances=[
            d for d in rule.distances if rule.type_id not in d.type_ids
        ]))
        fit = result.candidates
        self.summary.setText(describe(rule, self._type_name, self._terrain_name) + ".")
        if fit == 0:
            self.fit_label.setText("<b>No hex fits these rules.</b>")
        elif rule.count is not None and fit < rule.count:
            self.fit_label.setText(f"Only {fit} hexes fit these rules: at most {fit} can be placed.")
        else:
            self.fit_label.setText("1 hex fits these rules." if fit == 1 else f"{fit} hexes fit these rules.")
        self.place_btn.setEnabled(fit > 0)

    def _type_name(self, tid: str) -> str:
        t = self.types.get(tid)
        return t.name if t else tid

    def _terrain_name(self, tid: str) -> str:
        t = self.world.terrain_types.get(tid)
        return t.name if t else tid

    # ---- saved rules -----------------------------------------------------------------
    def _refresh_saved(self, select: str | None = None) -> None:
        self.saved_combo.blockSignals(True)
        self.saved_combo.clear()
        self.saved_combo.addItem("(new rules)", None)
        for n, r in enumerate(self.world.placement_rules):
            self.saved_combo.addItem(r.name or f"Rules {n + 1}", n)
            self.saved_combo.setItemData(n + 1, describe(r, self._type_name, self._terrain_name), Qt.ToolTipRole)
        idx = self.saved_combo.findText(select) if select else 0
        self.saved_combo.setCurrentIndex(max(0, idx))
        self.saved_combo.blockSignals(False)
        self.delete_btn.setEnabled(self.saved_combo.currentData() is not None)

    def _load_saved(self, *_) -> None:
        n = self.saved_combo.currentData()
        self.delete_btn.setEnabled(n is not None)
        if n is not None:
            self.set_rule(self.world.placement_rules[n])

    def save_rule(self) -> None:
        current = self.saved_combo.currentText() if self.saved_combo.currentData() is not None else ""
        default = current or f"{self._type_name(self.type_combo.currentData())} event"
        name, ok = QInputDialog.getText(self, "Save rules", "Name for these rules:", text=default)
        name = name.strip()
        if not ok or not name:
            return
        rule = self.rule()
        rule.name = name
        rules = [r for r in self.world.placement_rules if r.name != name]
        at = next((i for i, r in enumerate(self.world.placement_rules) if r.name == name), len(rules))
        rules.insert(at, rule)
        self.do(SetPlacementRulesAction(rules, "Save placement rules"))
        self._refresh_saved(select=name)

    def delete_rule(self) -> None:
        n = self.saved_combo.currentData()
        if n is None:
            return
        rules = [r for i, r in enumerate(self.world.placement_rules) if i != n]
        self.do(SetPlacementRulesAction(rules, "Delete placement rules"))
        self._refresh_saved()
