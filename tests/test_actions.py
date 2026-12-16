from hexmap.model.actions import (
    CompoundAction, History, ResizeAction, SetOrientationAction, SetRoundAction,
    SetTerrainAction, SetWrapAction,
)
from hexmap.model.geometry import Orientation
from hexmap.model.world import Icon, World, Wrap


def test_undo_redo_terrain():
    w = World(10, 10)
    h = History(w)
    h.push(SetTerrainAction([(1, 1), (2, 2)], "forest"))
    assert w.terrain_at(1, 1) == "forest"
    h.undo()
    assert w.terrain_at(1, 1) == "ocean"
    h.redo()
    assert w.terrain_at(2, 2) == "forest"


def test_orientation_switch_keeps_terrain_in_place():
    w = World(10, 10)
    h = History(w)
    h.push(SetTerrainAction([(3, 4)], "desert"))
    h.push(SetOrientationAction(Orientation.POINTY))
    assert w.orientation is Orientation.POINTY
    assert w.terrain_at(3, 4) == "desert"
    h.undo()
    assert w.orientation is Orientation.FLAT
    assert w.terrain_at(3, 4) == "desert"


def test_resize_undo_restores_terrain_and_icons():
    w = World(20, 20)
    w.set_terrain_at(19, 19, "forest")
    w.icons = [Icon(1, "town", 18, 18)]
    h = History(w)
    h.push(ResizeAction(10, 10))
    assert (w.width, w.height, w.icons) == (10, 10, [])
    h.undo()
    assert (w.width, w.height) == (20, 20)
    assert w.terrain_at(19, 19) == "forest"
    assert [i.id for i in w.icons] == [1]
    h.redo()
    assert w.width == 10


def test_compound_is_one_step():
    w = World(11, 10)
    h = History(w)
    h.push(CompoundAction("Wrap", [SetWrapAction(Wrap.HORIZONTAL), ResizeAction(12, 10)]))
    assert (w.wrap, w.width) == (Wrap.HORIZONTAL, 12)
    h.undo()
    assert (w.wrap, w.width) == (Wrap.OFF, 11)
    assert not h.can_undo()


def test_round_changes_are_undoable():
    w = World(10, 10)
    h = History(w)
    h.push(SetRoundAction(2))
    h.push(SetRoundAction(3))
    h.undo()
    assert w.round == 2


def test_history_holds_at_least_100_steps():
    w = World(10, 10)
    h = History(w, limit=5)
    for n in range(2, 160):
        h.push(SetRoundAction(n))
    undone = 0
    while h.undo():
        undone += 1
    assert undone >= 100


def test_new_action_clears_redo():
    w = World(10, 10)
    h = History(w)
    h.push(SetRoundAction(2))
    h.undo()
    h.push(SetRoundAction(5))
    assert not h.can_redo()


def test_dirty_tracking():
    w = World(10, 10)
    h = History(w)
    assert not h.is_dirty
    h.push(SetRoundAction(2))
    assert h.is_dirty
    h.mark_clean()
    assert not h.is_dirty
    h.undo()
    assert h.is_dirty
    h.redo()
    assert not h.is_dirty
    h.undo()
    h.push(SetRoundAction(4))  # the saved state can no longer be reached
    assert h.is_dirty


def test_listeners_hear_what_changed():
    w = World(10, 10)
    h = History(w)
    seen = []
    h.subscribe(lambda affects, action: seen.append(affects))
    h.push(SetRoundAction(2))
    h.push(SetTerrainAction([(0, 0)], "forest"))
    assert "round" in seen[0] and "map" not in seen[0]
    assert "map" in seen[1]
