import pytest

from hexmap.model.geometry import Orientation
from hexmap.model.terrain import CORRUPTED_ID, OCEAN_ID, default_terrain_types
from hexmap.model.world import Icon, World, Wrap


def test_new_world_defaults():
    w = World()
    assert (w.width, w.height) == (100, 75)
    assert w.orientation is Orientation.FLAT
    assert w.wrap is Wrap.OFF
    assert w.round == 0  # round 0 is the setup round
    assert set(w.grid) == {OCEAN_ID}
    assert w.settings.map_memory is True


def test_default_terrain_types_match_spec():
    t = default_terrain_types()
    assert [x.name for x in t.values()] == [
        "Grassland", "Forest", "Hills", "Swamp", "Desert", "Badlands", "Tundra",
        "Mountain", "Glacier", "Ocean", "Corrupted land",
    ]
    assert t["grassland"].color == "#9CCF6A" and t["grassland"].vision_cost == 1
    assert t["ocean"].vision_cost == 99
    assert t[CORRUPTED_ID].protected and not t["grassland"].protected


@pytest.mark.parametrize("size", [(9, 20), (20, 9), (301, 20), (20, 301)])
def test_size_limits(size):
    with pytest.raises(ValueError):
        World(*size)


def test_largest_and_smallest_worlds():
    World(10, 10)
    World(300, 300)


def test_missing_terrain_shows_as_corrupted():
    w = World(10, 10)
    w.set_terrain_at(2, 3, "no-such-terrain")
    assert w.terrain_type_at(2, 3).id == CORRUPTED_ID


def test_resize_keeps_existing_coordinates():
    w = World(10, 12)
    w.set_terrain_at(9, 11, "forest")
    w.set_terrain_at(4, 5, "hills")
    w.resize(15, 20)
    assert w.terrain_at(9, 11) == "forest"
    assert w.terrain_at(4, 5) == "hills"
    assert w.terrain_at(14, 19) == OCEAN_ID
    assert len(w.grid) == 15 * 20
    w.resize(10, 10)
    assert w.terrain_at(4, 5) == "hills"
    assert len(w.grid) == 100


def test_shrinking_deletes_icons_outside():
    w = World(20, 20)
    w.icons = [Icon(1, "town", 3, 3), Icon(2, "town", 15, 3), Icon(3, "town", 3, 18)]
    assert [i.id for i in w.icons_outside(12, 12)] == [2, 3]
    w.resize(12, 12)
    assert [i.id for i in w.icons] == [1]
