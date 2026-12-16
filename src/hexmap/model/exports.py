"""The parts of exporting that need no drawing: file names, what area to crop to,
and which remembered areas get a "seen round N" label."""

from __future__ import annotations

import re
import unicodedata
from collections import deque

from hexmap.model.hexgrid import neighbours
from hexmap.model.world import World

Hex = tuple[int, int]
FORMATS = ("png", "pdf", "jpg")  # the first is the default
CROP_MARGIN = 1  # hexes of margin around what a player sees or remembers


def clean_name(name: str) -> str:
    """A player name made safe for a file name on Windows and Linux."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", s.strip()).strip("_.")
    if s.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        s = f"_{s}"
    return s[:60] or "player"


def world_folder_name(world_name: str) -> str:
    return clean_name(world_name) if world_name.strip() else "world"


def world_map_filename(world_name: str, rnd: int, fmt: str) -> str:
    return f"{world_folder_name(world_name)}_{rnd}_world.{fmt}"


def export_filename(world_name: str, rnd: int, name: str, fmt: str, taken: set[str] | None = None) -> str:
    """Eldoria_3_Alice.pdf; names that clean up the same get _2, _3, …"""
    base = f"{world_folder_name(world_name)}_{rnd}_{clean_name(name)}"
    taken = taken if taken is not None else set()
    fname, n = f"{base}.{fmt}", 2
    while fname.lower() in taken:
        fname, n = f"{base}_{n}.{fmt}", n + 1
    taken.add(fname.lower())
    return fname


def crop_range(world: World, hexes: set[Hex] | None) -> tuple[int, int, int, int]:
    """Inclusive (c0, r0, c1, r1) around the hexes plus a margin; the whole map for None."""
    if not hexes:
        return 0, 0, world.width - 1, world.height - 1
    cols = [c for c, _ in hexes]
    rows = [r for _, r in hexes]
    m = CROP_MARGIN
    return (
        max(0, min(cols) - m), max(0, min(rows) - m),
        min(world.width - 1, max(cols) + m), min(world.height - 1, max(rows) + m),
    )


def remembered_areas(world: World, remembered: dict[Hex, int]) -> list[tuple[int, list[Hex]]]:
    """Connected areas of remembered hexes that were last seen in the same round,
    largest first: each gets one "seen round N" label."""
    seen: set[Hex] = set()
    areas = []
    for start in sorted(remembered):
        if start in seen:
            continue
        rnd = remembered[start]
        area, queue = [], deque([start])
        seen.add(start)
        while queue:
            h = queue.popleft()
            area.append(h)
            for n in neighbours(world, *h):
                if n not in seen and remembered.get(n) == rnd:
                    seen.add(n)
                    queue.append(n)
        areas.append((rnd, area))
    areas.sort(key=lambda a: (-len(a[1]), a[0]))
    return areas
