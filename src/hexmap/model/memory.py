"""Map memory and round history (spec section 8).

Every hex a player has seen is remembered with its terrain and the icons they saw
there. Memory is kept per round, and each round stores only what changed: the hexes
the player saw that round. What a player knew in round N is every round up to N
laid over each other, newest last.

    world.memory[player_id][round] = {(col, row): (terrain_id, [icon snapshot, ...])}

Rules:
- A hex seen again replaces its terrain and visible icons with what is seen now.
- A remembered hidden icon is only dropped when one of the player's scouts sees
  its hex again. So a player who loses an icon keeps the last view it gave them.
- Advancing the round records the memory of the round being left. Lowering the
  round shows exactly what was known then; advancing again from there replaces
  the memory of every later round.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from hexmap.model.actions import Action, CompoundAction, SetRoundAction
from hexmap.model.rounds import RecordSnapshotAction
from hexmap.model.vision import icon_seen_by
from hexmap.model.world import Icon, World

Hex = tuple[int, int]
MEMORY = "memory"


@dataclass
class HexMemory:
    terrain: str
    icons: list[dict]  # icon snapshots
    round: int  # the round the hex was last seen


class RememberedIcon(Icon):
    """An icon as a player remembers it. Drawn, but never selected or edited."""

    faded: bool = False


def snapshot(icon: Icon) -> dict:
    return {"id": icon.id, "type_id": icon.type_id, "name": icon.name, "hidden": icon.hidden, "owners": list(icon.owners)}


def from_snapshot(snap: dict, col: int, row: int, faded: bool) -> RememberedIcon:
    icon = RememberedIcon(
        int(snap.get("id", 0)), str(snap.get("type_id", "")), col, row,
        name=str(snap.get("name", "")), hidden=bool(snap.get("hidden", False)), owners=list(snap.get("owners", [])),
    )
    icon.faded = faded
    return icon


def knowledge(world: World, player_id: str, upto_round: int) -> dict[Hex, HexMemory]:
    """Everything the player knew at the end of `upto_round`."""
    out: dict[Hex, HexMemory] = {}
    rounds = world.memory.get(player_id, {})
    for rnd in sorted(r for r in rounds if r <= upto_round):
        for h, (terrain, icons) in rounds[rnd].items():
            out[h] = HexMemory(terrain, icons, rnd)
    return out


def latest_recorded(world: World) -> int:
    return max((r for rounds in world.memory.values() for r in rounds), default=-1)


def round_entries(world: World, player_id: str, rnd: int) -> dict[Hex, tuple[str, list[dict]]]:
    """What the player sees now, ready to be stored as round `rnd`."""
    vis = world.vision.get(player_id)
    if vis is None:
        return {}
    before = knowledge(world, player_id, rnd - 1)
    by_hex: dict[Hex, list[Icon]] = {}
    for icon in world.icons:
        by_hex.setdefault((icon.col, icon.row), []).append(icon)
    entries = {}
    for h in vis.hexes:
        if not world.in_bounds(*h):
            continue
        seen = [snapshot(i) for i in by_hex.get(h, []) if icon_seen_by(world, i, player_id, vis)]
        if h not in vis.scouted and h in before:
            ids = {s["id"] for s in seen}
            seen += [copy.deepcopy(s) for s in before[h].icons if s.get("hidden") and s["id"] not in ids]
        entries[h] = (world.terrain_at(*h), seen)
    return entries


class RecordMemoryAction(Action):
    """Store what every player sees now as the memory of round `rnd`, and drop the
    memory of later rounds (it belonged to a history that has been rewound)."""

    label = "Record round memory"
    affects = frozenset({MEMORY})

    def __init__(self, world: World, rnd: int) -> None:
        self.round = rnd
        self.entries = {}
        if world.settings.map_memory:
            self.entries = {p.id: round_entries(world, p.id, rnd) for p in world.players}
        # Undo keeps only what this step removed, not a copy of all memory, so long
        # campaigns do not fill the undo history with copies of every round.
        self._removed: dict[str, dict[int, dict]] = {}
        self._pids_before: list[str] = []

    def apply(self, world: World) -> None:
        self._pids_before = list(world.memory)
        self._removed = {}
        for pid, rounds in world.memory.items():
            gone = {r: rounds.pop(r) for r in [r for r in rounds if r >= self.round]}
            if gone:
                self._removed[pid] = gone
        for pid, entries in self.entries.items():
            world.memory.setdefault(pid, {})[self.round] = copy.deepcopy(entries)
        for pid in [pid for pid, rounds in world.memory.items() if not rounds]:
            del world.memory[pid]

    def revert(self, world: World) -> None:
        for pid in self.entries:
            if pid in world.memory:
                world.memory[pid].pop(self.round, None)
        for pid in self._pids_before:
            world.memory.setdefault(pid, {})
        for pid, gone in self._removed.items():
            world.memory.setdefault(pid, {}).update(gone)
        for pid in [pid for pid, rounds in world.memory.items() if not rounds and pid not in self._pids_before]:
            del world.memory[pid]


def record_round_action(world: World, rnd: int) -> Action:
    """Record round `rnd` as it ends: every player's memory and a snapshot of the map."""
    return CompoundAction("Record round memory", [RecordMemoryAction(world, rnd), RecordSnapshotAction(world, rnd)])


def advance_round_action(world: World, new_round: int) -> Action:
    """Going up a round first records the memory and map of the round being left."""
    return CompoundAction("Advance round", [record_round_action(world, world.round), SetRoundAction(new_round)])


# ---- what a player's view shows ------------------------------------------------------
@dataclass
class PlayerView:
    live: set[Hex]  # hexes drawn from the live map (current vision)
    known: dict[Hex, HexMemory]  # hexes drawn from memory
    current_round: int
    past: bool  # looking back at a recorded round

    def remembered(self, h: Hex) -> HexMemory | None:
        """Memory of a hex outside current sight (drawn hatched), if any."""
        m = self.known.get(h)
        if m is None or h in self.live:
            return None
        if self.past and m.round == self.current_round:
            return None
        return m

    def seen_round(self, h: Hex) -> int | None:
        m = self.known.get(h)
        return m.round if m else None


def player_view(world: World, player_id: str) -> PlayerView:
    n = world.round
    vis = world.vision.get(player_id)
    if not world.settings.map_memory:
        return PlayerView(set(vis.hexes) if vis else set(), {}, n, False)
    if latest_recorded(world) >= n:  # rewound: show exactly what was known in round n
        return PlayerView(set(), knowledge(world, player_id, n), n, True)
    return PlayerView(set(vis.hexes) if vis else set(), knowledge(world, player_id, n - 1), n, False)


def view_icons(world: World, player_id: str, pv: PlayerView) -> list[Icon]:
    """The icons drawn in a player's view: live ones they see now, then remembered ones."""
    vis = world.vision.get(player_id)
    out: list[Icon] = []
    if not pv.past:
        out = [i for i in world.icons if (i.col, i.row) in pv.live and icon_seen_by(world, i, player_id, vis)]
    for h, m in pv.known.items():
        if h in pv.live:
            continue
        faded = not (pv.past and m.round == pv.current_round)
        out += [from_snapshot(s, h[0], h[1], faded) for s in m.icons]
    return out


# ---- the world file ----------------------------------------------------------------------
def memory_to_doc(memory: dict) -> dict:
    return {
        pid: {str(r): [[c, row, t, icons] for (c, row), (t, icons) in hexes.items()] for r, hexes in rounds.items()}
        for pid, rounds in memory.items()
    }


def memory_from_doc(doc: dict | None) -> dict:
    out: dict = {}
    for pid, rounds in (doc or {}).items():
        out[str(pid)] = {
            int(r): {(int(c), int(row)): (str(t), list(icons)) for c, row, t, icons in hexes}
            for r, hexes in rounds.items()
        }
    return out
