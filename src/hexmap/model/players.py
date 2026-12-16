"""Players: name, colour, vision, terrain cost overrides and free-form variables,
plus the undoable actions that add, edit and delete them."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field

from hexmap.model.actions import Action
from hexmap.model.world import World

PLAYERS = "players"  # players changed: refresh player lists and owner names
COST_CHOICES = (0.5, 1, 2, 3, 4, 5, 99)  # plus "default", which means no override
IMPASSABLE = 99
VISION_MIN = 0

DEFAULT_COLOURS = (
    "#E63946", "#457B9D", "#F4A261", "#2A9D8F", "#9B5DE5", "#F15BB5", "#00BBF9", "#8AC926",
    "#FFCA3A", "#6A4C93", "#FF7F11", "#1982C4",
)


@dataclass
class Player:
    id: str
    name: str
    color: str = "#E63946"
    vision: int = 3
    terrain_costs: dict[str, float] = field(default_factory=dict)  # terrain id -> cost override
    variables: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict, fallback_id: str = "") -> "Player":
        costs = {}
        for k, v in (data.get("terrain_costs") or {}).items():
            try:
                costs[str(k)] = float(v)
            except (TypeError, ValueError):
                pass
        try:
            vision = int(data.get("vision", 3))
        except (TypeError, ValueError):
            vision = 3
        return cls(
            id=str(data.get("id") or fallback_id),
            name=str(data.get("name") or fallback_id or "Player"),
            color=str(data.get("color", "#E63946")),
            vision=max(VISION_MIN, vision),
            terrain_costs=costs,
            variables={str(k): str(v) for k, v in (data.get("variables") or {}).items()},
        )

    def copy(self) -> "Player":
        return copy.deepcopy(self)


def players_from_list(items: list) -> list[Player]:
    out: list[Player] = []
    for n, d in enumerate(items or []):
        if isinstance(d, Player):
            out.append(d)
        elif isinstance(d, dict):
            out.append(Player.from_dict(d, fallback_id=f"p{n + 1}"))
    # ids must be unique; repair damaged files rather than refuse them
    seen: set[str] = set()
    for p in out:
        if p.id in seen or not p.id:
            p.id = next_player_id_from(seen)
        seen.add(p.id)
    return out


def next_player_id_from(taken) -> str:
    n = 1
    while f"p{n}" in taken:
        n += 1
    return f"p{n}"


def next_player_id(world: World) -> str:
    return next_player_id_from({p.id for p in world.players})


def player_by_id(world: World, player_id: str) -> Player | None:
    for p in world.players:
        if p.id == player_id:
            return p
    return None


def name_taken(world: World, name: str, except_id: str | None = None) -> bool:
    key = name.strip().casefold()
    return any(p.name.strip().casefold() == key and p.id != except_id for p in world.players)


def next_colour(world: World) -> str:
    used = {p.color.upper() for p in world.players}
    for c in DEFAULT_COLOURS:
        if c.upper() not in used:
            return c
    return DEFAULT_COLOURS[len(world.players) % len(DEFAULT_COLOURS)]


def terrain_cost(world: World, player: Player, terrain_id: str) -> float:
    """The player's cost to see past a hex of this terrain."""
    if terrain_id in player.terrain_costs:
        return player.terrain_costs[terrain_id]
    t = world.terrain_types.get(terrain_id)
    if t is None:
        from hexmap.model.terrain import CORRUPTED_ID

        t = world.terrain_types[CORRUPTED_ID]
        if CORRUPTED_ID in player.terrain_costs:
            return player.terrain_costs[CORRUPTED_ID]
    return t.vision_cost


def icons_owned_by_count(world: World, player_id: str) -> int:
    return sum(1 for i in world.icons if player_id in i.owners)


class DuplicateNameError(ValueError):
    pass


class AddPlayerAction(Action):
    label = "Add player"
    affects = frozenset({PLAYERS})

    def __init__(self, player: Player) -> None:
        self.player = player.copy()

    def apply(self, world: World) -> None:
        if name_taken(world, self.player.name):
            raise DuplicateNameError(f"There is already a player called {self.player.name}")
        if player_by_id(world, self.player.id) is not None:
            raise ValueError(f"Player id {self.player.id} is already used")
        world.players.append(self.player.copy())

    def revert(self, world: World) -> None:
        world.players = [p for p in world.players if p.id != self.player.id]
        world.vision.pop(self.player.id, None)


class EditPlayerAction(Action):
    label = "Edit player"
    affects = frozenset({PLAYERS})

    def __init__(self, player: Player) -> None:
        self.player = player.copy()
        self._old: Player | None = None

    def apply(self, world: World) -> None:
        if name_taken(world, self.player.name, except_id=self.player.id):
            raise DuplicateNameError(f"There is already a player called {self.player.name}")
        for n, p in enumerate(world.players):
            if p.id == self.player.id:
                self._old = p
                world.players[n] = self.player.copy()
                return
        raise KeyError(self.player.id)

    def revert(self, world: World) -> None:
        for n, p in enumerate(world.players):
            if p.id == self.player.id:
                world.players[n] = self._old
                return


class DeletePlayerAction(Action):
    """Delete a player and remove their ownership from every icon, as one step."""

    label = "Delete player"
    affects = frozenset({PLAYERS, "icons"})

    def __init__(self, player_id: str) -> None:
        self.player_id = player_id
        self._index = -1
        self._player: Player | None = None
        self._owners: dict[int, list[str]] = {}
        self._vision = None
        self._memory = None

    def apply(self, world: World) -> None:
        for n, p in enumerate(world.players):
            if p.id == self.player_id:
                self._index, self._player = n, p
                break
        else:
            raise KeyError(self.player_id)
        del world.players[self._index]
        self._owners = {}
        for icon in world.icons:
            if self.player_id in icon.owners:
                self._owners[icon.id] = list(icon.owners)
                icon.owners = [o for o in icon.owners if o != self.player_id]
        self._vision = world.vision.pop(self.player_id, None)
        self._memory = world.memory.pop(self.player_id, None)

    def revert(self, world: World) -> None:
        world.players.insert(self._index, self._player)
        for icon in world.icons:
            if icon.id in self._owners:
                icon.owners = list(self._owners[icon.id])
        if self._vision is not None:
            world.vision[self.player_id] = self._vision
        if self._memory is not None:
            world.memory[self.player_id] = self._memory
