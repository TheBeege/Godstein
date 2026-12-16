import pytest

from hexmap.model import hexgrid
from hexmap.model.geometry import Orientation, cube_distance, offset_to_cube
from hexmap.model.world import World, Wrap


@pytest.mark.parametrize("orientation", list(Orientation))
def test_interior_hex_has_six_adjacent_neighbours(orientation):
    w = World(20, 20, orientation)
    for c, r in [(5, 5), (6, 5), (5, 6), (6, 6)]:
        ns = list(hexgrid.neighbours(w, c, r))
        assert len(ns) == 6
        a = offset_to_cube(c, r, orientation)
        assert all(cube_distance(a, offset_to_cube(*n, orientation)) == 1 for n in ns)


def test_corner_without_wrap_has_fewer_neighbours():
    w = World(20, 20)
    assert len(list(hexgrid.neighbours(w, 0, 0))) == 2


def test_wrap_left_right_flat():
    w = World(20, 20, Orientation.FLAT, Wrap.HORIZONTAL)
    ns = set(hexgrid.neighbours(w, 0, 5))
    assert len(ns) == 6
    assert any(c == 19 for c, _ in ns)
    # neighbour relation is symmetric across the seam
    for n in ns:
        assert (0, 5) in set(hexgrid.neighbours(w, *n))


def test_wrap_top_bottom_pointy():
    w = World(20, 20, Orientation.POINTY, Wrap.VERTICAL)
    ns = set(hexgrid.neighbours(w, 5, 0))
    assert len(ns) == 6 and any(r == 19 for _, r in ns)
    for n in ns:
        assert (5, 0) in set(hexgrid.neighbours(w, *n))


@pytest.mark.parametrize("orientation", list(Orientation))
@pytest.mark.parametrize("radius,count", [(0, 1), (1, 7), (2, 19), (10, 331)])
def test_brush_sizes(orientation, radius, count):
    w = World(60, 60, orientation)
    hexes = hexgrid.hexes_in_radius(w, 30, 30, radius)
    assert hexes[0] == (30, 30)
    assert len(hexes) == count == len(set(hexes))


def test_brush_clipped_at_edge():
    w = World(20, 20)
    assert len(hexgrid.hexes_in_radius(w, 0, 0, 1)) == 3


def test_brush_crosses_wrapped_edge():
    w = World(20, 20, Orientation.FLAT, Wrap.BOTH)
    assert len(hexgrid.hexes_in_radius(w, 0, 0, 2)) == 19


def test_flood_fill_connected_area_only():
    w = World(10, 10)
    for h in [(2, 2), (2, 3), (3, 3), (7, 7)]:
        w.set_terrain_at(*h, "forest")
    assert set(hexgrid.flood_fill(w, 2, 2)) == {(2, 2), (2, 3), (3, 3)}
    assert len(hexgrid.flood_fill(w, 0, 0)) == 96


def test_flood_fill_across_wrap():
    w = World(10, 10, Orientation.FLAT, Wrap.HORIZONTAL)
    w.set_terrain_at(0, 4, "forest")
    w.set_terrain_at(9, 4, "forest")
    assert set(hexgrid.flood_fill(w, 0, 4)) == {(0, 4), (9, 4)}


def test_only_over_filter():
    w = World(10, 10)
    w.set_terrain_at(1, 1, "forest")
    hexes = [(0, 0), (1, 1)]
    assert hexgrid.only_over(w, hexes, None) == hexes
    assert hexgrid.only_over(w, hexes, "forest") == [(1, 1)]
