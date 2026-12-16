"""Dialog for adding or editing a player."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from hexmap.model.players import COST_CHOICES, IMPASSABLE, VISION_MIN, Player, name_taken


def _cost_text(v: float) -> str:
    return f"{v:g} (impassable)" if v >= IMPASSABLE else f"{v:g}"


class PlayerDialog(QDialog):
    def __init__(self, world, player: Player, is_new: bool, parent=None) -> None:
        super().__init__(parent)
        self.world = world
        self.player = player.copy()
        self.setWindowTitle("Add player" if is_new else f"Edit player: {player.name}")
        form = QFormLayout()

        self.name_edit = QLineEdit(player.name)
        form.addRow("Name", self.name_edit)

        self.colour = QColor(player.color)
        self.colour_btn = QPushButton()
        self.colour_btn.clicked.connect(self._pick_colour)
        self._show_colour()
        form.addRow("Colour", self.colour_btn)

        self.vision_spin = QSpinBox()
        top = max(world.settings.vision_max, player.vision)
        self.vision_spin.setRange(VISION_MIN, top)
        self.vision_spin.setValue(player.vision)
        self.vision_spin.setToolTip(
            f"0 to {world.settings.vision_max} (change the maximum in World settings). "
            "Icon vision bonuses can take an icon's range higher."
        )
        form.addRow("Vision", self.vision_spin)

        costs_box = QGroupBox("Terrain vision costs")
        cf = QFormLayout(costs_box)
        self.cost_combos: dict[str, QComboBox] = {}
        for t in world.terrain_types.values():
            combo = QComboBox()
            combo.addItem(f"Default ({_cost_text(t.vision_cost)})", None)
            for v in COST_CHOICES:
                combo.addItem(_cost_text(v), float(v))
            current = player.terrain_costs.get(t.id)
            idx = combo.findData(float(current)) if current is not None else 0
            if idx < 0:  # a value from a file that is not in the list: keep it
                combo.addItem(_cost_text(current), float(current))
                idx = combo.count() - 1
            combo.setCurrentIndex(idx)
            cf.addRow(t.name, combo)
            self.cost_combos[t.id] = combo

        vars_box = QGroupBox("Variables")
        vl = QVBoxLayout(vars_box)
        self.var_table = QTableWidget(0, 2)
        self.var_table.setHorizontalHeaderLabels(["Name", "Value"])
        self.var_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.var_table.verticalHeader().hide()
        self.var_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.var_table.setMinimumHeight(110)
        for k, v in player.variables.items():
            self.add_variable(k, v)
        row = QHBoxLayout()
        add = QPushButton("Add variable")
        add.clicked.connect(lambda: self.add_variable("", ""))
        rem = QPushButton("Remove variable")
        rem.clicked.connect(self._remove_variable)
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        vl.addWidget(self.var_table)
        vl.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(costs_box)
        lay.addWidget(vars_box)
        lay.addWidget(buttons)

    def _show_colour(self) -> None:
        pm = QPixmap(40, 14)
        pm.fill(self.colour)
        self.colour_btn.setIcon(pm)
        self.colour_btn.setText(self.colour.name().upper())

    def _pick_colour(self) -> None:
        c = QColorDialog.getColor(self.colour, self, "Player colour")
        if c.isValid():
            self.set_colour(c.name())

    def set_colour(self, colour: str) -> None:
        self.colour = QColor(colour)
        self._show_colour()

    def add_variable(self, name: str, value: str) -> None:
        r = self.var_table.rowCount()
        self.var_table.insertRow(r)
        self.var_table.setItem(r, 0, QTableWidgetItem(name))
        self.var_table.setItem(r, 1, QTableWidgetItem(value))

    def _remove_variable(self) -> None:
        r = self.var_table.currentRow()
        if r >= 0:
            self.var_table.removeRow(r)

    def set_cost(self, terrain_id: str, value: float | None) -> None:
        combo = self.cost_combos[terrain_id]
        combo.setCurrentIndex(combo.findData(None if value is None else float(value)))

    def _accept(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Name needed", "Give the player a name.")
            return
        if name_taken(self.world, name, except_id=self.player.id):
            QMessageBox.warning(self, "Name in use", f"There is already a player called {name}. Player names must be unique.")
            return
        self.accept()

    def result_player(self) -> Player:
        p = self.player.copy()
        p.name = self.name_edit.text().strip()
        p.color = self.colour.name().upper()
        p.vision = self.vision_spin.value()
        p.terrain_costs = {tid: c.currentData() for tid, c in self.cost_combos.items() if c.currentData() is not None}
        variables = {}
        for r in range(self.var_table.rowCount()):
            k = (self.var_table.item(r, 0).text() if self.var_table.item(r, 0) else "").strip()
            if k:
                variables[k] = self.var_table.item(r, 1).text() if self.var_table.item(r, 1) else ""
        p.variables = variables
        return p
