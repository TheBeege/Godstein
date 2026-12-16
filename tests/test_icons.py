import json

import pytest

from hexmap.model.players import Player

from hexmap.model.actions import History, ResizeAction
from hexmap.model.icon_actions import (
    DeleteIconsAction, EditIconAction, MoveIconAction, PlaceIconAction, RemovePlayerOwnershipAction,
    SetIconTypeAction, add_owner, change_type, remove_owner, set_hidden,
)
from hexmap.model.icons import (
    IconType, effective_vision_bonus, embed_used_types, gives_vision, icon_by_id, icon_slots, icons_at,
    load_icon_folder, load_library, merged_types, next_icon_id, player_info, unique_type_id, write_icon_type,
)
from hexmap.model.storage import load_world, save_world
from hexmap.model.world import Icon, World

SPEC_TABLE = {
    # id: (name, shape, hidden by default, gives vision, shows owners)
    "hamlet": ("Hamlet", "square", False, True, True),
    "village": ("Village", "square", False, True, True),
    "town": ("Town", "square", False, True, True),
    "city": ("City", "square", False, True, True),
    "metropolis": ("Metropolis", "square", False, True, True),
    "fortress": ("Fortress", "square", False, True, True),
    "monster": ("Monster", "circle", False, False, False),
    "beast": ("Beast", "circle", False, False, False),
    "demon": ("Demon", "circle", False, False, False),
    "dragon": ("Dragon", "circle", False, False, False),
    "landmark": ("Landmark", "triangle", False, False, False),
    "underworld_entrance": ("Underworld entrance", "triangle", True, False, False),
    "enchant": ("Enchant", "triangle", False, False, False),
    "sacred_site": ("Sacred Site", "hexagon", True, False, True),
    "artifact": ("Artifact", "hexagon", True, False, True),
    "scout": ("Scout", "hexagon", True, True, True),
}


@pytest.fixture
def library(tmp_path):
    lib, problems = load_library(tmp_path / "no-custom-icons")
    assert problems == []
    return lib


def test_default_icon_types_match_spec(library):
    assert list(library) == list(SPEC_TABLE)
    for tid, (name, shape, hidden, vision, owners) in SPEC_TABLE.items():
        t = library[tid]
        assert (t.name, t.shape, t.hidden_by_default, t.gives_vision, t.show_owners) == (name, shape, hidden, vision, owners)
        assert t.vision_bonus == 0
        assert t.image_data and t.image_name.endswith(".svg")


def test_custom_icon_folder_overrides_and_adds(tmp_path):
    folder = tmp_path / "icons"
    folder.mkdir()
    (folder / "town.json").write_text(json.dumps({"name": "Big town", "shape": "square", "vision_bonus": 2}))
    (folder / "town.png").write_bytes(b"not really a png")
    (folder / "ruin.json").write_text(json.dumps({"name": "Ruin", "shape": "circle"}))  # no image
    (folder / "broken.json").write_text("{nope")
    lib, problems = load_library(folder)
    assert lib["town"].name == "Big town" and lib["town"].vision_bonus == 2
    assert lib["town"].image_name == "town.png"
    assert lib["ruin"].image_data is None  # drawn as an empty hexagon
    assert not lib["ruin"].gives_vision  # circles do not give vision by default
    assert any("broken.json" in p for p in problems)
    assert any("ruin.json" in p for p in problems)


def test_write_and_read_back_icon_type(tmp_path):
    t = IconType("tower", "Tower", "hexagon", hidden_by_default=True, vision_bonus=1.5,
                 image_name="whatever.svg", image_data=b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    write_icon_type(tmp_path, t)
    assert (tmp_path / "tower.svg").exists() and (tmp_path / "tower.json").exists()
    types, _ = load_icon_folder(tmp_path)
    back = types["tower"]
    assert (back.name, back.shape, back.hidden_by_default, back.vision_bonus) == ("Tower", "hexagon", True, 1.5)
    assert back.image_data == t.image_data


def test_unique_type_id():
    assert unique_type_id("Wizard Tower!", {"town"}) == "wizard_tower"
    assert unique_type_id("Town", {"town", "town_2"}) == "town_3"


def test_place_move_edit_delete_are_undoable(library):
    w = World(10, 10)
    h = History(w)
    town = library["town"]
    h.push(PlaceIconAction(Icon(next_icon_id(w), "town", 2, 3, name="Ashford"), town))
    assert [i.name for i in icons_at(w, 2, 3)] == ["Ashford"]
    assert "town" in w.icon_types  # the world keeps its own copy of the type
    h.push(MoveIconAction(1, 4, 4))
    assert icons_at(w, 2, 3) == [] and icons_at(w, 4, 4)[0].id == 1
    h.push(EditIconAction(1, name="Ashford Keep", notes="Walled"))
    h.push(set_hidden(icon_by_id(w, 1), True))
    assert icon_by_id(w, 1).hidden
    h.push(DeleteIconsAction([1]))
    assert w.icons == []
    h.undo()
    assert icon_by_id(w, 1).notes == "Walled"
    h.undo()
    assert not icon_by_id(w, 1).hidden
    h.undo()
    assert icon_by_id(w, 1).name == "Ashford"
    h.undo()
    assert (icon_by_id(w, 1).col, icon_by_id(w, 1).row) == (2, 3)
    h.undo()
    assert w.icons == [] and "town" not in w.icon_types
    while h.redo():
        pass
    assert w.icons == []


def test_change_type_keeps_everything_else(library):
    w = World(10, 10)
    h = History(w)
    h.push(PlaceIconAction(Icon(1, "village", 1, 1, name="Oak", notes="n", hidden=True, owners=["p1"], vision_bonus=2), library["village"]))
    h.push(change_type(icon_by_id(w, 1), library["city"]))
    i = icon_by_id(w, 1)
    assert (i.type_id, i.name, i.notes, i.hidden, i.owners, i.vision_bonus) == ("city", "Oak", "n", True, ["p1"], 2)
    assert "city" in w.icon_types
    h.undo()
    assert icon_by_id(w, 1).type_id == "village" and "city" not in w.icon_types


def test_owners_add_and_remove_including_last(library):
    w = World(10, 10)
    w.players = [Player("p1", "Alice", "#FF0000"), Player("p2", "Bob", "#0000FF")]
    h = History(w)
    h.push(PlaceIconAction(Icon(1, "town", 0, 0), library["town"]))
    icon = icon_by_id(w, 1)
    h.push(add_owner(icon, "p1"))
    h.push(add_owner(icon, "p2"))
    h.push(add_owner(icon, "p2"))  # adding twice does nothing
    assert icon.owners == ["p1", "p2"]
    h.push(remove_owner(icon, "p1"))
    h.push(remove_owner(icon, "p2"))  # the last owner can be removed
    assert icon.owners == []
    h.undo()
    assert icon.owners == ["p2"]
    assert player_info(w, "p2") == ("Bob", "#0000FF")
    assert player_info(w, "nobody") is None


def test_removing_a_player_removes_their_ownership_everywhere():
    w = World(10, 10)
    w.icons = [Icon(1, "town", 0, 0, owners=["p1", "p2"]), Icon(2, "city", 1, 1, owners=["p1"]), Icon(3, "city", 2, 2)]
    h = History(w)
    h.push(RemovePlayerOwnershipAction("p1"))
    assert [i.owners for i in w.icons] == [["p2"], [], []]
    h.undo()
    assert [i.owners for i in w.icons] == [["p1", "p2"], ["p1"], []]


def test_vision_bonus_and_gives_vision(library):
    w = World(10, 10)
    scout = Icon(1, "scout", 0, 0)
    beast = Icon(2, "beast", 0, 0)
    assert gives_vision(w, scout, library) and not gives_vision(w, beast, library)
    assert effective_vision_bonus(w, scout, library) == 0
    t = library["scout"].copy()
    t.vision_bonus = 3
    h = History(w)
    h.push(SetIconTypeAction(t))  # this world's scouts see further
    assert effective_vision_bonus(w, scout, library) == 3
    scout.vision_bonus = 5  # an individual icon can override its type
    assert effective_vision_bonus(w, scout, library) == 5
    h.undo()
    assert "scout" not in w.icon_types


def test_world_types_win_over_library(library):
    w = World(10, 10)
    mine = library["town"].copy()
    mine.name = "Burg"
    w.icon_types["town"] = mine
    w.icon_types["only_here"] = IconType("only_here", "Only here")
    types = merged_types(w, library)
    assert types["town"].name == "Burg" and "only_here" in types and "city" in types


def test_icon_types_are_saved_inside_the_world(tmp_path, library):
    w = World(10, 10)
    w.icons = [Icon(1, "town", 1, 1, owners=["p1"]), Icon(2, "custom", 2, 2)]
    w.icon_types["custom"] = IconType("custom", "Custom", "circle", image_name="c.png", image_data=b"\x89PNG fake")
    embed_used_types(w, library)  # adds town, keeps custom
    path = tmp_path / "w.hexworld"
    save_world(w, path)
    w2 = load_world(path)
    assert set(w2.icon_types) == {"town", "custom"}
    assert w2.icon_types["custom"].image_data == b"\x89PNG fake"
    assert w2.icon_types["town"].image_data == library["town"].image_data
    assert w2.icons == w.icons


def test_resize_undo_keeps_edited_icons(library):
    w = World(20, 20)
    h = History(w)
    h.push(PlaceIconAction(Icon(1, "town", 15, 15), library["town"]))
    h.push(EditIconAction(1, name="Edge"))
    h.push(ResizeAction(10, 10))
    assert w.icons == []
    h.undo()
    assert icon_by_id(w, 1).name == "Edge"


def test_move_off_map_is_refused():
    w = World(10, 10)
    w.icons = [Icon(1, "town", 0, 0)]
    with pytest.raises(ValueError):
        History(w).push(MoveIconAction(1, 10, 0))


@pytest.mark.parametrize("n", range(1, 13))
def test_icons_in_one_hex_never_overlap(n):
    cell, slots = icon_slots(n)
    assert len(slots) == n
    for i, (x1, y1) in enumerate(slots):
        for x2, y2 in slots[i + 1:]:
            assert max(abs(x1 - x2), abs(y1 - y2)) >= cell - 1e-9
        assert x1 * x1 + y1 * y1 < 0.9  # stays inside the hex
