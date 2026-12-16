"""Hex geometry for offset coordinates, in units of the hex size (centre to corner).

Flat side up maps use "odd-q" offset (odd columns are shifted down half a hex).
Point up maps use "odd-r" offset (odd rows are shifted right half a hex).
Column and row are zero-based here; labels add 1.
"""

from __future__ import annotations

import math
from enum import Enum

SQRT3 = math.sqrt(3.0)


class Orientation(str, Enum):
    FLAT = "flat"
    POINTY = "pointy"

    @property
    def label(self) -> str:
        return "Flat side up" if self is Orientation.FLAT else "Point up"

    def toggled(self) -> "Orientation":
        return Orientation.POINTY if self is Orientation.FLAT else Orientation.FLAT


def hex_center(col: int, row: int, orientation: Orientation, size: float = 1.0) -> tuple[float, float]:
    if orientation is Orientation.FLAT:
        x = 1.0 + 1.5 * col
        y = SQRT3 / 2 + SQRT3 * (row + 0.5 * (col & 1))
    else:
        x = SQRT3 / 2 + SQRT3 * (col + 0.5 * (row & 1))
        y = 1.0 + 1.5 * row
    return x * size, y * size


def hex_corners(cx: float, cy: float, orientation: Orientation, size: float = 1.0) -> list[tuple[float, float]]:
    start = 0.0 if orientation is Orientation.FLAT else 30.0
    pts = []
    for i in range(6):
        a = math.radians(start + 60.0 * i)
        pts.append((cx + size * math.cos(a), cy + size * math.sin(a)))
    return pts


def map_bounds(width: int, height: int, orientation: Orientation, size: float = 1.0) -> tuple[float, float]:
    """Width and height of the whole map in the same units as size."""
    if orientation is Orientation.FLAT:
        w = 1.5 * width + 0.5
        h = SQRT3 * (height + (0.5 if width > 1 else 0.0))
    else:
        w = SQRT3 * (width + (0.5 if height > 1 else 0.0))
        h = 1.5 * height + 0.5
    return w * size, h * size


def _cube_round(q: float, r: float) -> tuple[int, int]:
    s = -q - r
    rq, rr, rs = round(q), round(r), round(s)
    dq, dr, ds = abs(rq - q), abs(rr - r), abs(rs - s)
    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs
    return int(rq), int(rr)


def pixel_to_hex(x: float, y: float, orientation: Orientation, size: float = 1.0) -> tuple[int, int]:
    """Return the (col, row) containing the point. It may lie outside the map."""
    x /= size
    y /= size
    if orientation is Orientation.FLAT:
        x -= 1.0
        y -= SQRT3 / 2
        q = 2.0 / 3.0 * x
        r = -1.0 / 3.0 * x + SQRT3 / 3.0 * y
        q, r = _cube_round(q, r)
        return q, r + (q - (q & 1)) // 2
    x -= SQRT3 / 2
    y -= 1.0
    q = SQRT3 / 3.0 * x - 1.0 / 3.0 * y
    r = 2.0 / 3.0 * y
    q, r = _cube_round(q, r)
    return q + (r - (r & 1)) // 2, r


def visible_range(
    x0: float, y0: float, x1: float, y1: float, width: int, height: int, orientation: Orientation, size: float = 1.0
) -> tuple[int, int, int, int]:
    """Inclusive col/row range of hexes that may overlap the rectangle, clamped to the map."""
    x0, y0, x1, y1 = x0 / size, y0 / size, x1 / size, y1 / size
    if orientation is Orientation.FLAT:
        c0, c1 = math.floor((x0 - 2) / 1.5), math.ceil(x1 / 1.5)
        r0, r1 = math.floor(y0 / SQRT3) - 1, math.ceil(y1 / SQRT3)
    else:
        c0, c1 = math.floor(x0 / SQRT3) - 1, math.ceil(x1 / SQRT3)
        r0, r1 = math.floor((y0 - 2) / 1.5), math.ceil(y1 / 1.5)
    return max(0, c0), max(0, r0), min(width - 1, c1), min(height - 1, r1)


# ---- cube coordinates, distance and neighbours ---------------------------------
def offset_to_cube(col: int, row: int, orientation: Orientation) -> tuple[int, int, int]:
    if orientation is Orientation.FLAT:
        q = col
        r = row - (col - (col & 1)) // 2
    else:
        q = col - (row - (row & 1)) // 2
        r = row
    return q, r, -q - r


def cube_to_offset(q: int, r: int, orientation: Orientation) -> tuple[int, int]:
    if orientation is Orientation.FLAT:
        return q, r + (q - (q & 1)) // 2
    return q + (r - (r & 1)) // 2, r


CUBE_DIRECTIONS = ((1, -1, 0), (1, 0, -1), (0, 1, -1), (-1, 1, 0), (-1, 0, 1), (0, -1, 1))


def cube_distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))
