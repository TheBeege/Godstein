"""Undoable actions for icons and icon types. They go through the same History as
every other change, so undo/redo and autosave cover them."""

from __future__ import annotations

import copy
from typing import Iterable

from hexmap.model.actions import Action
from hexmap.model.icons import IconType, icon_by_id
from hexmap.model.world import Icon, World

ICONS = "icons"  # icons changed: redraw them, but the terrain image is still good

EDITABLE_FIELDS = ("type_id", "name", "notes", "hidden", "owners", "vision_bonus", "blocks_vision")


def _embed(world: World, icon_type: IconType | None) -> bool:
    """Keep a copy of a type in the world. Returns True if it was added."""
    if icon_type is None or icon_type.id in world.icon_types:
        return False
    world.icon_types[icon_type.id] = icon_type.copy()
    return True


class IconAction(Action):
    affects = frozenset({ICONS})


class PlaceIconAction(IconAction):
    label = "Place icon"

    def __init__(self, icon: Icon, icon_type: IconType | None = None) -> None:
        self.icon = copy.deepcopy(icon)
        self.icon_type = icon_type
        self._added_type = False

    def apply(self, world: World) -> None:
        if icon_by_id(world, self.icon.id) is not None:
            raise ValueError(f"Icon id {self.icon.id} is already used")
        world.icons.append(copy.deepcopy(self.icon))
        self._added_type = _embed(world, self.icon_type)

    def revert(self, world: World) -> None:
        world.icons = [i for i in world.icons if i.id != self.icon.id]
        if self._added_type:
            world.icon_types.pop(self.icon_type.id, None)


class DeleteIconsAction(IconAction):
    def __init__(self, icon_ids: Iterable[int]) -> None:
        self.ids = set(icon_ids)
        self.label = "Delete icon" if len(self.ids) == 1 else "Delete icons"
        self._old: list[Icon] = []

    def apply(self, world: World) -> None:
        self._old = list(world.icons)
        world.icons = [i for i in world.icons if i.id not in self.ids]

    def revert(self, world: World) -> None:
        world.icons = list(self._old)


class MoveIconAction(IconAction):
    label = "Move icon"

    def __init__(self, icon_id: int, col: int, row: int) -> None:
        self.icon_id, self.col, self.row = icon_id, col, row
        self._old: tuple[int, int] | None = None

    def apply(self, world: World) -> None:
        if not world.in_bounds(self.col, self.row):
            raise ValueError("Cannot move an icon off the map")
        icon = icon_by_id(world, self.icon_id)
        self._old = (icon.col, icon.row)
        icon.col, icon.row = self.col, self.row

    def revert(self, world: World) -> None:
        icon = icon_by_id(world, self.icon_id)
        icon.col, icon.row = self._old


class EditIconAction(IconAction):
    """Change any of an icon's fields. Changing the type keeps everything else.
    Pass the new IconType as icon_type when changing type_id, so the world keeps a copy."""

    def __init__(self, icon_id: int, label: str = "Edit icon", icon_type: IconType | None = None, **changes) -> None:
        unknown = set(changes) - set(EDITABLE_FIELDS)
        if unknown:
            raise ValueError(f"Unknown icon fields: {sorted(unknown)}")
        self.icon_id = icon_id
        self.label = label
        self.changes = copy.deepcopy(changes)
        self.icon_type = icon_type
        self._old: dict = {}
        self._added_type = False

    def apply(self, world: World) -> None:
        icon = icon_by_id(world, self.icon_id)
        self._old = {k: copy.deepcopy(getattr(icon, k)) for k in self.changes}
        for k, v in self.changes.items():
            setattr(icon, k, copy.deepcopy(v))
        self._added_type = _embed(world, self.icon_type)

    def revert(self, world: World) -> None:
        icon = icon_by_id(world, self.icon_id)
        for k, v in self._old.items():
            setattr(icon, k, copy.deepcopy(v))
        if self._added_type:
            world.icon_types.pop(self.icon_type.id, None)


def set_hidden(icon: Icon, hidden: bool) -> EditIconAction:
    return EditIconAction(icon.id, "Hide icon" if hidden else "Show icon", hidden=hidden)


def change_type(icon: Icon, icon_type: IconType) -> EditIconAction:
    return EditIconAction(icon.id, "Change icon type", icon_type=icon_type, type_id=icon_type.id)


def add_owner(icon: Icon, player_id: str) -> EditIconAction:
    owners = list(icon.owners)
    if player_id not in owners:
        owners.append(player_id)
    return EditIconAction(icon.id, "Add owner", owners=owners)


def remove_owner(icon: Icon, player_id: str) -> EditIconAction:
    return EditIconAction(icon.id, "Remove owner", owners=[o for o in icon.owners if o != player_id])


class RemovePlayerOwnershipAction(IconAction):
    """Remove one player from the owners of every icon. Stage 4 uses this when a
    player is deleted, as part of the same undo step."""

    label = "Remove ownership"

    def __init__(self, player_id: str) -> None:
        self.player_id = player_id
        self._old: dict[int, list[str]] = {}

    def apply(self, world: World) -> None:
        self._old = {}
        for icon in world.icons:
            if self.player_id in icon.owners:
                self._old[icon.id] = list(icon.owners)
                icon.owners = [o for o in icon.owners if o != self.player_id]

    def revert(self, world: World) -> None:
        for icon in world.icons:
            if icon.id in self._old:
                icon.owners = list(self._old[icon.id])


class SetIconTypeAction(IconAction):
    """Add or replace this world's copy of an icon type (its settings and image)."""

    label = "Edit icon type"

    def __init__(self, icon_type: IconType) -> None:
        self.icon_type = icon_type.copy()
        self._old: IconType | None = None
        self._had = False

    def apply(self, world: World) -> None:
        self._had = self.icon_type.id in world.icon_types
        self._old = world.icon_types.get(self.icon_type.id)
        world.icon_types[self.icon_type.id] = self.icon_type.copy()

    def revert(self, world: World) -> None:
        if self._had:
            world.icon_types[self.icon_type.id] = self._old
        else:
            world.icon_types.pop(self.icon_type.id, None)
