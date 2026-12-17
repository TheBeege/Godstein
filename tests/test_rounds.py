"""Round history: snapshots of each round's map, placement runs, going back, comparing."""

from hexmap.model.actions import History, ResizeAction, SetRoundAction, SetTerrainAction
from hexmap.model.icon_actions import DeleteIconsAction, EditIconAction, PlaceIconAction
from hexmap.model.icons import next_icon_id
from hexmap.model.memory import advance_round_action
from hexmap.model.placement import PlacementRule, placement_action
from hexmap.model.players import Player
from hexmap.model.rounds import MapSnapshot, RewindAction, compare, previous_round, state, undo_run_action
from hexmap.model.storage import load_world, save_world, world_from_dict, world_to_dict
from hexmap.model.world import Icon, World


def make():
    w = World(12, 10)
    w.grid = ["grassland"] * (w.width * w.height)
    w.players = [Player("p1", "Alice", vision=1)]
    w.icons = [Icon(1, "town", 2, 2, owners=["p1"])]
    return w, History(w)


def advance(w, h):
    h.push(advance_round_action(w, w.round + 1))


def test_advancing_a_round_saves_a_snapshot_of_the_map_and_undo_removes_it():
    w, h = make()
    advance(w, h)
    assert sorted(w.snapshots) == [0]
    snap = w.snapshots[0]
    assert (snap.width, snap.height) == (12, 10) and snap.grid == w.grid
    assert [i.id for i in snap.icons] == [1]
    h.push(SetTerrainAction([(5, 5)], "forest"))
    assert snap.terrain_at(5, 5) == "grassland"  # a snapshot is a copy
    h.undo()
    h.undo()
    assert w.snapshots == {} and w.round == 0


def test_placement_run_is_logged_with_its_round_and_can_be_taken_back_later():
    w, h = make()
    advance(w, h)
    rule = PlacementRule("monster", 2)
    h.push(placement_action(w, rule, [(5, 5), (7, 7)], None))
    [run] = w.placement_runs
    assert run.round == 1 and run.label == "Randomly place 2 × monster"
    assert len(run.icons_on_map(w)) == 2 and run.rule["type_id"] == "monster"
    advance(w, h)
    h.push(DeleteIconsAction([run.icon_ids[0]]))  # one was killed by hand
    action = undo_run_action(w, run.id)
    h.push(action)
    assert [i.id for i in w.icons] == [1]
    assert w.placement_runs == [run]  # the run stays in the log
    assert undo_run_action(w, run.id) is None  # nothing left to take back
    h.undo()
    assert len(run.icons_on_map(w)) == 1
    h.undo()
    h.undo()
    h.undo()  # undoing the run itself also removes it from the log
    assert w.placement_runs == []


def test_rewind_puts_back_the_map_of_a_round_and_undo_brings_later_rounds_back():
    w, h = make()
    advance(w, h)  # end of round 0
    h.push(SetTerrainAction([(1, 1)], "forest"))
    h.push(placement_action(w, PlacementRule("monster", 1), [(4, 4)], None))
    advance(w, h)  # end of round 1
    h.push(SetTerrainAction([(2, 1)], "desert"))
    h.push(placement_action(w, PlacementRule("demon", 1), [(6, 6)], None))
    advance(w, h)  # end of round 2
    h.push(SetTerrainAction([(3, 1)], "desert"))  # round 3, not ended
    w.memory = {"p1": {0: {}, 1: {}, 2: {}}}
    before = (list(w.grid), [i.id for i in w.icons], w.round, dict(w.snapshots), len(w.placement_runs))

    h.push(RewindAction(1))
    assert w.round == 2
    assert w.terrain_at(1, 1) == "forest" and w.terrain_at(2, 1) == "grassland" and w.terrain_at(3, 1) == "grassland"
    assert sorted(i.type_id for i in w.icons) == ["monster", "town"]
    assert sorted(w.snapshots) == [0, 1]
    assert sorted(w.memory["p1"]) == [0, 1]
    assert [r.round for r in w.placement_runs] == [1]

    h.undo()
    assert (list(w.grid), [i.id for i in w.icons], w.round, dict(w.snapshots), len(w.placement_runs)) == before
    assert sorted(w.memory["p1"]) == [0, 1, 2]


def test_rewound_icons_are_copies_and_new_ids_never_reuse_old_ones():
    w, h = make()
    h.push(PlaceIconAction(Icon(7, "monster", 3, 3)))
    advance(w, h)
    h.push(DeleteIconsAction([7]))
    assert next_icon_id(w) == 8  # 7 is in round 0's snapshot
    h.push(RewindAction(0))
    w.icons[0].name = "changed"
    assert all(i.name == "" for i in w.snapshots[0].icons)


def test_compare_lists_terrain_and_icon_changes():
    w, h = make()
    h.push(PlaceIconAction(Icon(2, "monster", 5, 5)))
    advance(w, h)
    h.push(SetTerrainAction([(1, 1), (1, 2)], "forest"))
    h.push(DeleteIconsAction([2]))
    h.push(PlaceIconAction(Icon(3, "dragon", 8, 8)))
    h.push(EditIconAction(1, owners=[], hidden=True))
    d = compare(state(w, 0), state(w, None))
    assert d.terrain == {(1, 1): ("grassland", "forest"), (1, 2): ("grassland", "forest")}
    assert [i.id for i in d.added] == [3] and [i.id for i in d.removed] == [2]
    [(old, new, fields)] = d.changed
    assert old.id == new.id == 1 and set(fields) == {"hidden", "owners"}
    assert d.hexes() == {(1, 1), (1, 2), (5, 5), (8, 8), (2, 2)}
    assert compare(state(w, 0), state(w, 0)).empty


def test_compare_after_a_resize():
    w, h = make()
    advance(w, h)
    h.push(ResizeAction(14, 10))
    h.push(SetTerrainAction([(13, 0), (0, 0)], "forest"))
    d = compare(state(w, 0), state(w, None))
    assert d.resized and d.old_size == (12, 10) and d.new_size == (14, 10)
    assert list(d.terrain) == [(0, 0)]  # the new column is not compared


def test_previous_round_skips_missing_snapshots():
    w, h = make()
    advance(w, h)
    advance(w, h)
    h.push(SetRoundAction(5))
    advance(w, h)  # snapshots 0, 1, 5
    assert previous_round(w, 5) == 1
    assert previous_round(w, 0) is None
    assert previous_round(w, None) == 5  # the round being played is 6


def test_lowering_the_round_and_advancing_replaces_later_snapshots():
    w, h = make()
    advance(w, h)
    advance(w, h)
    advance(w, h)
    h.push(SetRoundAction(1))
    advance(w, h)
    assert sorted(w.snapshots) == [0, 1]


def test_snapshots_and_runs_are_saved_in_the_world_file(tmp_path):
    w, h = make()
    w.grid[0] = "forest"
    advance(w, h)
    h.push(placement_action(w, PlacementRule("monster", 1), [(4, 4)], None))
    advance(w, h)
    save_world(w, tmp_path / "w.hexworld")
    w2 = load_world(tmp_path / "w.hexworld")
    assert sorted(w2.snapshots) == [0, 1]
    for r in (0, 1):
        a, b = w.snapshots[r], w2.snapshots[r]
        assert (a.round, a.width, a.height, a.grid) == (b.round, b.width, b.height, b.grid)
        assert [i.to_dict() for i in a.icons] == [i.to_dict() for i in b.icons]
    assert [r.to_dict() for r in w2.placement_runs] == [r.to_dict() for r in w.placement_runs]


def test_older_files_without_history_still_open():
    w, _ = make()
    doc = world_to_dict(w)
    del doc["round_snapshots"], doc["placement_runs"]
    w2 = world_from_dict(doc)
    assert w2.snapshots == {} and w2.placement_runs == []


def test_snapshot_terrain_round_trips_many_terrain_types():
    w = World(10, 10)
    w.grid = [f"t{n % 37}" for n in range(100)]
    snap = MapSnapshot.of(w)
    assert MapSnapshot.from_dict(snap.to_dict()).grid == w.grid
