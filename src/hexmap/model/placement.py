"""Random icon placement by rules, for events that change the map on their own:
monsters appearing, a dragon waking, demons coming out of the underworld.

A PlacementRule says which icon type to place, how many (or "every hex that
fits"), and where it may go:

- required terrain: the hex must be one of these terrains (empty: any terrain);
- banned terrain: the hex must not be one of these terrains;
- required icons: the hex must already hold at least one icon of these types;
- distances: "at least N hexes from" or "within N hexes of" icons of some types.

Distances are counted in steps across the map, honouring wrap-around. Icons
placed by the rule count for its own distance conditions as they are placed, so
"at least 3 hexes from Monster" while placing monsters spreads them out.

Rules are kept in the world (world.placement_rules) so the GM can run the same
event again in a later round. Running a rule is one undoable step.
"""

from __future__ import annotations

import copy
import random
from collections import deque
from dataclasses import asdict, dataclass, field

from hexmap.model.actions import CompoundAction, SETTINGS, Action
from hexmap.model.hexgrid import neighbours
from hexmap.model.icon_actions import PlaceIconAction
from hexmap.model.icons import IconType, next_icon_id
from hexmap.model.rounds import LogPlacementRunAction, PlacementRun, next_run_id
from hexmap.model.world import Icon, World

AT_LEAST = "at_least"
WITHIN = "within"
ALL = None  # count: every hex that fits

INF = 1 << 30


@dataclass
class DistanceRule:
    mode: str  # AT_LEAST or WITHIN
    distance: int
    type_ids: list[str] = field(default_factory=list)

    def ok(self, d: int) -> bool:
        return d >= self.distance if self.mode == AT_LEAST else d <= self.distance

    @classmethod
    def from_dict(cls, data: dict) -> "DistanceRule":
        mode = data.get("mode", AT_LEAST)
        return cls(
            mode=mode if mode in (AT_LEAST, WITHIN) else AT_LEAST,
            distance=max(0, int(data.get("distance", 1))),
            type_ids=[str(t) for t in data.get("type_ids", [])],
        )


@dataclass
class PlacementRule:
    type_id: str
    count: int | None = 1  # None: every hex that fits
    name: str = ""  # the name the GM saved it under
    required_terrain: list[str] = field(default_factory=list)
    banned_terrain: list[str] = field(default_factory=list)
    required_icons: list[str] = field(default_factory=list)
    distances: list[DistanceRule] = field(default_factory=list)
    skip_same_type: bool = True  # never add to a hex that already holds this type
    hidden: bool | None = None  # None: the icon type's "hidden by default"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PlacementRule":
        count = data.get("count", 1)
        hidden = data.get("hidden")
        return cls(
            type_id=str(data["type_id"]),
            count=None if count is None else max(0, int(count)),
            name=str(data.get("name", "")),
            required_terrain=[str(t) for t in data.get("required_terrain", [])],
            banned_terrain=[str(t) for t in data.get("banned_terrain", [])],
            required_icons=[str(t) for t in data.get("required_icons", [])],
            distances=[DistanceRule.from_dict(d) for d in data.get("distances", [])],
            skip_same_type=bool(data.get("skip_same_type", True)),
            hidden=None if hidden is None else bool(hidden),
        )

    def copy(self) -> "PlacementRule":
        return copy.deepcopy(self)


# ---- distances -------------------------------------------------------------------------
def _distance_field(world: World, sources) -> list[int]:
    """Steps from every hex to the nearest source hex (INF when there is none)."""
    dist = [INF] * (world.width * world.height)
    queue: deque[tuple[int, int]] = deque()
    for c, r in sources:
        i = r * world.width + c
        if dist[i]:
            dist[i] = 0
            queue.append((c, r))
    _spread(world, dist, queue)
    return dist


def _spread(world: World, dist: list[int], queue: deque) -> None:
    """Breadth-first relaxation: only hexes that got closer are explored further."""
    w = world.width
    while queue:
        c, r = queue.popleft()
        d = dist[r * w + c] + 1
        for nc, nr in neighbours(world, c, r):
            j = nr * w + nc
            if d < dist[j]:
                dist[j] = d
                queue.append((nc, nr))


def _add_source(world: World, dist: list[int], col: int, row: int) -> None:
    i = row * world.width + col
    if dist[i]:
        dist[i] = 0
        _spread(world, dist, deque([(col, row)]))


# ---- placing ---------------------------------------------------------------------------
@dataclass
class PlacementResult:
    hexes: list[tuple[int, int]]  # where icons go, in order
    requested: int | None
    candidates: int  # hexes that fitted the rule before anything was placed

    @property
    def short(self) -> bool:
        return self.requested is not None and len(self.hexes) < self.requested


def choose_hexes(world: World, rule: PlacementRule, rng: random.Random | None = None) -> PlacementResult:
    """Pick the hexes for a rule. Does not change the world."""
    rng = rng or random.Random()
    w, h = world.width, world.height
    required_t = set(rule.required_terrain)
    banned_t = set(rule.banned_terrain)
    required_i = set(rule.required_icons)

    types_by_hex: dict[tuple[int, int], set[str]] = {}
    for icon in world.icons:
        types_by_hex.setdefault((icon.col, icon.row), set()).add(icon.type_id)

    fields_ = []
    for cond in rule.distances:
        wanted = set(cond.type_ids)
        sources = [hx for hx, ts in types_by_hex.items() if ts & wanted]
        fields_.append((cond, _distance_field(world, sources), rule.type_id in wanted))

    def fits(c: int, r: int) -> bool:
        i = r * w + c
        return all(cond.ok(dist[i]) for cond, dist, _ in fields_)

    pool = []
    for r in range(h):
        for c in range(w):
            t = world.grid[r * w + c]
            if required_t and t not in required_t:
                continue
            if t in banned_t:
                continue
            here = types_by_hex.get((c, r), set())
            if required_i and not (here & required_i):
                continue
            if rule.skip_same_type and rule.type_id in here:
                continue
            if fits(c, r):
                pool.append((c, r))
    candidates = len(pool)
    rng.shuffle(pool)

    chosen: list[tuple[int, int]] = []
    target = rule.count
    while pool and (target is None or len(chosen) < target):
        c, r = pool.pop()
        if not fits(c, r):  # an icon placed earlier in this run rules it out now
            continue
        chosen.append((c, r))
        for _cond, dist, counts_self in fields_:
            if counts_self:
                _add_source(world, dist, c, r)
    return PlacementResult(chosen, target, candidates)


def placement_action(
    world: World, rule: PlacementRule, hexes: list[tuple[int, int]], icon_type: IconType | None, label: str | None = None
) -> Action | None:
    """One undo step that places an icon of the rule's type in each hex."""
    if not hexes:
        return None
    hidden = rule.hidden if rule.hidden is not None else bool(icon_type and icon_type.hidden_by_default)
    first = next_icon_id(world)
    steps = [
        PlaceIconAction(Icon(first + n, rule.type_id, c, r, hidden=hidden), icon_type)
        for n, (c, r) in enumerate(hexes)
    ]
    if label is None:
        name = icon_type.name if icon_type else rule.type_id
        label = f"Randomly place {len(hexes)} × {name}"
    # logged in the round history, so the run can be taken back in a later round too
    run = PlacementRun(next_run_id(world), world.round, label, [s.icon.id for s in steps], rule.to_dict())
    return CompoundAction(label, steps + [LogPlacementRunAction(run)])


def describe(rule: PlacementRule, type_name, terrain_name) -> str:
    """A one-line summary, for lists and tooltips. type_name and terrain_name map ids to names."""
    what = type_name(rule.type_id)
    parts = [f"every fitting hex: {what}" if rule.count is None else f"{rule.count} × {what}"]
    if rule.required_terrain:
        parts.append("on " + ", ".join(terrain_name(t) for t in rule.required_terrain))
    if rule.banned_terrain:
        parts.append("not on " + ", ".join(terrain_name(t) for t in rule.banned_terrain))
    if rule.required_icons:
        parts.append("in hexes with " + " or ".join(type_name(t) for t in rule.required_icons))
    for d in rule.distances:
        names = " or ".join(type_name(t) for t in d.type_ids) or "nothing"
        if d.mode == AT_LEAST:
            parts.append(f"at least {d.distance} hexes from {names}")
        else:
            parts.append(f"within {d.distance} hexes of {names}")
    return ", ".join(parts)


# ---- saved rules ---------------------------------------------------------------------
class SetPlacementRulesAction(Action):
    """Replace the world's saved placement rules."""

    label = "Save placement rules"
    affects = frozenset({SETTINGS})

    def __init__(self, rules: list[PlacementRule], label: str | None = None) -> None:
        self.rules = [r.copy() for r in rules]
        if label:
            self.label = label
        self._old: list[PlacementRule] = []

    def apply(self, world: World) -> None:
        self._old = [r.copy() for r in world.placement_rules]
        world.placement_rules = [r.copy() for r in self.rules]

    def revert(self, world: World) -> None:
        world.placement_rules = [r.copy() for r in self._old]
