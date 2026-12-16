"""Neighbours, brush areas and flood fill on a world's map, honouring wrap-around.

When an edge wraps, a step off that edge lands on the opposite edge. This lines
up because wrapping is only allowed with an even column (flat) or row (point)
count, so offset parity is the same on both sides.
"""

from __future__ import annotations

from collections import deque
from typing import Iterable, Iterator

from hexmap.model.geometry import CUBE_DIRECTIONS, cube_to_offset, offset_to_cube
from hexmap.model.world import World


def normalise(world: World, col: int, row: int) -> tuple[int, int] | None:
    """Apply wrap-around; None if the hex is off a non-wrapping edge."""
    if not 0 <= col < world.width:
        if not world.wrap.horizontal:
            return None
        col %= world.width
    if not 0 <= row < world.height:
        if not world.wrap.vertical:
            return None
        row %= world.height
    return col, row


def neighbours(world: World, col: int, row: int) -> Iterator[tuple[int, int]]:
    q, r, s = offset_to_cube(col, row, world.orientation)
    for dq, dr, _ in CUBE_DIRECTIONS:
        n = normalise(world, *cube_to_offset(q + dq, r + dr, world.orientation))
        if n is not None and n != (col, row):
            yield n


def hexes_in_radius(world: World, col: int, row: int, radius: int) -> list[tuple[int, int]]:
    """Every hex within `radius` steps of (col, row), the centre first. Radius 0 is one hex."""
    q0, r0, _ = offset_to_cube(col, row, world.orientation)
    out: dict[tuple[int, int], None] = {}
    for dq in range(-radius, radius + 1):
        for dr in range(max(-radius, -dq - radius), min(radius, -dq + radius) + 1):
            n = normalise(world, *cube_to_offset(q0 + dq, r0 + dr, world.orientation))
            if n is not None:
                out[n] = None
    centre = (col, row)
    return [centre] + [h for h in out if h != centre]


def flood_fill(world: World, col: int, row: int) -> list[tuple[int, int]]:
    """The connected area of hexes with the same terrain as (col, row)."""
    target = world.terrain_at(col, row)
    seen = {(col, row)}
    queue = deque([(col, row)])
    while queue:
        c, r = queue.popleft()
        for n in neighbours(world, c, r):
            if n not in seen and world.terrain_at(*n) == target:
                seen.add(n)
                queue.append(n)
    return list(seen)


def only_over(world: World, hexes: Iterable[tuple[int, int]], terrain_id: str | None) -> list[tuple[int, int]]:
    """Keep the hexes the "only paint over" filter allows (None means no filter)."""
    if terrain_id is None:
        return list(hexes)
    return [h for h in hexes if world.terrain_at(*h) == terrain_id]
