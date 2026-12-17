"""Offscreen tests of the Random placement dialog and its menu command."""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox  # noqa: E402

from hexmap.model.placement import AT_LEAST, DistanceRule, PlacementRule  # noqa: E402
from hexmap.model.world import Icon, World  # noqa: E402
from hexmap.ui import icon_panel  # noqa: E402
from hexmap.ui.placement_dialog import PlacementDialog  # noqa: E402

SETTLEMENTS = ["hamlet", "village", "town", "city", "metropolis"]


@pytest.fixture
def window(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    w = World(20, 15)
    w.grid = ["grassland"] * (w.width * w.height)
    w.icons = [Icon(1, "town", 2, 2), Icon(2, "underworld_entrance", 15, 10)]
    window.set_world(w, None)
    return window


def dialog(window) -> PlacementDialog:
    c = window.icons
    return PlacementDialog(window.world, c.types(), c.images, window.do, window)


def tick(lst, ids):
    for i in range(lst.count()):
        if lst.item(i).data(Qt.UserRole) in ids:
            lst.item(i).setCheckState(Qt.Checked)


def test_dialog_builds_the_rule_and_counts_fitting_hexes(window):
    dlg = dialog(window)
    assert dlg.type_combo.currentData() == "monster"
    dlg.count_spin.setValue(7)
    tick(dlg.banned_terrain, ["ocean"])
    row = dlg.add_distance()
    row.picker.set_ids(SETTLEMENTS)
    row.distance.setValue(5)
    rule = dlg.rule()
    assert rule.count == 7 and rule.banned_terrain == ["ocean"]
    assert rule.distances == [DistanceRule(AT_LEAST, 5, SETTLEMENTS)]
    assert "hexes fit" in dlg.fit_label.text()
    assert dlg.place_btn.isEnabled()
    dlg.type_combo.setCurrentIndex(dlg.type_combo.findData("demon"))
    tick(dlg.required_icons, ["underworld_entrance"])
    dlg.all_radio.setChecked(True)
    assert dlg.rule().count is None
    assert dlg.fit_label.text() == "1 hex fits these rules."


def test_menu_command_places_icons_as_one_undo_step(window, monkeypatch):
    rule = PlacementRule("monster", 6, distances=[DistanceRule(AT_LEAST, 4, SETTLEMENTS)])
    monkeypatch.setattr(icon_panel.PlacementDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(icon_panel.PlacementDialog, "rule", lambda self: rule)
    window.icons.random_placement()
    monsters = [i for i in window.world.icons if i.type_id == "monster"]
    assert len(monsters) == 6
    assert "monster" in window.world.icon_types  # the world keeps a copy of the type
    assert window.history.undo_label() == "Randomly place 6 × Monster"
    window.undo()
    assert [i.type_id for i in window.world.icons] == ["town", "underworld_entrance"]


def test_save_load_and_delete_saved_rules(window, monkeypatch):
    dlg = dialog(window)
    dlg.count_spin.setValue(3)
    tick(dlg.required_terrain, ["grassland"])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Wandering monsters", True))
    dlg.save_rule()
    assert [r.name for r in window.world.placement_rules] == ["Wandering monsters"]
    assert dlg.saved_combo.currentText() == "Wandering monsters"
    dlg2 = dialog(window)
    dlg2.saved_combo.setCurrentIndex(1)
    assert dlg2.rule().count == 3 and dlg2.rule().required_terrain == ["grassland"]
    dlg2.delete_rule()
    assert window.world.placement_rules == []
    window.undo()
    assert len(window.world.placement_rules) == 1
