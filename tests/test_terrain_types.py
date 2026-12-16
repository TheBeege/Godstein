import pytest

from hexmap.model.players import Player
from hexmap.model.actions import (
    AddTerrainTypeAction, DeleteTerrainTypeAction, EditTerrainTypeAction, History,
)
from hexmap.model.storage import world_from_dict, world_to_dict
from hexmap.model.terrain import CORRUPTED_ID, TerrainType
from hexmap.model.world import World


def test_add_terrain_keeps_corrupted_last():
    w = World(10, 10)
    h = History(w)
    h.push(AddTerrainTypeAction(TerrainType("lava", "Lava", "#FF3300", None, 99)))
    assert list(w.terrain_types)[-2:] == ["lava", CORRUPTED_ID]
    h.undo()
    assert "lava" not in w.terrain_types


def test_edit_terrain_is_undoable_and_keeps_protection():
    w = World(10, 10)
    h = History(w)
    h.push(EditTerrainTypeAction(TerrainType(CORRUPTED_ID, "Blight", "#000000", None, 5)))
    assert w.terrain_types[CORRUPTED_ID].name == "Blight"
    assert w.terrain_types[CORRUPTED_ID].protected
    h.undo()
    assert w.terrain_types[CORRUPTED_ID].name == "Corrupted land"


def test_delete_terrain_turns_hexes_corrupted_and_removes_player_settings():
    w = World(10, 10)
    w.set_terrain_at(1, 1, "forest")
    w.set_terrain_at(2, 2, "forest")
    w.players = [Player("p1", "Alice", terrain_costs={"forest": 0.5, "hills": 3}), Player("p2", "Bob")]
    h = History(w)
    h.push(DeleteTerrainTypeAction("forest"))
    assert "forest" not in w.terrain_types
    assert w.terrain_at(1, 1) == w.terrain_at(2, 2) == CORRUPTED_ID
    assert w.players[0].terrain_costs == {"hills": 3}
    h.undo()
    assert w.terrain_at(1, 1) == "forest"
    assert list(w.terrain_types)[1] == "forest"  # back in its old place
    assert w.players[0].terrain_costs == {"forest": 0.5, "hills": 3}


def test_grassland_can_be_deleted_but_corrupted_cannot():
    w = World(10, 10)
    History(w).push(DeleteTerrainTypeAction("grassland"))
    with pytest.raises(ValueError):
        DeleteTerrainTypeAction(CORRUPTED_ID)


def test_custom_terrain_survives_save():
    w = World(10, 10)
    History(w).push(AddTerrainTypeAction(TerrainType("lava", "Lava", "#FF3300", "dots", 99)))
    w.set_terrain_at(3, 3, "lava")
    w2 = world_from_dict(world_to_dict(w))
    assert w2.terrain_types["lava"].name == "Lava" and w2.terrain_at(3, 3) == "lava"
