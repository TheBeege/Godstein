"""Vision: which hexes and icons each player can see.

Vision spreads as a path from every vision-giving icon a player owns. The icon's
own hex is free and always visible. A hex's cost is paid to see *past* it, not
into it: a hex is visible if some path reaches it whose total cost, counting
every hex passed through before it (not the icon's hex), is at most the range.
Impassable hexes (cost 99 or more) can be seen but not seen past.

The range of an icon is the player's vision plus the icon's vision bonus.
Scouts (icon types with reveals_hidden) also reveal every icon in their range,
hidden ones included. Players always see the hexes of icons they own.
An icon that blocks vision makes its hex impassable for every player who does not own it.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field

from hexmap.model.hexgrid import neighbours
from hexmap.model.icons import IconType, blocks_vision, effective_vision_bonus, resolve_type
from hexmap.model.players import IMPASSABLE, Player, terrain_cost
from hexmap.model.world import World

Hex = tuple[int, int]

# How hexes a player has neither seen nor remembered are drawn, on screen and in
# exports: white with a thin light grey outline, so player maps print well.
UNKNOWN_FILL_HEX = "#FFFFFF"
UNKNOWN_OUTLINE_HEX = "#C8C8C8"


@dataclass
class PlayerVision:
    hexes: set[Hex] = field(default_factory=set)
    revealed_icons: set[int] = field(default_factory=set)  # hidden icons found by scouts
    scouted: set[Hex] = field(default_factory=set)  # hexes in range of the player's scouts
    round: int = 0


def vision_area(
    world: World, player: Player, start: Hex, vision_range: float, blocked: set[Hex] | frozenset = frozenset()
) -> set[Hex]:
    """Every hex visible from `start` with the given range, using the player's terrain costs.
    `blocked` hexes (vision-blocking icons the player does not own) count as impassable."""
    if vision_range < 0:
        return {start}
    best: dict[Hex, float] = {start: 0.0}
    heap: list[tuple[float, Hex]] = [(0.0, start)]
    eps = 1e-9
    while heap:
        spent, h = heapq.heappop(heap)
        if spent > best.get(h, float("inf")) + eps:
            continue
        if h == start:
            past = 0.0  # the icon's own hex is free
        else:
            past = IMPASSABLE if h in blocked else terrain_cost(world, player, world.terrain_at(*h))
            if past >= IMPASSABLE:
                continue  # seen, but nothing can be seen past it
        total = spent + past
        if total > vision_range + eps:
            continue
        for n in neighbours(world, *h):
            if total < best.get(n, float("inf")) - eps:
                best[n] = total
                heapq.heappush(heap, (total, n))
    return set(best)


def player_vision(world: World, player: Player, library: dict[str, IconType] | None = None) -> PlayerVision:
    library = library or {}
    out = PlayerVision(round=world.round)
    scout_areas: list[set[Hex]] = []
    blocked = {(i.col, i.row) for i in world.icons if player.id not in i.owners and blocks_vision(world, i, library)}
    for icon in world.icons:
        if player.id not in icon.owners or not world.in_bounds(icon.col, icon.row):
            continue
        start = (icon.col, icon.row)
        out.hexes.add(start)  # players always see the hexes of icons they own
        t = resolve_type(world, library, icon.type_id)
        if t is None or not (t.gives_vision or t.reveals_hidden):
            continue
        area = vision_area(world, player, start, player.vision + effective_vision_bonus(world, icon, library), blocked)
        if t.gives_vision:
            out.hexes |= area
        if t.reveals_hidden:
            scout_areas.append(area)
    if scout_areas:
        out.scouted = set().union(*scout_areas)
        out.revealed_icons = {i.id for i in world.icons if (i.col, i.row) in out.scouted}
    return out


def calculate_vision(world: World, library: dict[str, IconType] | None = None, player_ids=None) -> None:
    """Recalculate vision for every player (or only the given ones) and store it in world.vision."""
    for p in world.players:
        if player_ids is None or p.id in player_ids:
            world.vision[p.id] = player_vision(world, p, library)
    known = {p.id for p in world.players}
    for pid in list(world.vision):
        if pid not in known:
            del world.vision[pid]


# ---- who sees what ------------------------------------------------------------------
def icon_seen_by(world: World, icon, player_id: str, vision: PlayerVision | None) -> bool:
    """Visible icons in vision, hidden icons the player owns, hidden icons their scouts found."""
    if player_id in icon.owners:
        return True
    if vision is None:
        return False
    if icon.hidden:
        return icon.id in vision.revealed_icons
    return (icon.col, icon.row) in vision.hexes


def owners_shown_to(world: World, icon, player_id: str | None, library: dict[str, IconType] | None = None) -> list[str]:
    """The owner ids whose names a viewer sees on an icon. The GM (None) sees all.
    A player sees owners only on types with show_owners on, and always their own name."""
    if player_id is None:
        return list(icon.owners)
    t = resolve_type(world, library or {}, icon.type_id)
    if t is not None and t.show_owners:
        return list(icon.owners)
    return [o for o in icon.owners if o == player_id]
