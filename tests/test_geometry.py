import pytest

from hexmap.model.coords import coord_digits, format_coord
from hexmap.model.geometry import (
    Orientation, hex_center, hex_corners, map_bounds, pixel_to_hex, visible_range,
)


@pytest.mark.parametrize("orientation", list(Orientation))
def test_centre_maps_back_to_its_hex(orientation):
    for c in range(12):
        for r in range(12):
            x, y = hex_center(c, r, orientation, 7.0)
            assert pixel_to_hex(x, y, orientation, 7.0) == (c, r)


@pytest.mark.parametrize("orientation", list(Orientation))
def test_points_just_inside_corners_belong_to_the_hex(orientation):
    for c, r in [(0, 0), (3, 4), (4, 3), (7, 8)]:
        cx, cy = hex_center(c, r, orientation)
        for x, y in hex_corners(cx, cy, orientation, 0.9):
            assert pixel_to_hex(x, y, orientation) == (c, r)


def test_offset_layouts():
    # flat side up: odd columns sit half a hex lower
    assert hex_center(1, 0, Orientation.FLAT)[1] > hex_center(0, 0, Orientation.FLAT)[1]
    # point up: odd rows sit half a hex further right
    assert hex_center(0, 1, Orientation.POINTY)[0] > hex_center(0, 0, Orientation.POINTY)[0]


@pytest.mark.parametrize("orientation", list(Orientation))
def test_all_hexes_inside_map_bounds(orientation):
    w, h = 13, 9
    bw, bh = map_bounds(w, h, orientation)
    for c in range(w):
        for r in range(h):
            cx, cy = hex_center(c, r, orientation)
            for x, y in hex_corners(cx, cy, orientation):
                assert -1e-9 <= x <= bw + 1e-9 and -1e-9 <= y <= bh + 1e-9


@pytest.mark.parametrize("orientation", list(Orientation))
def test_visible_range_covers_hexes_in_rect(orientation):
    rect = (10.0, 6.0, 30.0, 22.0)
    c0, r0, c1, r1 = visible_range(*rect, 50, 50, orientation)
    for c in range(50):
        for r in range(50):
            cx, cy = hex_center(c, r, orientation)
            if rect[0] <= cx <= rect[2] and rect[1] <= cy <= rect[3]:
                assert c0 <= c <= c1 and r0 <= r <= r1


def test_coordinate_labels():
    assert coord_digits(10, 10) == 2
    assert coord_digits(99, 50) == 2
    assert coord_digits(100, 75) == 3
    assert format_coord(33, 11, 100, 75) == "034-012"
    assert format_coord(0, 0, 20, 10) == "01-01"
    assert format_coord(299, 299, 300, 300) == "300-300"
