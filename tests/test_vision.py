"""Vision rules (spec section 6), including every worked example."""

import pytest

from hexmap.model.actions import History
from hexmap.model.icons import load_library
from hexmap.model.players import (
    AddPlayerAction, DeletePlayerAction, DuplicateNameError, EditPlayerAction, Player,
)
from hexmap.model.storage import load_world, save_world
from hexmap.model.vision import (
    calculate_vision, icon_seen_by, owners_shown_to, player_vision, vision_area,
)
from hexmap.model.world import Icon, World, Wrap


@pytest.fixture(scope="module")
def lib():
    return load_library()[0]


def line_world(terrains, row=5):
    """All ocean except a line of hexes along one row, starting at column 1.
    In flat-side-up maps, (c, r) and (c + 1, r) are always neighbours."""
    w = World(20, 12)
    for c, t in enumerate(terrains, start=1):
        w.set_terrain_at(c, row, t)
    return w


def test_example_1_costs_are_paid_to_see_past(lib):
    # Icon on grassland, then grassland (1), hills (2), grassland, grassland.
    w = line_world(["grassland", "grassland", "hills", "grassland", "grassland"])
    alice = Player("p1", "Alice", vision=3)
    w.players = [alice]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"])]
    seen = player_vision(w, alice, lib).hexes
    assert {(2, 5), (3, 5), (4, 5)} <= seen  # first grassland, the hills, the second grassland
    assert (5, 5) not in seen  # nothing past the second grassland (1 + 2 = 3 spent)


def test_example_2_impassable_is_seen_but_not_past():
    w = line_world(["grassland", "ocean", "grassland"])
    w.set_terrain_at(3, 5, "grassland")
    p = Player("p1", "A", vision=2)
    seen = vision_area(w, p, (1, 5), 2)
    assert (2, 5) in seen  # the ocean hex next to the icon
    assert (3, 5) not in seen  # nothing past it


def test_example_3_half_cost_terrain(lib):
    w = line_world(["grassland"] * 8)
    p = Player("p1", "A", vision=2, terrain_costs={"grassland": 0.5})
    w.players = [p]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"])]
    seen = player_vision(w, p, lib).hexes
    assert {(2, 5), (3, 5), (4, 5), (5, 5)} <= seen  # sees past four grassland hexes
    assert (6, 5) in seen  # and into the fifth
    assert (7, 5) not in seen


def test_own_hex_is_free_even_on_impassable_terrain():
    w = line_world(["mountain", "grassland"])
    p = Player("p1", "A", vision=1)
    assert {(1, 5), (2, 5), (3, 5)} <= vision_area(w, p, (1, 5), 1)


def test_vision_goes_around_impassable_hexes_when_cheap_enough():
    w = World(10, 10)
    for c in range(10):
        for r in range(10):
            w.set_terrain_at(c, r, "grassland")
    w.set_terrain_at(4, 4, "mountain")
    p = Player("p1", "A", vision=3)
    seen = vision_area(w, p, (4, 6), 3)
    assert (4, 4) in seen  # the mountain itself
    assert (4, 3) in seen  # behind it, reached around the side for 3 instead of 2
    assert (4, 2) not in seen  # a straight path would have reached this
    w.set_terrain_at(4, 4, "grassland")
    assert (4, 2) in vision_area(w, p, (4, 6), 3)


def test_zero_vision_sees_only_neighbours_and_own_hex():
    w = line_world(["grassland"] * 4)
    p = Player("p1", "A", vision=0)
    seen = vision_area(w, p, (2, 5), 0)
    assert (1, 5) in seen and (3, 5) in seen and (4, 5) not in seen


def test_player_cost_override_and_impassable_override():
    w = line_world(["grassland"] * 5)
    p = Player("p1", "A", vision=5, terrain_costs={"grassland": 99})
    seen = vision_area(w, p, (1, 5), 5)
    assert (2, 5) in seen and (3, 5) not in seen


def test_vision_bonus_can_go_above_the_soft_cap(lib):
    w = line_world(["grassland"] * 19)
    p = Player("p1", "A", vision=15)
    w.players = [p]
    w.icons = [Icon(1, "fortress", 1, 5, owners=["p1"], vision_bonus=2)]
    assert (19, 5) in player_vision(w, p, lib).hexes  # 17 points of range: past 17 hexes, into the 18th
    w.icons[0].vision_bonus = None
    assert (19, 5) not in player_vision(w, p, lib).hexes


def test_type_bonus_applies_and_icon_overrides_it(lib):
    w = line_world(["grassland"] * 10)
    p = Player("p1", "A", vision=1)
    w.players = [p]
    t = lib["town"].copy()
    t.vision_bonus = 2
    w.icon_types["town"] = t
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"])]
    seen = player_vision(w, p, lib).hexes  # range 1 + 2
    assert (5, 5) in seen and (6, 5) not in seen
    w.icons[0].vision_bonus = 0
    seen = player_vision(w, p, lib).hexes  # range 1
    assert (3, 5) in seen and (4, 5) not in seen


def test_only_vision_giving_icons_give_vision_but_owned_hexes_are_always_seen(lib):
    w = line_world(["grassland"] * 6)
    p = Player("p1", "A", vision=5)
    w.players = [p]
    w.icons = [Icon(1, "dragon", 1, 5, owners=["p1"]), Icon(2, "artifact", 6, 1, owners=["p1"])]
    seen = player_vision(w, p, lib).hexes
    assert seen == {(1, 5), (6, 1)}


def test_terrain_under_an_icon_does_not_change_costs(lib):
    w = line_world(["grassland", "grassland", "grassland"])
    p = Player("p1", "A", vision=1)
    w.players = [p]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1"]), Icon(2, "landmark", 2, 5)]
    seen = player_vision(w, p, lib).hexes
    assert (3, 5) in seen and (4, 5) not in seen


def test_shared_icon_gives_vision_to_every_owner(lib):
    w = line_world(["grassland"] * 4)
    a, b = Player("p1", "A", vision=1), Player("p2", "B", vision=2)
    w.players = [a, b]
    w.icons = [Icon(1, "town", 1, 5, owners=["p1", "p2"])]
    calculate_vision(w, lib)
    assert (3, 5) in w.vision["p1"].hexes and (4, 5) not in w.vision["p1"].hexes
    assert (4, 5) in w.vision["p2"].hexes


def test_wrap_around_carries_vision_across_the_edge():
    w = World(20, 12, wrap=Wrap.HORIZONTAL)
    for c in range(20):
        w.set_terrain_at(c, 5, "grassland")
    p = Player("p1", "A", vision=2)
    seen = vision_area(w, p, (0, 5), 2)
    assert (19, 5) in seen and (18, 5) in seen
    w.wrap = Wrap.OFF
    assert (19, 5) not in vision_area(w, p, (0, 5), 2)


def test_who_sees_which_icons(lib):
    w = line_world(["grassland"] * 6)
    a = Player("p1", "A", vision=3)
    w.players = [a]
    w.icons = [
        Icon(1, "town", 1, 5, owners=["p1"]),
        Icon(2, "beast", 2, 5),  # visible, in vision
        Icon(3, "artifact", 3, 5, hidden=True),  # hidden, in vision, not revealed
        Icon(4, "beast", 10, 10),  # out of vision
        Icon(5, "artifact", 15, 1, hidden=True, owners=["p1"]),  # hidden but owned
    ]
    calculate_vision(w, lib)
    v = w.vision["p1"]
    seen = {i.id for i in w.icons if icon_seen_by(w, i, "p1", v)}
    assert seen == {1, 2, 5}


def test_scouts_reveal_hidden_icons_in_their_range(lib):
    w = line_world(["grassland"] * 8)
    a = Player("p1", "A", vision=2)
    w.players = [a]
    w.icons = [
        Icon(1, "scout", 1, 5, owners=["p1"], hidden=True),
        Icon(2, "underworld_entrance", 3, 5, hidden=True),
        Icon(3, "underworld_entrance", 6, 5, hidden=True),  # out of range
    ]
    calculate_vision(w, lib)
    v = w.vision["p1"]
    assert icon_seen_by(w, w.icons[1], "p1", v)
    assert not icon_seen_by(w, w.icons[2], "p1", v)


def test_owner_names_follow_show_owners(lib):
    w = World(10, 10)
    town = Icon(1, "town", 0, 0, owners=["p1", "p2"])
    beast = Icon(2, "beast", 0, 0, owners=["p1", "p2"])
    assert owners_shown_to(w, beast, None, lib) == ["p1", "p2"]  # the GM sees all
    assert owners_shown_to(w, town, "p2", lib) == ["p1", "p2"]
    assert owners_shown_to(w, beast, "p2", lib) == ["p2"]  # always their own name
    assert owners_shown_to(w, beast, "p3", lib) == []


def test_player_actions_and_unique_names():
    w = World(10, 10)
    h = History(w)
    h.push(AddPlayerAction(Player("p1", "Alice")))
    with pytest.raises(DuplicateNameError):
        h.push(AddPlayerAction(Player("p2", " alice ")))
    h.push(AddPlayerAction(Player("p2", "Bob")))
    with pytest.raises(DuplicateNameError):
        h.push(EditPlayerAction(Player("p2", "Alice")))
    h.push(EditPlayerAction(Player("p2", "Bobby", vision=7, variables={"gold": "12"})))
    assert w.players[1].name == "Bobby"
    h.undo()
    assert w.players[1].name == "Bob"


def test_deleting_a_player_removes_ownership_in_one_step(lib):
    w = World(10, 10)
    w.players = [Player("p1", "Alice"), Player("p2", "Bob")]
    w.icons = [Icon(1, "town", 0, 0, owners=["p1", "p2"]), Icon(2, "city", 1, 1, owners=["p1"])]
    calculate_vision(w, lib)
    h = History(w)
    h.push(DeletePlayerAction("p1"))
    assert [p.name for p in w.players] == ["Bob"]
    assert [i.owners for i in w.icons] == [["p2"], []]
    assert "p1" not in w.vision
    h.undo()
    assert [p.name for p in w.players] == ["Alice", "Bob"]
    assert [i.owners for i in w.icons] == [["p1", "p2"], ["p1"]]


def test_players_are_saved(tmp_path):
    w = World(10, 10)
    w.players = [Player("p1", "Alice", "#123456", 7, {"forest": 0.5}, {"gold": "3"})]
    path = tmp_path / "w.hexworld"
    save_world(w, path)
    assert load_world(path).players == w.players


def test_old_dict_players_still_load():
    from hexmap.model.players import players_from_list

    ps = players_from_list([{"name": "A", "terrain_costs": {"forest": "2"}}, {"id": "p1", "name": "B"}])
    assert [p.id for p in ps] == ["p1", "p2"] or len({p.id for p in ps}) == 2
    assert ps[0].terrain_costs == {"forest": 2.0}


def test_vision_blocking_icon_is_impassable_for_non_owners_only(lib):
    w = line_world(["grassland"] * 8)
    a, b = Player("p1", "Alice", vision=5), Player("p2", "Bob", vision=5)
    w.players = [a, b]
    w.icons = [
        Icon(1, "town", 1, 5, owners=["p1", "p2"]),
        Icon(2, "monster", 3, 5, owners=["p2"], blocks_vision=True),
    ]
    calculate_vision(w, lib)
    assert (3, 5) in w.vision["p1"].hexes  # Alice sees into the monster's hex...
    assert (4, 5) not in w.vision["p1"].hexes  # ...but not past it (ocean all around: no way round)
    assert (6, 5) in w.vision["p2"].hexes  # Bob owns the monster and sees past it
    w.icons[1].blocks_vision = None  # back to the type's setting, which is off
    calculate_vision(w, lib)
    assert (6, 5) in w.vision["p1"].hexes


def test_blocking_can_be_set_on_the_icon_type_and_vision_goes_around(lib):
    w = World(10, 10)
    for c in range(10):
        for r in range(10):
            w.set_terrain_at(c, r, "grassland")
    t = lib["monster"].copy()
    t.blocks_vision = True
    w.icon_types["monster"] = t
    p = Player("p1", "A", vision=3)
    w.players = [p]
    w.icons = [Icon(1, "town", 4, 6, owners=["p1"]), Icon(2, "monster", 4, 4, hidden=True)]
    seen = player_vision(w, p, lib).hexes
    assert (4, 4) in seen and (4, 3) in seen and (4, 2) not in seen  # like the mountain example
    w.icons.append(Icon(3, "scout", 4, 4, owners=["p1"]))
    assert (4, 2) in player_vision(w, p, lib).hexes  # own icon in that hex: vision starts there
