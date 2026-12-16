"""Offscreen tests of the players list, the vision view and Recalculate vision."""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QDialog, QMessageBox  # noqa: E402

from hexmap.model.players import EditPlayerAction, Player  # noqa: E402
from hexmap.model.world import Icon, World  # noqa: E402
from hexmap.ui import player_panel  # noqa: E402


@pytest.fixture
def window(window):
    w = World(20, 12)
    for c in range(20):
        w.set_terrain_at(c, 5, "grassland")
    window.set_world(w, None)
    return window


def add_player(window, monkeypatch, name, colour=None, vision=3, costs=None):
    def fake_exec(dlg):
        dlg.name_edit.setText(name)
        dlg.vision_spin.setValue(vision)
        if colour:
            dlg.set_colour(colour)
        for tid, v in (costs or {}).items():
            dlg.set_cost(tid, v)
        dlg.add_variable("gold", "10")
        dlg._accept()
        return dlg.result()

    monkeypatch.setattr(player_panel.PlayerDialog, "exec", fake_exec)
    window.players.add_player()


def test_add_players_and_refuse_duplicate_names(window, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]) or QMessageBox.Ok)
    add_player(window, monkeypatch, "Alice", "#ff0000", 4, {"grassland": 0.5})
    add_player(window, monkeypatch, "alice")
    assert [p.name for p in window.world.players] == ["Alice"]
    assert warnings and "unique" in warnings[0]
    p = window.world.players[0]
    assert (p.color, p.vision, p.terrain_costs, p.variables) == ("#FF0000", 4, {"grassland": 0.5}, {"gold": "10"})
    assert window.players.list.count() == 1
    assert [window.vision_combo.itemText(i) for i in range(window.vision_combo.count())] == ["All (GM view)", "Alice"]
    window.undo()
    assert window.world.players == [] and window.vision_combo.count() == 1


def test_vision_view_shows_only_what_the_player_sees(window, monkeypatch):
    w = window.world
    w.players = [Player("p1", "Alice", vision=2), Player("p2", "Bob", vision=2)]
    w.icons = [
        Icon(1, "town", 1, 5, owners=["p1"]),
        Icon(2, "beast", 3, 5, owners=["p2"]),  # in Alice's vision; beasts do not show owners
        Icon(3, "artifact", 2, 5, hidden=True),  # hidden: Alice has no scout
        Icon(4, "beast", 15, 5),  # far away
    ]
    window.players.recalculate()
    window.icons.refresh()
    window.players.refresh()
    window.players.set_viewer("p1")
    layer = window.icons.layer
    shown = {i.id for i in layer.displayed(w)}
    assert shown == {1, 2}
    assert layer.owners_of(w, w.icons[1]) == []  # Bob's name is not shown to Alice on a beast
    assert layer.owners_of(w, w.icons[0]) == ["p1"]
    window.map_view.grab()  # draws the fog at this zoom
    window.map_view.zoom_by(8)
    window.map_view.grab()  # and as vectors when zoomed in
    window.players.set_viewer(None)
    assert {i.id for i in layer.displayed(w)} == {1, 2, 3, 4}


def test_recalculate_vision_and_round_advance(window):
    w = window.world
    w.players = [Player("p1", "Alice", vision=1)]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"])]
    window.players.recalculate()
    assert (3, 5) in w.vision["p1"].hexes and (4, 5) not in w.vision["p1"].hexes
    assert window.players.vision_status.text().strip() == ""
    window.do(EditPlayerAction(Player("p1", "Alice", vision=2)))
    # changed, but vision waits for Recalculate or the next round, and says so
    assert "out of date" in window.players.vision_status.text()
    assert (4, 5) not in w.vision["p1"].hexes
    window.round_spin.setValue(2)
    assert (4, 5) in w.vision["p1"].hexes


def test_removing_an_owner_recalculates_that_vision(window):
    from hexmap.model.icon_actions import remove_owner

    w = window.world
    w.players = [Player("p1", "Alice", vision=2)]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"])]
    window.players.recalculate()
    assert (2, 5) in w.vision["p1"].hexes
    window.do(remove_owner(w.icons[0], "p1"))
    assert w.vision["p1"].hexes == set()


def test_delete_player_after_warning(window, monkeypatch):
    w = window.world
    w.players = [Player("p1", "Alice"), Player("p2", "Bob")]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1", "p2"])]
    window.players.refresh()
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Cancel)
    window.players.delete_player("p1")
    assert len(w.players) == 2
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Yes)
    window.players.set_viewer("p1")
    window.players.delete_player("p1")
    assert [p.name for p in w.players] == ["Bob"] and w.icons[0].owners == ["p2"]
    assert window.players.viewer is None  # the view goes back to the GM
    window.undo()
    assert w.icons[0].owners == ["p1", "p2"]


def test_players_survive_save_and_reopen(window, monkeypatch, tmp_path):
    add_player(window, monkeypatch, "Alice", "#00ff00", 5)
    path = tmp_path / "w.hexworld"
    assert window._write(path)
    assert window.open_path(path)
    assert [(p.name, p.color, p.vision) for p in window.world.players] == [("Alice", "#00FF00", 5)]
    assert "p1" in window.world.vision  # recalculated on open


def test_round_advance_records_memory_and_the_view_shows_it(window):
    from hexmap.model.icon_actions import MoveIconAction
    from hexmap.model.memory import RememberedIcon

    w = window.world
    w.players = [Player("p1", "Alice", vision=1)]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"]), Icon(2, "beast", 2, 5)]
    window.players.refresh()
    window.round_spin.setValue(1)  # records round 0, the setup
    assert 0 in w.memory["p1"]
    window.do(MoveIconAction(1, 15, 5))
    window.round_spin.setValue(2)
    window.players.set_viewer("p1")
    beast = [i for i in window.icons.layer.displayed(w) if i.id == 2]
    assert beast and isinstance(beast[0], RememberedIcon) and beast[0].faded
    assert window.players.hover_text((2, 5)) == "Grassland, seen round 0"
    assert window.players.hover_text((10, 1)) == "unknown"
    assert window.players.hover_text((15, 5)) is None  # in sight: the live map
    for zoom in (1, 8):
        window.map_view.zoom_by(zoom)
        window.map_view.grab()
    window.round_spin.setValue(0)  # back in time: nothing of round 1 or later
    assert window.players.current_view().past
    window.undo()  # back to round 2
    window.undo()  # undo advancing to round 2, which also takes back the memory of round 1
    assert w.round == 1 and 1 not in w.memory["p1"] and 0 in w.memory["p1"]
