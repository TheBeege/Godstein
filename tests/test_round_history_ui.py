"""Offscreen tests of the Round history panel."""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from hexmap.model.actions import SetTerrainAction  # noqa: E402
from hexmap.model.placement import PlacementRule, placement_action  # noqa: E402
from hexmap.model.world import Icon, World  # noqa: E402


@pytest.fixture
def window(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    w = World(20, 15)
    w.grid = ["grassland"] * (w.width * w.height)
    w.icons = [Icon(1, "town", 2, 2)]
    window.set_world(w, None)
    return window


def next_round(window):
    window.round_spin.setValue(window.world.round + 1)


def rows(window):
    t = window.rounds.rounds_tree
    return [[t.topLevelItem(i).text(c) for c in range(5)] for i in range(t.topLevelItemCount())]


def test_panel_lists_rounds_with_their_changes(window):
    next_round(window)  # round 0 ends
    window.do(SetTerrainAction([(1, 1), (2, 1)], "forest"))
    window.do(placement_action(window.world, PlacementRule("monster", 1), [(5, 5)], None))
    next_round(window)  # round 1 ends
    window.do(SetTerrainAction([(3, 3)], "desert"))
    window.rounds.show()
    window.rounds._refresh_now()
    assert rows(window) == [
        ["Round 0 (setup)", "–", "", "", ""],
        ["Round 1", "2", "1", "", ""],
        ["Now (round 2)", "1", "", "", ""],
    ]
    # the newest row is selected and compared with the round before
    assert window.rounds.from_combo.currentData() == 1
    tree = window.rounds.changes_tree
    assert tree.topLevelItem(0).text(0) == "Terrain changed in 1 hex"
    # selecting round 1 compares it with round 0
    window.rounds.rounds_tree.setCurrentItem(window.rounds.rounds_tree.topLevelItem(1))
    texts = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert texts == ["Terrain changed in 2 hexes", "Icons added: 1"]
    window.rounds.highlight_check.setChecked(True)
    assert set(window.rounds.overlay.hexes) == {(1, 1), (2, 1), (5, 5)}
    window.map_view.repaint()  # the overlay paints without errors
    # clicking a change goes to its hex
    icon_item = tree.topLevelItem(1).child(0)
    window.rounds._on_change_clicked(icon_item)
    assert window.map_view.selected == (5, 5)


def test_go_back_to_an_earlier_round_and_undo(window):
    next_round(window)
    window.do(SetTerrainAction([(1, 1)], "forest"))
    next_round(window)
    window.do(SetTerrainAction([(2, 2)], "forest"))
    assert window.rounds.rewind(0)
    w = window.world
    assert w.round == 1 and w.terrain_at(1, 1) == "grassland" and w.terrain_at(2, 2) == "grassland"
    assert window.round_spin.value() == 1
    assert window.history.undo_label() == "Go back to the end of round 0"
    window.undo()
    assert w.round == 2 and w.terrain_at(1, 1) == "forest" and w.terrain_at(2, 2) == "forest"


def test_take_back_a_placement_run_from_an_earlier_round(window):
    window.do(placement_action(window.world, PlacementRule("monster", 3), [(5, 5), (6, 6), (7, 7)], None))
    next_round(window)
    next_round(window)
    window.rounds.show()
    window.rounds._refresh_now()
    runs = window.rounds.runs_tree
    assert runs.topLevelItem(0).text(2) == "3 of 3"
    runs.setCurrentItem(runs.topLevelItem(0))
    assert window.rounds.take_back_btn.isEnabled()
    window.rounds.take_back_selected()
    assert [i.id for i in window.world.icons] == [1]
    window.rounds._refresh_now()
    assert runs.topLevelItem(0).text(2) == "0 of 3"
    assert not window.rounds.take_back_btn.isEnabled()
    window.undo()
    assert len(window.world.icons) == 4


def test_end_round_records_a_snapshot(window, tmp_path, monkeypatch):
    window.world.settings.export_folder = str(tmp_path)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(window, "autosave_if_due", lambda force=False: None)
    window.exports.end_round()
    assert sorted(window.world.snapshots) == [0] and window.world.round == 1
    window.undo()
    assert window.world.snapshots == {} and window.world.round == 0
