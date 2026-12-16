"""Edit terrain types: name, colour, pattern and default vision cost; add and delete."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from hexmap.model.actions import (
    Action, AddTerrainTypeAction, DeleteTerrainTypeAction, EditTerrainTypeAction,
)
from hexmap.model.patterns import available_patterns, import_pattern
from hexmap.model.terrain import TerrainType
from hexmap.model.world import World

IMPASSABLE = 99


def swatch(colour: str, size: int = 16) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor(colour))
    return QIcon(pm)


def new_terrain_id(world: World, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "terrain"
    tid, n = base, 2
    while tid in world.terrain_types:
        tid, n = f"{base}_{n}", n + 1
    return tid


class TerrainTypesDialog(QDialog):
    """Every change is pushed as an action straight away, so it can be undone."""

    def __init__(self, world: World, do: Callable[[Action], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.world = world
        self.do = do
        self.setWindowTitle("Terrain types")
        self.resize(620, 420)

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._load_current)

        self.name = QLineEdit()
        self.colour_btn = QPushButton()
        self.colour_btn.clicked.connect(self._pick_colour)
        self._colour = "#000000"
        self.pattern = QComboBox()
        self.cost = QDoubleSpinBox()
        self.cost.setRange(0, IMPASSABLE)
        self.cost.setSingleStep(0.5)
        self.cost.setDecimals(1)
        self.cost.setSuffix("")
        self.cost.setToolTip("99 means impassable: the hex can be seen, but not seen past.")
        self.protected_note = QLabel("Corrupted land is protected: it can be edited but not deleted.")
        self.protected_note.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Colour", self.colour_btn)
        form.addRow("Pattern", self.pattern)
        form.addRow("Default vision cost", self.cost)
        self.apply_btn = QPushButton("Apply changes")
        self.apply_btn.clicked.connect(self._apply)
        add_pattern = QPushButton("Add pattern file…")
        add_pattern.clicked.connect(self._add_pattern)

        right = QVBoxLayout()
        right.addLayout(form)
        right.addWidget(self.protected_note)
        right.addWidget(self.apply_btn)
        right.addWidget(add_pattern)
        right.addStretch(1)

        self.add_btn = QPushButton("Add terrain…")
        self.add_btn.clicked.connect(self._add)
        self.delete_btn = QPushButton("Delete…")
        self.delete_btn.clicked.connect(self._delete)
        left = QVBoxLayout()
        left.addWidget(self.list)
        row = QHBoxLayout()
        row.addWidget(self.add_btn)
        row.addWidget(self.delete_btn)
        left.addLayout(row)

        body = QHBoxLayout()
        body.addLayout(left, 1)
        body.addLayout(right, 1)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(body)
        lay.addWidget(close)
        self.refresh()

    # ---- helpers ----------------------------------------------------------------
    def current(self) -> TerrainType | None:
        item = self.list.currentItem()
        return self.world.terrain_types.get(item.data(Qt.UserRole)) if item else None

    def refresh(self, select: str | None = None) -> None:
        select = select or (self.current().id if self.current() else None)
        self.list.blockSignals(True)
        self.list.clear()
        for t in self.world.terrain_types.values():
            item = QListWidgetItem(swatch(t.color), t.name)
            item.setData(Qt.UserRole, t.id)
            self.list.addItem(item)
            if t.id == select:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self._load_current()

    def _fill_patterns(self, selected: str | None) -> None:
        self.pattern.clear()
        self.pattern.addItem("None (plain)", None)
        ids = sorted(set(available_patterns()) | set(self.world.pattern_images) | ({selected} if selected else set()))
        for pid in ids:
            self.pattern.addItem(pid.replace("_", " "), pid)
        self.pattern.setCurrentIndex(max(0, self.pattern.findData(selected)))

    def _set_colour(self, colour: str) -> None:
        self._colour = colour
        self.colour_btn.setIcon(swatch(colour))
        self.colour_btn.setText(colour.upper())

    def _load_current(self, *_):
        t = self.current()
        enabled = t is not None
        for w in (self.name, self.colour_btn, self.pattern, self.cost, self.apply_btn):
            w.setEnabled(enabled)
        if not t:
            return
        self.name.setText(t.name)
        self._set_colour(t.color)
        self._fill_patterns(t.pattern)
        self.cost.setValue(t.vision_cost)
        self.delete_btn.setEnabled(not t.protected)
        self.protected_note.setVisible(t.protected)

    def _name_taken(self, name: str, except_id: str | None = None) -> bool:
        return any(t.name.lower() == name.lower() and t.id != except_id for t in self.world.terrain_types.values())

    # ---- actions ------------------------------------------------------------------
    def _pick_colour(self) -> None:
        c = QColorDialog.getColor(QColor(self._colour), self, "Terrain colour")
        if c.isValid():
            self._set_colour(c.name())

    def _apply(self) -> None:
        t = self.current()
        if not t:
            return
        name = self.name.text().strip()
        if not name or self._name_taken(name, t.id):
            QMessageBox.warning(self, "Name", "Each terrain type needs a different, non-empty name.")
            return
        new = TerrainType(t.id, name, self._colour, self.pattern.currentData(), self.cost.value(), t.protected)
        if new != t:
            self.do(EditTerrainTypeAction(new))
        self.refresh(t.id)

    def _add(self) -> None:
        name, ok = QInputDialog.getText(self, "Add terrain", "Name of the new terrain type:")
        name = name.strip()
        if not ok or not name:
            return
        if self._name_taken(name):
            QMessageBox.warning(self, "Name", f"There is already a terrain called {name}.")
            return
        t = TerrainType(new_terrain_id(self.world, name), name, "#888888", None, 1)
        self.do(AddTerrainTypeAction(t))
        self.refresh(t.id)

    def _delete(self) -> None:
        t = self.current()
        if not t or t.protected:
            return
        count = self.world.grid.count(t.id)
        msg = (
            f"Delete the terrain type {t.name}?\n\n"
            f"{count} hex{'es' if count != 1 else ''} of {t.name} will become Corrupted land, "
            "and player settings for it are removed. You can undo this."
        )
        if QMessageBox.warning(self, "Delete terrain type", msg, QMessageBox.Yes | QMessageBox.Cancel) != QMessageBox.Yes:
            return
        self.do(DeleteTerrainTypeAction(t.id))
        self.refresh()

    def _add_pattern(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Add pattern file", "", "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not path:
            return
        try:
            pid = import_pattern(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not add pattern", str(exc))
            return
        self._fill_patterns(pid)
        QMessageBox.information(
            self, "Pattern added",
            f"Added the pattern {pid}. Choose it in the Pattern list and press Apply changes to use it.\n\n"
            "Patterns work best as small square images with marks on a transparent background; "
            "the app tints the marks to match the terrain colour.",
        )
