"""Round history: a snapshot of the GM's map at the end of every round, a log of
random placement runs, going back to an earlier round, and comparing rounds.

    world.snapshots[round] = MapSnapshot   # the map as that round ended
    world.placement_runs = [PlacementRun]  # every random placement run, with its round

A snapshot is taken whenever the round goes up (End round or the round counter),
together with the players' memory of that round, as part of the same undo step.
It holds the terrain and the icons, so it is exactly the map that round's exports
were made from.

- Going back to the end of round R puts that map back, sets the round counter to
  R + 1, and removes every later snapshot, memory and placement run. It is one
  undo step, so Ctrl+Z brings the later rounds back.
- A placement run can be taken back at any later time, even after the app was
  closed: its icons that are still on the map are removed (one undo step).
- compare() lists what changed between two snapshots, or a snapshot and the live map.
"""

from __future__ import annotations

import base64
import copy
import zlib
from array import array
from dataclasses import dataclass, field

from hexmap.model.actions import MAP, ROUND, Action
from hexmap.model.icon_actions import ICONS, DeleteIconsAction
from hexmap.model.notes import NOTES, notes_from_doc, notes_to_doc
from hexmap.model.world import Icon, World

ROUNDS = "rounds"  # round history changed: snapshots or placement runs
MEMORY = "memory"  # same key as hexmap.model.memory.MEMORY

Hex = tuple[int, int]


@dataclass
class MapSnapshot:
    """The GM's map at one moment: size, terrain, icons and GM hex notes."""

    round: int
    width: int
    height: int
    grid: list[str]
    icons: list[Icon]
    notes: dict[tuple[int, int], str] = field(default_factory=dict)

    @classmethod
    def of(cls, world: World, rnd: int | None = None) -> "MapSnapshot":
        return cls(
            world.round if rnd is None else rnd, world.width, world.height,
            list(world.grid), copy.deepcopy(world.icons), dict(world.hex_notes),
        )

    def terrain_at(self, col: int, row: int) -> str:
        return self.grid[row * self.width + col]

    # ---- world file -------------------------------------------------------------------
    def to_dict(self) -> dict:
        """Terrain as a palette plus zlib-compressed 16-bit indexes, so a long
        campaign does not make the world file much bigger."""
        palette: list[str] = []
        index: dict[str, int] = {}
        cells = array("H")
        for tid in self.grid:
            if tid not in index:
                index[tid] = len(palette)
                palette.append(tid)
            cells.append(index[tid])
        if cells.itemsize != 2:  # pragma: no cover - "H" is 2 bytes on every supported platform
            raise RuntimeError("unexpected array item size")
        data = cells.tobytes() if _LITTLE else _swapped(cells).tobytes()
        return {
            "round": self.round, "width": self.width, "height": self.height,
            "terrain_palette": palette,
            "terrain": base64.b64encode(zlib.compress(data, 6)).decode("ascii"),
            "icons": [i.to_dict() for i in self.icons],
            "notes": notes_to_doc(self.notes),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MapSnapshot":
        width, height = int(data["width"]), int(data["height"])
        palette = [str(p) for p in data["terrain_palette"]]
        cells = array("H")
        cells.frombytes(zlib.decompress(base64.b64decode(data["terrain"])))
        if not _LITTLE:
            cells = _swapped(cells)
        if len(cells) != width * height or (cells and max(cells) >= len(palette)):
            raise ValueError("a round snapshot does not match its map size")
        return cls(
            int(data["round"]), width, height, [palette[i] for i in cells],
            [Icon.from_dict(i) for i in data.get("icons", [])],
            notes_from_doc(data.get("notes")),  # snapshots from before hex notes have none
        )


_LITTLE = array("H", [1]).tobytes() == b"\x01\x00"


def _swapped(cells: array) -> array:
    out = array("H", cells)
    out.byteswap()
    return out


@dataclass
class PlacementRun:
    """One run of random placement: which round, what it placed and with which rule."""

    id: int
    round: int
    label: str
    icon_ids: list[int] = field(default_factory=list)
    rule: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"id": self.id, "round": self.round, "label": self.label, "icon_ids": list(self.icon_ids), "rule": self.rule}

    @classmethod
    def from_dict(cls, data: dict) -> "PlacementRun":
        return cls(
            int(data["id"]), int(data.get("round", 0)), str(data.get("label", "")),
            [int(i) for i in data.get("icon_ids", [])], dict(data.get("rule") or {}),
        )

    def icons_on_map(self, world: World) -> list[Icon]:
        ids = set(self.icon_ids)
        return [i for i in world.icons if i.id in ids]


def run_by_id(world: World, run_id: int) -> PlacementRun | None:
    return next((r for r in world.placement_runs if r.id == run_id), None)


def snapshots_to_doc(world: World) -> list[dict]:
    return [world.snapshots[r].to_dict() for r in sorted(world.snapshots)]


def snapshots_from_doc(doc) -> dict[int, MapSnapshot]:
    snaps = [MapSnapshot.from_dict(d) for d in doc or []]
    return {s.round: s for s in snaps}


# ---- actions --------------------------------------------------------------------------
class RecordSnapshotAction(Action):
    """Store the map as it is now as the snapshot of round `rnd`, dropping the
    snapshots of later rounds (they belonged to a history that was rewound)."""

    label = "Record round snapshot"
    affects = frozenset({ROUNDS})

    def __init__(self, world: World, rnd: int) -> None:
        self.round = rnd
        self.snapshot = MapSnapshot.of(world, rnd)
        self._removed: dict[int, MapSnapshot] = {}

    def apply(self, world: World) -> None:
        self._removed = {r: s for r, s in world.snapshots.items() if r >= self.round}
        for r in self._removed:
            del world.snapshots[r]
        world.snapshots[self.round] = self.snapshot

    def revert(self, world: World) -> None:
        world.snapshots.pop(self.round, None)
        world.snapshots.update(self._removed)


class LogPlacementRunAction(Action):
    label = "Log placement run"
    affects = frozenset({ROUNDS})

    def __init__(self, run: PlacementRun) -> None:
        self.run = run

    def apply(self, world: World) -> None:
        world.placement_runs.append(copy.deepcopy(self.run))

    def revert(self, world: World) -> None:
        world.placement_runs = [r for r in world.placement_runs if r.id != self.run.id]


def next_run_id(world: World) -> int:
    return max((r.id for r in world.placement_runs), default=0) + 1


def undo_run_action(world: World, run_id: int) -> Action | None:
    """Remove the run's icons that are still on the map, as one undo step.
    None if none of them is left."""
    run = run_by_id(world, run_id)
    if run is None:
        return None
    ids = [i.id for i in run.icons_on_map(world)]
    if not ids:
        return None
    action = DeleteIconsAction(ids)
    action.label = f"Take back: {run.label}"
    return action


class RewindAction(Action):
    """Go back to the end of round `rnd`: its map comes back, the round counter goes
    to rnd + 1, and later snapshots, memory and placement runs are removed. The GM's
    hex notes go back to how they were at the end of that round too."""

    affects = frozenset({MAP, ICONS, NOTES, ROUND, MEMORY, ROUNDS})

    def __init__(self, rnd: int) -> None:
        self.round = rnd
        self.label = f"Go back to the end of round {rnd}"
        self._old: tuple | None = None

    def apply(self, world: World) -> None:
        snap = world.snapshots.get(self.round)
        if snap is None:
            raise KeyError(f"No snapshot of round {self.round}")
        self._old = (
            world.width, world.height, world.grid, world.icons, world.round,
            dict(world.snapshots), {pid: dict(rounds) for pid, rounds in world.memory.items()},
            list(world.placement_runs), world.hex_notes,
        )
        world.width, world.height = snap.width, snap.height
        world.grid = list(snap.grid)
        world.icons = copy.deepcopy(snap.icons)
        world.hex_notes = dict(snap.notes)
        world.round = self.round + 1
        world.snapshots = {r: s for r, s in world.snapshots.items() if r <= self.round}
        memory = {pid: {r: m for r, m in rounds.items() if r <= self.round} for pid, rounds in world.memory.items()}
        world.memory = {pid: rounds for pid, rounds in memory.items() if rounds}
        world.placement_runs = [r for r in world.placement_runs if r.round <= self.round]

    def revert(self, world: World) -> None:
        assert self._old is not None
        (world.width, world.height, world.grid, world.icons, world.round,
         world.snapshots, world.memory, world.placement_runs, world.hex_notes) = self._old


# ---- comparing ------------------------------------------------------------------------
COMPARED_FIELDS = ("type_id", "col", "row", "name", "notes", "hidden", "owners", "vision_bonus", "blocks_vision")


@dataclass
class MapDiff:
    old_size: tuple[int, int]
    new_size: tuple[int, int]
    terrain: dict[Hex, tuple[str, str]] = field(default_factory=dict)  # hex -> (old, new)
    added: list[Icon] = field(default_factory=list)
    removed: list[Icon] = field(default_factory=list)
    changed: list[tuple[Icon, Icon, list[str]]] = field(default_factory=list)  # old, new, fields
    notes: dict[Hex, tuple[str, str]] = field(default_factory=dict)  # hex -> (old, new); "" = no note

    @property
    def resized(self) -> bool:
        return self.old_size != self.new_size

    @property
    def empty(self) -> bool:
        return not (self.resized or self.terrain or self.added or self.removed or self.changed or self.notes)

    def hexes(self) -> set[Hex]:
        """Every hex with a change, for highlighting on the map."""
        out = set(self.terrain) | set(self.notes)
        out.update((i.col, i.row) for i in self.added + self.removed)
        for old, new, _ in self.changed:
            out.add((old.col, old.row))
            out.add((new.col, new.row))
        return out


def compare(a: MapSnapshot, b: MapSnapshot) -> MapDiff:
    """What changed from `a` (older) to `b` (newer). Hexes outside either map are
    not compared for terrain; a resize is reported as such."""
    diff = MapDiff((a.width, a.height), (b.width, b.height))
    if a.width == b.width:  # the usual case: one fast pass over the shared rows
        w = a.width
        for n, (old, new) in enumerate(zip(a.grid, b.grid)):
            if old != new:
                diff.terrain[(n % w, n // w)] = (old, new)
    else:
        for r in range(min(a.height, b.height)):
            for c in range(min(a.width, b.width)):
                old, new = a.terrain_at(c, r), b.terrain_at(c, r)
                if old != new:
                    diff.terrain[(c, r)] = (old, new)
    before = {i.id: i for i in a.icons}
    after = {i.id: i for i in b.icons}
    diff.added = [after[i] for i in after if i not in before]
    diff.removed = [before[i] for i in before if i not in after]
    for i in after:
        if i in before:
            fields = [f for f in COMPARED_FIELDS if getattr(before[i], f) != getattr(after[i], f)]
            if fields:
                diff.changed.append((before[i], after[i], fields))
    for h in sorted(set(a.notes) | set(b.notes), key=lambda h: (h[1], h[0])):
        old, new = a.notes.get(h, ""), b.notes.get(h, "")
        if old != new:
            diff.notes[h] = (old, new)
    return diff


def state(world: World, rnd: int | None) -> MapSnapshot:
    """The snapshot of a round, or the live map for None."""
    return MapSnapshot.of(world) if rnd is None else world.snapshots[rnd]


def previous_round(world: World, rnd: int | None) -> int | None:
    """The newest snapshot before `rnd` (before the current round for None)."""
    limit = world.round if rnd is None else rnd
    earlier = [r for r in world.snapshots if r < limit]
    return max(earlier) if earlier else None
