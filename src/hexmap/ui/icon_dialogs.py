"""Dialogs for editing a placed icon and for adding or editing an icon type."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from hexmap.model.icons import IMAGE_EXTENSIONS, SHAPES, IconType, player_choices
from hexmap.ui.icon_images import IconImages, decode_image

IMAGE_FILTER = "Images (" + " ".join(f"*{e}" for e in IMAGE_EXTENSIONS) + ");;All files (*)"


class IconDialog(QDialog):
    """Edit one placed icon: type, name, notes, hidden, vision bonus and owners."""

    def __init__(self, world, icon, types: dict[str, IconType], images: IconImages, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit icon")
        self.icon = icon
        self.types = types
        form = QFormLayout()

        self.type_combo = QComboBox()
        for t in types.values():
            self.type_combo.addItem(images.qicon(t, 20), t.name, t.id)
        if icon.type_id not in types:
            self.type_combo.addItem(images.qicon(None, 20), f"Missing type ({icon.type_id})", icon.type_id)
        self.type_combo.setCurrentIndex(self.type_combo.findData(icon.type_id))
        form.addRow("Type", self.type_combo)

        self.name_edit = QLineEdit(icon.name)
        self.name_edit.setPlaceholderText("(no name)")
        form.addRow("Name", self.name_edit)

        self.notes_edit = QPlainTextEdit(icon.notes)
        self.notes_edit.setTabChangesFocus(True)
        self.notes_edit.setMinimumHeight(80)
        form.addRow("Notes", self.notes_edit)

        self.hidden_check = QCheckBox("Hidden (drawn in purple; players only see it if they own it or a scout finds it)")
        self.hidden_check.setChecked(icon.hidden)
        form.addRow("", self.hidden_check)

        bonus_row = QHBoxLayout()
        self.bonus_override = QCheckBox("Override")
        self.bonus_spin = QDoubleSpinBox()
        self.bonus_spin.setRange(-99, 99)
        self.bonus_spin.setSingleStep(0.5)
        self.bonus_spin.setDecimals(1)
        self.bonus_type_label = QLabel()
        bonus_row.addWidget(self.bonus_override)
        bonus_row.addWidget(self.bonus_spin)
        bonus_row.addWidget(self.bonus_type_label, 1)
        self.bonus_override.toggled.connect(self.bonus_spin.setEnabled)
        self.type_combo.currentIndexChanged.connect(self._update_type_bonus)
        self.bonus_override.setChecked(icon.vision_bonus is not None)
        self.bonus_spin.setEnabled(icon.vision_bonus is not None)
        self._update_type_bonus()
        if icon.vision_bonus is not None:
            self.bonus_spin.setValue(icon.vision_bonus)
        form.addRow("Vision bonus", bonus_row)

        self.block_combo = QComboBox()
        self.block_combo.addItem("", None)  # text set by _update_type_bonus
        self.block_combo.addItem("Yes: non-owners cannot see past it", True)
        self.block_combo.addItem("No", False)
        self.block_combo.setCurrentIndex(self.block_combo.findData(icon.blocks_vision))
        self.type_combo.currentIndexChanged.connect(self._update_block_default)
        self._update_block_default()
        form.addRow("Blocks vision", self.block_combo)

        self.owner_list = QListWidget()
        self.owner_list.setMaximumHeight(130)
        known = set()
        for pid, name, colour in player_choices(world):
            known.add(pid)
            self._add_owner_item(pid, name, colour, pid in icon.owners)
        for pid in icon.owners:  # owners whose player no longer exists can still be removed
            if pid not in known:
                self._add_owner_item(pid, f"Unknown player ({pid})", "#999999", True)
        owners_box = QVBoxLayout()
        owners_box.addWidget(self.owner_list)
        if self.owner_list.count() == 0:
            note = QLabel("No players yet. Once players are added, tick them here to make them owners.")
            note.setWordWrap(True)
            owners_box.addWidget(note)
            self.owner_list.hide()
        owners_widget = QWidget()
        owners_widget.setLayout(owners_box)
        owners_box.setContentsMargins(0, 0, 0, 0)
        form.addRow("Owners", owners_widget)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)
        self.resize(460, 480)

    def _add_owner_item(self, pid: str, name: str, colour: str, checked: bool) -> None:
        pm = QPixmap(12, 12)
        pm.fill(QColor(colour))
        item = QListWidgetItem(name)
        item.setIcon(pm)
        item.setData(Qt.UserRole, pid)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.owner_list.addItem(item)

    def _update_type_bonus(self) -> None:
        t = self.types.get(self.type_combo.currentData())
        bonus = t.vision_bonus if t else 0
        self.bonus_type_label.setText(f"type default: {bonus:g}")
        if not self.bonus_override.isChecked():
            self.bonus_spin.setValue(bonus)

    def _update_block_default(self) -> None:
        t = self.types.get(self.type_combo.currentData())
        self.block_combo.setItemText(0, f"Type default ({'yes' if t and t.blocks_vision else 'no'})")

    def changes(self) -> dict:
        """The fields that differ from the icon, ready for EditIconAction."""
        owners = [
            self.owner_list.item(i).data(Qt.UserRole)
            for i in range(self.owner_list.count())
            if self.owner_list.item(i).checkState() == Qt.Checked
        ]
        new = {
            "type_id": self.type_combo.currentData(),
            "name": self.name_edit.text().strip(),
            "notes": self.notes_edit.toPlainText(),
            "hidden": self.hidden_check.isChecked(),
            "owners": owners,
            "vision_bonus": self.bonus_spin.value() if self.bonus_override.isChecked() else None,
            "blocks_vision": self.block_combo.currentData(),
        }
        return {k: v for k, v in new.items() if getattr(self.icon, k) != v}


class IconTypeDialog(QDialog):
    """Add a new icon type from an image file, or edit an existing type's settings."""

    def __init__(self, images: IconImages, icon_type: IconType | None = None, in_world: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.images = images
        self.is_new = icon_type is None
        self.setWindowTitle("Add icon type" if self.is_new else f"Edit icon type: {icon_type.name}")
        self.icon_type = icon_type.copy() if icon_type else IconType("", "", order=2000)
        t = self.icon_type
        form = QFormLayout()

        img_row = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(56, 56)
        self.preview.setAlignment(Qt.AlignCenter)
        choose = QPushButton("Choose image…" if self.is_new else "Replace image…")
        choose.clicked.connect(self._choose_image)
        img_row.addWidget(self.preview)
        img_row.addWidget(choose)
        img_row.addStretch(1)
        form.addRow("Image", img_row)

        self.name_edit = QLineEdit(t.name)
        form.addRow("Name", self.name_edit)
        self.shape_combo = QComboBox()
        for s in SHAPES:
            self.shape_combo.addItem(s.capitalize(), s)
        self.shape_combo.setCurrentIndex(max(0, self.shape_combo.findData(t.shape)))
        form.addRow("Shape group", self.shape_combo)
        self.hidden_check = QCheckBox("Hidden by default")
        self.hidden_check.setChecked(t.hidden_by_default)
        self.hidden_check.toggled.connect(self._update_preview)
        self.vision_check = QCheckBox("Gives vision")
        self.vision_check.setChecked(t.gives_vision)
        self.owners_check = QCheckBox("Show owners on player exports")
        self.owners_check.setChecked(t.show_owners)
        self.reveals_check = QCheckBox("Reveals hidden icons in its range (like a Scout)")
        self.reveals_check.setChecked(t.reveals_hidden)
        self.blocks_check = QCheckBox("Blocks vision for players who do not own it")
        self.blocks_check.setChecked(t.blocks_vision)
        for c in (self.hidden_check, self.vision_check, self.owners_check, self.reveals_check, self.blocks_check):
            form.addRow("", c)
        if self.is_new:
            # New types follow the spec's defaults for their shape until the GM changes them.
            self.shape_combo.currentIndexChanged.connect(self._shape_defaults)
            self._shape_defaults()
        self.bonus_spin = QDoubleSpinBox()
        self.bonus_spin.setRange(-99, 99)
        self.bonus_spin.setSingleStep(0.5)
        self.bonus_spin.setDecimals(1)
        self.bonus_spin.setValue(t.vision_bonus)
        form.addRow("Vision bonus", self.bonus_spin)

        self.save_to_folder = QCheckBox(
            "Save to my icons folder (all worlds)" if not self.is_new else "Saved to your icons folder, for every world"
        )
        if self.is_new:
            self.save_to_folder.setChecked(True)
            self.save_to_folder.setEnabled(False)
        else:
            self.save_to_folder.setChecked(not in_world)
        form.addRow("", self.save_to_folder)
        if not self.is_new:
            note = QLabel("Changes apply to this world. Tick the box to use them in new worlds too.")
            note.setWordWrap(True)
            form.addRow("", note)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.buttons)
        self._update_preview()

    def _shape_defaults(self) -> None:
        sq_hex = self.shape_combo.currentData() in ("square", "hexagon")
        self.vision_check.setChecked(sq_hex)
        self.owners_check.setChecked(sq_hex)

    def _update_preview(self) -> None:
        self.preview.setPixmap(QPixmap.fromImage(self.images.image(self.icon_type, 48, self.hidden_check.isChecked())))

    def load_image_file(self, path: Path) -> bool:
        try:
            data = path.read_bytes()
        except OSError as exc:
            QMessageBox.warning(self, "Could not read image", str(exc))
            return False
        if decode_image(data, path.name) is None:
            QMessageBox.warning(self, "Not an image", f"{path.name} is not an image this app can read.")
            return False
        self.icon_type.image_data = data
        self.icon_type.image_name = path.name
        if not self.name_edit.text().strip():
            self.name_edit.setText(path.stem.replace("_", " ").replace("-", " ").capitalize())
        self._update_preview()
        return True

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose icon image", "", IMAGE_FILTER)
        if path:
            self.load_image_file(Path(path))

    def _accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Name needed", "Give the icon type a name.")
            return
        if self.is_new and not self.icon_type.image_data:
            QMessageBox.warning(self, "Image needed", "Choose an image file for the icon.")
            return
        self.accept()

    def result_type(self) -> IconType:
        t = self.icon_type.copy()
        t.name = self.name_edit.text().strip()
        t.shape = self.shape_combo.currentData()
        t.hidden_by_default = self.hidden_check.isChecked()
        t.gives_vision = self.vision_check.isChecked()
        t.show_owners = self.owners_check.isChecked()
        t.vision_bonus = self.bonus_spin.value()
        t.reveals_hidden = self.reveals_check.isChecked()
        t.blocks_vision = self.blocks_check.isChecked()
        return t
