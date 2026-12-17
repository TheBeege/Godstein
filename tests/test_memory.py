"""Map memory and round history (spec section 8)."""

import pytest

from hexmap.model.actions import History, SetRoundAction, SetTerrainAction
from hexmap.model.icon_actions import DeleteIconsAction, MoveIconAction, remove_owner
from hexmap.model.icons import load_library
from hexmap.model.memory import (
    RememberedIcon, advance_round_action, knowledge, player_view, view_icons,
)
from hexmap.model.players import DeletePlayerAction, Player
from hexmap.model.storage import load_world, save_world
from hexmap.model.vision import calculate_vision
from hexmap.model.world import Icon, World


@pytest.fixture(scope="module")
def lib():
    return load_library()[0]


class Game:
    """A 20x12 grassland world with one player, vision 1, and a little helper to
    run rounds the way the app does: recalculate vision, then advance."""

    def __init__(self, lib):
        self.lib = lib
        self.w = World(20, 12)
        for c in range(20):
            for r in range(12):
                self.w.set_terrain_at(c, r, "grassland")
        self.w.players = [Player("p1", "Alice", vision=1)]
        self.h = History(self.w)

    def recalc(self):
        calculate_vision(self.w, self.lib)

    def next_round(self):
        self.recalc()
        self.h.push(advance_round_action(self.w, self.w.round + 1))
        self.recalc()

    def view(self):
        return player_view(self.w, "p1")


@pytest.fixture
def game(lib):
    return Game(lib)


def test_seen_hexes_are_remembered_with_their_terrain(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    game.next_round()  # round 0 recorded: Alice saw around (2, 5)
    game.h.push(MoveIconAction(1, 15, 5))
    game.h.push(SetTerrainAction([(3, 5)], "desert"))  # changed after she left
    game.next_round()
    v = game.view()
    assert (15, 5) in v.live and (3, 5) not in v.live
    m = v.remembered((3, 5))
    assert m is not None and m.terrain == "grassland" and m.round == 0
    assert v.remembered((15, 5)) is None  # in sight now
    assert v.known.get((10, 5)) is None  # never seen


def test_seeing_a_hex_again_replaces_its_memory(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"]), Icon(2, "beast", 3, 5)]
    game.next_round()
    assert [s["id"] for s in knowledge(w, "p1", 0)[(3, 5)].icons] == [2]
    game.h.push(DeleteIconsAction([2]))
    game.h.push(SetTerrainAction([(3, 5)], "forest"))
    game.next_round()
    k = knowledge(w, "p1", 1)[(3, 5)]
    assert (k.terrain, k.icons, k.round) == ("forest", [], 1)


def test_only_changes_are_stored_each_round(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    game.next_round()
    game.h.push(MoveIconAction(1, 15, 5))
    game.recalc()
    seen_in_round_1 = set(w.vision["p1"].hexes)
    game.next_round()
    assert set(w.memory["p1"][1]) == seen_in_round_1  # only what was seen that round
    assert len(seen_in_round_1) < 25 and all(abs(c - 15) <= 2 for c, _ in seen_in_round_1)


def test_hidden_icons_stay_remembered_until_a_scout_looks_again(game):
    w = game.w
    w.icons = [
        Icon(1, "town", 2, 5, owners=["p1"]),
        Icon(2, "scout", 3, 5, owners=["p1"], hidden=True),
        Icon(3, "underworld_entrance", 4, 5, hidden=True),
    ]
    game.next_round()
    assert any(s["id"] == 3 for s in knowledge(w, "p1", 0)[(4, 5)].icons)
    game.h.push(MoveIconAction(2, 15, 1))  # the scout leaves; the town still sees (4, 5), but no scout does
    game.next_round()
    assert any(s["id"] == 3 for s in knowledge(w, "p1", 1)[(4, 5)].icons)  # still remembered
    game.h.push(DeleteIconsAction([3]))
    game.next_round()
    assert any(s["id"] == 3 for s in knowledge(w, "p1", 2)[(4, 5)].icons)  # not seen gone: no scout
    game.h.push(MoveIconAction(2, 5, 5))  # the scout comes back
    game.next_round()
    assert knowledge(w, "p1", 3)[(4, 5)].icons == []


def test_losing_ownership_keeps_the_last_view(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"]), Icon(2, "artifact", 10, 10, owners=["p1"], hidden=True)]
    game.next_round()
    game.h.push(remove_owner(w.icons[1], "p1"))
    game.next_round()
    v = game.view()
    m = v.remembered((10, 10))
    assert m is not None and [s["id"] for s in m.icons] == [2]
    icons = view_icons(w, "p1", v)
    ghost = [i for i in icons if i.id == 2]
    assert ghost and isinstance(ghost[0], RememberedIcon) and ghost[0].faded


def test_lowering_the_round_shows_what_was_known_then(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    game.next_round()  # recorded round 0
    game.h.push(MoveIconAction(1, 8, 5))
    game.next_round()  # recorded round 1
    game.h.push(MoveIconAction(1, 14, 5))
    game.next_round()  # recorded round 2, now in round 3
    game.h.push(SetRoundAction(1))
    v = game.view()
    assert v.past
    assert (14, 5) not in v.known  # information from later rounds is never shown
    assert v.known[(8, 5)].round == 1 and v.remembered((8, 5)) is None  # in sight that round
    assert v.remembered((2, 5)).round == 0
    # advancing again from round 1 replaces the later memory
    game.h.push(MoveIconAction(1, 18, 5))
    game.next_round()
    assert sorted(w.memory["p1"]) == [0, 1]
    assert (18, 5) in w.memory["p1"][1] and (8, 5) not in w.memory["p1"][1]
    assert w.round == 2 and not game.view().past


def test_advance_is_one_undo_step_and_restores_memory(game):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    game.next_round()
    assert w.round == 1 and 0 in w.memory["p1"]
    game.h.undo()
    assert w.round == 0 and w.memory == {}
    game.h.redo()
    assert 0 in w.memory["p1"]


def test_memory_off_remembers_nothing(game):
    w = game.w
    w.settings.map_memory = False
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    game.next_round()
    game.h.push(MoveIconAction(1, 15, 5))
    game.next_round()
    assert w.memory == {}
    assert game.view().remembered((2, 5)) is None


def test_memory_is_saved_and_deleted_with_the_player(game, tmp_path):
    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"], name="Ashford")]
    game.next_round()
    path = tmp_path / "w.hexworld"
    save_world(w, path)
    w2 = load_world(path)
    assert w2.memory == w.memory
    game.h.push(DeletePlayerAction("p1"))
    assert w.memory == {}
    game.h.undo()
    assert 0 in w.memory["p1"]


def test_undoing_a_rewound_advance_restores_every_later_round(game):
    import copy

    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"])]
    w.players.append(Player("p2", "Bob", vision=1))
    for col in (8, 14):
        game.next_round()
        game.h.push(MoveIconAction(1, col, 5))
    game.next_round()  # rounds 0, 1 and 2 recorded, now in round 3
    game.h.push(SetRoundAction(1))
    before = copy.deepcopy(w.memory)
    game.h.push(MoveIconAction(1, 18, 5))
    game.next_round()  # replaces rounds 1 and 2
    assert sorted(w.memory["p1"]) == [0, 1]
    game.h.undo()  # the advance
    assert w.memory == before
    game.h.redo()
    assert sorted(w.memory["p1"]) == [0, 1] and (18, 5) in w.memory["p1"][1]


def test_new_icons_never_reuse_a_remembered_id(game):
    from hexmap.model.icons import next_icon_id

    w = game.w
    w.icons = [Icon(1, "town", 2, 5, owners=["p1"]), Icon(2, "monster", 3, 5)]
    game.next_round()  # Alice remembers the monster, id 2
    game.h.push(DeleteIconsAction([2]))
    assert next_icon_id(w) == 3
