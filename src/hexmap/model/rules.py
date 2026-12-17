"""Checks run before a map change, so the UI can warn the GM first.

Wrap-around only lines up when the wrapped direction has an even count of
offset lines: flat-side-up maps need an even number of columns to wrap left
to right, and point-up maps need an even number of rows to wrap top to bottom.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from hexmap.model.coords import format_coord
from hexmap.model.geometry import Orientation
from hexmap.model.world import MAX_SIZE, World, Wrap


def wrap_fix(orientation: Orientation, width: int, height: int, wrap: Wrap) -> tuple[int, int]:
    """Columns and rows to add (on the right/bottom) for the wrap to line up."""
    add_cols = 1 if orientation is Orientation.FLAT and wrap.horizontal and width % 2 else 0
    add_rows = 1 if orientation is Orientation.POINTY and wrap.vertical and height % 2 else 0
    return add_cols, add_rows


def describe_fix(add_cols: int, add_rows: int) -> str:
    parts = []
    if add_cols:
        parts.append("a column must be added on the right")
    if add_rows:
        parts.append("a row must be added at the bottom")
    return " and ".join(parts)


@dataclass
class ChangePlan:
    """What a requested change needs. The GM confirms the warnings before it runs."""

    width: int
    height: int
    orientation: Orientation
    wrap: Wrap
    round_warning: bool = False
    lost_icon_hexes: list[str] = field(default_factory=list)
    lost_note_hexes: list[str] = field(default_factory=list)  # hexes whose GM note would be deleted
    add_cols: int = 0
    add_rows: int = 0
    possible: bool = True

    @property
    def needs_fix(self) -> bool:
        return bool(self.add_cols or self.add_rows)

    @property
    def fixed_size(self) -> tuple[int, int]:
        return self.width + self.add_cols, self.height + self.add_rows


def _plan(world: World, width: int, height: int, orientation: Orientation, wrap: Wrap) -> ChangePlan:
    plan = ChangePlan(width, height, orientation, wrap)
    plan.add_cols, plan.add_rows = wrap_fix(orientation, width, height, wrap)
    fw, fh = plan.fixed_size
    plan.possible = fw <= MAX_SIZE and fh <= MAX_SIZE
    lost = world.icons_outside(fw, fh)
    plan.lost_icon_hexes = sorted(
        {format_coord(i.col, i.row, world.width, world.height) for i in lost}
    )
    plan.lost_note_hexes = sorted(format_coord(c, r, world.width, world.height) for c, r in world.notes_outside(fw, fh))
    return plan


def plan_resize(world: World, width: int, height: int) -> ChangePlan:
    plan = _plan(world, width, height, world.orientation, world.wrap)
    plan.round_warning = world.round >= 1  # play has begun: round 0 maps have gone out
    return plan


def plan_orientation(world: World, orientation: Orientation) -> ChangePlan:
    return _plan(world, world.width, world.height, orientation, world.wrap)


def plan_wrap(world: World, wrap: Wrap) -> ChangePlan:
    return _plan(world, world.width, world.height, world.orientation, wrap)
