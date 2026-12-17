"""Random icon placement by rules."""

import random

from hexmap.model.actions import History
from hexmap.model.geometry import cube_distance, offset_to_cube
from hexmap.model.placement import (
    AT_LEAST, WITHIN, DistanceRule, PlacementRule, SetPlacementRulesAction, choose_hexes, describe,
    placement_action,
)
from hexmap.model.storage import load_world, save_world
from hexmap.model.world import Icon, World, Wrap

SETTLEMENTS = ["hamlet", "village", "town", "city", "metropolis"]


def land_world() -> World:
    w = World(30, 20)
    w.grid = ["grassland"] * (w.width * w.height)
    return w


def dist(world, a, b) -> int:
    return cube_distance(offset_to_cube(*a, world.orientation), offset_to_cube(*b, world.orientation))


def run(world, rule, seed=1):
    result = choose_hexes(world, rule, random.Random(seed))
    action = placement_action(world, rule, result.hexes, None)
    if action:
        History(world).push(action)
    return result


def test_monsters_far_from_settlements():
    w = land_world()
    w.icons = [Icon(1, "town", 5, 5), Icon(2, "hamlet", 20, 10), Icon(3, "landmark", 25, 2)]
    rule = PlacementRule("monster", 10, distances=[DistanceRule(AT_LEAST, 5, SETTLEMENTS)])
    for seed in range(5):
        world = land_world()
        world.icons = list(w.icons)
        result = run(world, rule, seed)
        assert len(result.hexes) == 10 and not result.short
        monsters = [i for i in world.icons if i.type_id == "monster"]
        assert len(monsters) == 10
        assert len({(m.col, m.row) for m in monsters}) == 10
        for m in monsters:
            for s in (i for i in world.icons if i.type_id in SETTLEMENTS):
                assert dist(world, (m.col, m.row), (s.col, s.row)) >= 5


def test_demons_in_every_underworld_entrance():
    w = land_world()
    w.icons = [Icon(1, "underworld_entrance", 3, 3), Icon(2, "underworld_entrance", 10, 12), Icon(3, "town", 4, 4)]
    rule = PlacementRule("demon", None, required_icons=["underworld_entrance"])
    result = run(w, rule)
    assert sorted(result.hexes) == [(3, 3), (10, 12)]
    # running it again adds nothing: those hexes already have a demon
    assert run(w, rule).hexes == []


def test_terrain_rules():
    w = land_world()
    for c in range(w.width):
        w.set_terrain_at(c, 0, "mountain")
        w.set_terrain_at(c, 1, "forest")
        w.set_terrain_at(c, 2, "ocean")
    rule = PlacementRule("dragon", None, required_terrain=["mountain", "forest"], banned_terrain=["forest"])
    result = choose_hexes(w, rule, random.Random(0))
    assert sorted(result.hexes) == [(c, 0) for c in range(w.width)]
    rule = PlacementRule("beast", None, banned_terrain=["ocean", "mountain", "forest"])
    assert result.candidates == w.width
    assert len(choose_hexes(w, rule).hexes) == w.width * (w.height - 3)


def test_new_icons_count_for_their_own_distance_rule():
    w = land_world()
    rule = PlacementRule("monster", None, distances=[DistanceRule(AT_LEAST, 4, ["monster"])])
    result = run(w, rule, seed=3)
    assert len(result.hexes) > 5
    hexes = result.hexes
    for i, a in enumerate(hexes):
        for b in hexes[i + 1 :]:
            assert dist(w, a, b) >= 4


def test_within_distance():
    w = land_world()
    w.icons = [Icon(1, "city", 15, 10)]
    rule = PlacementRule("beast", None, distances=[DistanceRule(WITHIN, 2, ["city"])])
    result = choose_hexes(w, rule)
    assert len(result.hexes) == 19  # a radius-2 hexagon
    assert all(dist(w, h, (15, 10)) <= 2 for h in result.hexes)


def test_distance_wraps_around():
    w = land_world()
    w.wrap = Wrap.HORIZONTAL
    w.icons = [Icon(1, "town", 0, 10)]
    rule = PlacementRule("monster", None, distances=[DistanceRule(WITHIN, 1, ["town"])])
    hexes = choose_hexes(w, rule).hexes
    assert any(c == w.width - 1 for c, _ in hexes)


def test_too_few_hexes_places_what_fits():
    w = land_world()
    for c in range(3):
        w.set_terrain_at(c, 0, "desert")
    rule = PlacementRule("beast", 10, required_terrain=["desert"])
    result = run(w, rule)
    assert result.short and len(result.hexes) == 3 and result.candidates == 3


def test_one_undo_step_and_hidden_default():
    w = land_world()
    h = History(w)
    rule = PlacementRule("monster", 4, hidden=True)
    result = choose_hexes(w, rule, random.Random(2))
    action = placement_action(w, rule, result.hexes, None)
    h.push(action)
    assert len(w.icons) == 4 and all(i.hidden for i in w.icons)
    assert len({i.id for i in w.icons}) == 4
    assert h.undo_label() == "Randomly place 4 × monster"
    h.undo()
    assert w.icons == []


def test_saved_rules_round_trip(tmp_path):
    w = land_world()
    rule = PlacementRule(
        "monster", 10, name="Monsters wander in", banned_terrain=["ocean"],
        distances=[DistanceRule(AT_LEAST, 5, SETTLEMENTS)],
    )
    h = History(w)
    h.push(SetPlacementRulesAction([rule]))
    save_world(w, tmp_path / "w.hexworld")
    loaded = load_world(tmp_path / "w.hexworld")
    assert loaded.placement_rules == [rule]
    h.undo()
    assert w.placement_rules == []


def test_describe():
    rule = PlacementRule("monster", 10, distances=[DistanceRule(AT_LEAST, 5, ["town", "city"])])
    text = describe(rule, lambda t: t.capitalize(), lambda t: t)
    assert text == "10 × Monster, at least 5 hexes from Town or City"
