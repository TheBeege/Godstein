from hexmap.model.geometry import Orientation
from hexmap.model.rules import plan_orientation, plan_resize, plan_wrap, wrap_fix
from hexmap.model.world import Icon, World, Wrap


def test_wrap_fix_rules():
    F, P = Orientation.FLAT, Orientation.POINTY
    assert wrap_fix(F, 11, 11, Wrap.HORIZONTAL) == (1, 0)
    assert wrap_fix(F, 12, 11, Wrap.HORIZONTAL) == (0, 0)
    assert wrap_fix(F, 11, 11, Wrap.VERTICAL) == (0, 0)  # flat maps wrap vertically fine
    assert wrap_fix(P, 11, 11, Wrap.VERTICAL) == (0, 1)
    assert wrap_fix(P, 11, 11, Wrap.HORIZONTAL) == (0, 0)
    assert wrap_fix(P, 11, 11, Wrap.BOTH) == (0, 1)
    assert wrap_fix(F, 11, 11, Wrap.BOTH) == (1, 0)
    assert wrap_fix(F, 11, 11, Wrap.OFF) == (0, 0)


def test_turning_on_wrap_needs_column():
    w = World(11, 20)
    plan = plan_wrap(w, Wrap.HORIZONTAL)
    assert plan.needs_fix and plan.fixed_size == (12, 20)


def test_switching_orientation_with_vertical_wrap_needs_row():
    w = World(20, 15, Orientation.FLAT, Wrap.VERTICAL)
    plan = plan_orientation(w, Orientation.POINTY)
    assert plan.needs_fix and plan.fixed_size == (20, 16)


def test_resize_to_odd_width_while_wrapping_suggests_even():
    w = World(20, 20, Orientation.FLAT, Wrap.HORIZONTAL)
    plan = plan_resize(w, 25, 20)
    assert plan.fixed_size == (26, 20)
    assert plan.possible


def test_resize_round_warning():
    w = World(20, 20)
    assert not plan_resize(w, 30, 30).round_warning  # round 0: setup
    w.round = 1
    assert plan_resize(w, 30, 30).round_warning


def test_resize_lists_lost_icon_hexes():
    w = World(20, 20)
    w.icons = [Icon(1, "town", 15, 2), Icon(2, "city", 15, 2), Icon(3, "town", 1, 1)]
    assert plan_resize(w, 12, 20).lost_icon_hexes == ["16-03"]
    assert plan_resize(w, 30, 30).lost_icon_hexes == []
