"""The single action system. Every change to a world is an Action pushed onto a
History, so undo/redo (and, from stage 2, autosave) cover every feature."""

from __future__ import annotations

from typing import Callable, Iterable

from hexmap.model.geometry import Orientation
from hexmap.model.world import Icon, World, Wrap

# What an action touched, so views redraw only what they must.
MAP = "map"  # terrain or geometry changed: the map image must be redrawn
ROUND = "round"
SETTINGS = "settings"


class Action:
    label = "Change"
    affects: frozenset[str] = frozenset({MAP})

    def apply(self, world: World) -> None:
        raise NotImplementedError

    def revert(self, world: World) -> None:
        raise NotImplementedError


class CompoundAction(Action):
    """Several actions done and undone as one step."""

    def __init__(self, label: str, actions: Iterable[Action]) -> None:
        self.label = label
        self.actions = list(actions)
        self.affects = frozenset().union(*(a.affects for a in self.actions))

    def apply(self, world: World) -> None:
        for a in self.actions:
            a.apply(world)

    def revert(self, world: World) -> None:
        for a in reversed(self.actions):
            a.revert(world)


class ResizeAction(Action):
    label = "Resize map"

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self._old: tuple[int, int, list[str], list[Icon]] | None = None

    def apply(self, world: World) -> None:
        self._old = (world.width, world.height, list(world.grid), list(world.icons))
        world.resize(self.width, self.height)

    def revert(self, world: World) -> None:
        assert self._old is not None
        world.width, world.height, grid, icons = self._old
        world.grid, world.icons = list(grid), list(icons)


class SetOrientationAction(Action):
    label = "Switch hex orientation"

    def __init__(self, orientation: Orientation) -> None:
        self.orientation = orientation
        self._old: Orientation | None = None

    def apply(self, world: World) -> None:
        self._old = world.orientation
        world.orientation = self.orientation

    def revert(self, world: World) -> None:
        assert self._old is not None
        world.orientation = self._old


class SetWrapAction(Action):
    label = "Change wrap-around"

    def __init__(self, wrap: Wrap) -> None:
        self.wrap = wrap
        self._old: Wrap | None = None

    def apply(self, world: World) -> None:
        self._old = world.wrap
        world.wrap = self.wrap

    def revert(self, world: World) -> None:
        assert self._old is not None
        world.wrap = self._old


class SetRoundAction(Action):
    label = "Change round"
    affects = frozenset({ROUND})

    def __init__(self, round_number: int) -> None:
        if round_number < 1:
            raise ValueError("Round must be 1 or higher")
        self.round = round_number
        self._old: int | None = None

    def apply(self, world: World) -> None:
        self._old = world.round
        world.round = self.round

    def revert(self, world: World) -> None:
        assert self._old is not None
        world.round = self._old


class SetTerrainAction(Action):
    """Set many hexes to one terrain as one step (painting UI arrives in stage 2)."""

    label = "Paint terrain"

    def __init__(self, hexes: Iterable[tuple[int, int]], terrain_id: str) -> None:
        self.hexes = list(dict.fromkeys(hexes))
        self.terrain_id = terrain_id
        self._old: list[str] = []

    def apply(self, world: World) -> None:
        self._old = [world.terrain_at(c, r) for c, r in self.hexes]
        for c, r in self.hexes:
            world.set_terrain_at(c, r, self.terrain_id)

    def revert(self, world: World) -> None:
        for (c, r), old in zip(self.hexes, self._old):
            world.set_terrain_at(c, r, old)


class SetSettingsAction(Action):
    label = "Change world settings"
    affects = frozenset({SETTINGS, MAP})

    def __init__(self, settings) -> None:
        self.settings = settings.copy()
        self._old = None

    def apply(self, world: World) -> None:
        self._old = world.settings
        world.settings = self.settings.copy()

    def revert(self, world: World) -> None:
        world.settings = self._old


Listener = Callable[[frozenset], None]


class History:
    """Undo/redo stack for one world. Holds at least `limit` steps (default 200)."""

    def __init__(self, world: World, limit: int = 200) -> None:
        self.world = world
        self.limit = max(100, limit)
        self._undo: list[Action] = []
        self._redo: list[Action] = []
        self._listeners: list[Listener] = []
        self._clean_marker: Action | None = None  # last action at save time
        self._clean_lost = False  # the saved state fell off the stack
        self.changes = 0  # count of changes since creation; autosave watches it

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _notify(self, affects: frozenset) -> None:
        self.changes += 1
        for fn in list(self._listeners):
            fn(affects)

    def push(self, action: Action) -> None:
        action.apply(self.world)
        self._undo.append(action)
        if self._redo and self._clean_marker in self._redo:
            self._clean_lost = True
        self._redo.clear()
        if len(self._undo) > self.limit:
            dropped = self._undo.pop(0)
            if dropped is self._clean_marker:
                self._clean_lost = True
        self._notify(action.affects)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> str | None:
        return self._undo[-1].label if self._undo else None

    def redo_label(self) -> str | None:
        return self._redo[-1].label if self._redo else None

    def undo(self) -> bool:
        if not self._undo:
            return False
        action = self._undo.pop()
        action.revert(self.world)
        self._redo.append(action)
        self._notify(action.affects)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        action = self._redo.pop()
        action.apply(self.world)
        self._undo.append(action)
        self._notify(action.affects)
        return True

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._clean_marker = None
        self._clean_lost = False

    def mark_clean(self) -> None:
        self._clean_marker = self._undo[-1] if self._undo else None
        self._clean_lost = False

    @property
    def is_dirty(self) -> bool:
        if self._clean_lost:
            return True
        current = self._undo[-1] if self._undo else None
        return current is not self._clean_marker
