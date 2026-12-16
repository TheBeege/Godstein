"""Dialogs for new worlds, resizing and world settings."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget,
)

from hexmap.model.app_settings import AppDefaults
from hexmap.model.geometry import Orientation
from hexmap.model.world import MAX_SIZE, MIN_SIZE, WorldSettings, Wrap


def _size_spin(value: int) -> QSpinBox:
    s = QSpinBox()
    s.setRange(MIN_SIZE, MAX_SIZE)
    s.setValue(value)
    return s


def _buttons(dialog: QDialog) -> QDialogButtonBox:
    b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    b.accepted.connect(dialog.accept)
    b.rejected.connect(dialog.reject)
    return b


class NewWorldDialog(QDialog):
    def __init__(self, defaults: AppDefaults, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New world")
        form = QFormLayout()
        self.name_edit = QLineEdit("New world")
        self.name_edit.selectAll()
        form.addRow("World name", self.name_edit)
        self.width_spin = _size_spin(defaults.width)
        self.height_spin = _size_spin(defaults.height)
        self.orientation = QComboBox()
        for o in Orientation:
            self.orientation.addItem(o.label, o)
        self.orientation.setCurrentIndex(list(Orientation).index(defaults.orientation))
        self.wrap = QComboBox()
        for w in Wrap:
            self.wrap.addItem(w.label, w)
        self.wrap.setCurrentIndex(list(Wrap).index(defaults.wrap))
        form.addRow("Width (columns)", self.width_spin)
        form.addRow("Height (rows)", self.height_spin)
        form.addRow("Hex orientation", self.orientation)
        form.addRow("Wrap-around", self.wrap)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_buttons(self))

    def world_name(self) -> str:
        return self.name_edit.text().strip() or "New world"

    def values(self) -> tuple[int, int, Orientation, Wrap]:
        return (
            self.width_spin.value(), self.height_spin.value(),
            self.orientation.currentData(), self.wrap.currentData(),
        )


class ResizeDialog(QDialog):
    def __init__(self, width: int, height: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Resize map")
        form = QFormLayout()
        self.width_spin = _size_spin(width)
        self.height_spin = _size_spin(height)
        form.addRow("Width (columns)", self.width_spin)
        form.addRow("Height (rows)", self.height_spin)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_buttons(self))
        self.setToolTip("Columns and rows are added or removed on the right and bottom only.")

    def values(self) -> tuple[int, int]:
        return self.width_spin.value(), self.height_spin.value()


class WorldSettingsDialog(QDialog):
    def __init__(self, settings: WorldSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("World settings")
        form = QFormLayout()
        self.map_memory = QCheckBox()
        self.map_memory.setChecked(settings.map_memory)
        self.patterns = QCheckBox()
        self.patterns.setChecked(settings.patterns_enabled)
        self.vision_max = QSpinBox()
        self.vision_max.setRange(0, 99)
        self.vision_max.setValue(settings.vision_max)
        self.autosave_minutes = QSpinBox()
        self.autosave_minutes.setRange(1, 120)
        self.autosave_minutes.setValue(settings.autosave_minutes)
        self.autosave_keep = QSpinBox()
        self.autosave_keep.setRange(1, 50)
        self.autosave_keep.setValue(settings.autosave_keep)
        self.export_px = QSpinBox()
        self.export_px.setRange(8, 512)
        self.export_px.setValue(settings.export_px_per_hex)
        form.addRow("Map memory", self.map_memory)
        form.addRow("Draw terrain patterns", self.patterns)
        form.addRow("Maximum player vision", self.vision_max)
        form.addRow("Autosave every (minutes)", self.autosave_minutes)
        form.addRow("Autosave backups kept", self.autosave_keep)
        form.addRow("Export pixels per hex", self.export_px)
        self.export_format = QComboBox()
        self.export_format.addItem("PNG", "png")
        self.export_format.addItem("PDF", "pdf")
        self.export_format.addItem("JPEG", "jpg")
        self.export_format.setCurrentIndex(max(0, self.export_format.findData(settings.export_format)))
        form.addRow("Export format", self.export_format)
        self._export_folder = settings.export_folder
        self.save_default = QCheckBox("Save as default for new worlds")
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.save_default)
        lay.addWidget(_buttons(self))

    def values(self) -> WorldSettings:
        return WorldSettings(
            map_memory=self.map_memory.isChecked(),
            patterns_enabled=self.patterns.isChecked(),
            vision_max=self.vision_max.value(),
            autosave_minutes=self.autosave_minutes.value(),
            autosave_keep=self.autosave_keep.value(),
            export_px_per_hex=self.export_px.value(),
            export_format=self.export_format.currentData(),
            export_folder=self._export_folder,
        )
