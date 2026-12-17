"""Icon types, the icons folder, and helpers for placed icons and their owners.

An icon type is an image file plus a small JSON settings file in an icons folder:

    icons/town.svg
    icons/town.json   {"name": "Town", "shape": "square", "hidden_by_default": false,
                       "gives_vision": true, "show_owners": true, "vision_bonus": 0}

The built-in types live in the package (hexmap/data/icons). The GM's own types live
in the user icons folder (see user_icons_dir) and replace built-in types with the
same id. The id of a type is the settings file's name without ".json".

When a world uses a type, a copy of it (image included) is kept in the world, so the
world opens the same on another computer.

Owners are stored on each icon as a list of player ids (strings). Players arrive in
stage 4; until then the helpers here read whatever is in world.players, accepting
either dicts or objects with id, name and color.
"""

from __future__ import annotations

import base64
import copy
import json
import math
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from hexmap.model.app_settings import config_dir

SHAPES = ("square", "circle", "triangle", "hexagon")
IMAGE_EXTENSIONS = (".svg", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")


@dataclass
class IconType:
    id: str
    name: str
    shape: str = "square"
    hidden_by_default: bool = False
    gives_vision: bool = True
    show_owners: bool = True
    vision_bonus: float = 0.0
    reveals_hidden: bool = False  # scouts: reveal every icon in range, hidden ones too
    blocks_vision: bool = False  # non-owners cannot see past the icon's hex
    order: int = 1000
    image_name: str | None = None  # file name of the image, for example "town.svg"
    image_data: bytes | None = field(default=None, repr=False)

    def copy(self) -> "IconType":
        return copy.deepcopy(self)

    # ---- the settings file ---------------------------------------------------------
    def settings_dict(self) -> dict:
        return {
            "name": self.name,
            "shape": self.shape,
            "image": self.image_name,
            "hidden_by_default": self.hidden_by_default,
            "gives_vision": self.gives_vision,
            "show_owners": self.show_owners,
            "vision_bonus": self.vision_bonus,
            "reveals_hidden": self.reveals_hidden,
            "blocks_vision": self.blocks_vision,
            "order": self.order,
        }

    @classmethod
    def from_settings(
        cls, type_id: str, data: dict, image_name: str | None = None, image_data: bytes | None = None
    ) -> "IconType":
        shape = str(data.get("shape", "square")).lower()
        if shape not in SHAPES:
            shape = "square"
        try:
            bonus = float(data.get("vision_bonus", 0) or 0)
        except (TypeError, ValueError):
            bonus = 0.0
        try:
            order = int(data.get("order", 1000))
        except (TypeError, ValueError):
            order = 1000
        return cls(
            id=str(type_id),
            name=str(data.get("name") or type_id),
            shape=shape,
            hidden_by_default=bool(data.get("hidden_by_default", False)),
            # By default square and hexagon icons give vision; circles and triangles do not.
            gives_vision=bool(data.get("gives_vision", shape in ("square", "hexagon"))),
            show_owners=bool(data.get("show_owners", shape in ("square", "hexagon"))),
            vision_bonus=bonus,
            reveals_hidden=bool(data.get("reveals_hidden", False)),
            blocks_vision=bool(data.get("blocks_vision", False)),
            order=order,
            image_name=image_name if image_name is not None else data.get("image"),
            image_data=image_data,
        )

    # ---- inside a world file -------------------------------------------------------
    def to_dict(self) -> dict:
        d = self.settings_dict()
        d["id"] = self.id
        d["image_data"] = base64.b64encode(self.image_data).decode("ascii") if self.image_data else None
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "IconType":
        raw = data.get("image_data")
        try:
            image = base64.b64decode(raw) if raw else None
        except (ValueError, TypeError):
            image = None
        return cls.from_settings(str(data["id"]), data, data.get("image"), image)


# ---- icons folders ---------------------------------------------------------------------
def builtin_icons_dir() -> Path:
    return Path(str(resources.files("hexmap.data").joinpath("icons")))


def user_icons_dir() -> Path:
    return config_dir() / "icons"


def _find_image(folder: Path, type_id: str, named: str | None) -> Path | None:
    if named:
        p = folder / named
        if p.is_file():
            return p
    for ext in IMAGE_EXTENSIONS:
        p = folder / f"{type_id}{ext}"
        if p.is_file():
            return p
    return None


def load_icon_folder(folder: Path) -> tuple[dict[str, IconType], list[str]]:
    """Read every *.json settings file in a folder. Returns the types and any problems.
    A type whose image is missing is still loaded; it is drawn as an empty hexagon."""
    types: dict[str, IconType] = {}
    problems: list[str] = []
    if not folder.is_dir():
        return types, problems
    for settings in sorted(folder.glob("*.json")):
        type_id = settings.stem
        try:
            data = json.loads(settings.read_text("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as exc:
            problems.append(f"{settings.name}: {exc}")
            continue
        image = _find_image(folder, type_id, data.get("image"))
        image_data = None
        if image is not None:
            try:
                image_data = image.read_bytes()
            except OSError as exc:
                problems.append(f"{image.name}: {exc}")
        else:
            problems.append(f"{settings.name}: image not found")
        types[type_id] = IconType.from_settings(
            type_id, data, image.name if image else data.get("image"), image_data
        )
    return types, problems


def sort_types(types: dict[str, IconType]) -> dict[str, IconType]:
    return dict(sorted(types.items(), key=lambda kv: (kv[1].order, kv[1].name.lower())))


def load_library(user_dir: Path | None = None) -> tuple[dict[str, IconType], list[str]]:
    """Built-in types, then the GM's own folder, which wins for the same id."""
    types, problems = load_icon_folder(builtin_icons_dir())
    custom, more = load_icon_folder(user_dir or user_icons_dir())
    types.update(custom)
    return sort_types(types), problems + more


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return s or "icon"


def unique_type_id(name: str, taken) -> str:
    base = slugify(name)
    tid, n = base, 2
    while tid in taken:
        tid, n = f"{base}_{n}", n + 1
    return tid


def write_icon_type(folder: Path, icon_type: IconType) -> None:
    """Save a type as an image file and a settings file in an icons folder."""
    folder.mkdir(parents=True, exist_ok=True)
    if icon_type.image_data:
        ext = Path(icon_type.image_name or "").suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            ext = ".png"
        icon_type.image_name = f"{icon_type.id}{ext}"
        (folder / icon_type.image_name).write_bytes(icon_type.image_data)
    (folder / f"{icon_type.id}.json").write_text(json.dumps(icon_type.settings_dict(), indent=2) + "\n", "utf-8")


def merged_types(world, library: dict[str, IconType]) -> dict[str, IconType]:
    """All types the GM can use in this world: the library, with the world's own copies
    taking precedence, plus types only this world has."""
    out = dict(library)
    out.update(world.icon_types)
    return sort_types(out)


def resolve_type(world, library: dict[str, IconType], type_id: str) -> IconType | None:
    return world.icon_types.get(type_id) or library.get(type_id)


def embed_used_types(world, library: dict[str, IconType]) -> None:
    """Make sure the world holds a copy of every type its icons use."""
    for icon in world.icons:
        if icon.type_id not in world.icon_types and icon.type_id in library:
            world.icon_types[icon.type_id] = library[icon.type_id].copy()


# ---- placed icons ------------------------------------------------------------------------
def icon_by_id(world, icon_id: int):
    for icon in world.icons:
        if icon.id == icon_id:
            return icon
    return None


def icons_at(world, col: int, row: int) -> list:
    return [i for i in world.icons if i.col == col and i.row == row]


def icons_by_hex(world) -> dict[tuple[int, int], list]:
    out: dict[tuple[int, int], list] = {}
    for icon in world.icons:
        out.setdefault((icon.col, icon.row), []).append(icon)
    return out


def next_icon_id(world) -> int:
    """An id no placed icon has and no player remembers, so a new icon is never
    mistaken for a deleted one in map memory."""
    used = max((i.id for i in world.icons), default=0)
    for rounds in getattr(world, "memory", {}).values():
        for hexes in rounds.values():
            for _terrain, snaps in hexes.values():
                for snap in snaps:
                    try:
                        used = max(used, int(snap.get("id", 0)))
                    except (TypeError, ValueError, AttributeError):
                        pass
    # ...nor one an earlier round's snapshot or a placement run had, so comparing
    # rounds and taking back a placement run never confuse two icons
    for snap in getattr(world, "snapshots", {}).values():
        used = max([used] + [i.id for i in snap.icons])
    for run in getattr(world, "placement_runs", []):
        used = max([used] + list(run.icon_ids))
    return used + 1


def effective_vision_bonus(world, icon, library: dict[str, IconType] | None = None) -> float:
    if icon.vision_bonus is not None:
        return icon.vision_bonus
    t = resolve_type(world, library or {}, icon.type_id)
    return t.vision_bonus if t else 0.0


def blocks_vision(world, icon, library: dict[str, IconType] | None = None) -> bool:
    if icon.blocks_vision is not None:
        return icon.blocks_vision
    t = resolve_type(world, library or {}, icon.type_id)
    return bool(t and t.blocks_vision)


def gives_vision(world, icon, library: dict[str, IconType] | None = None) -> bool:
    t = resolve_type(world, library or {}, icon.type_id)
    return bool(t and t.gives_vision)


# ---- owners -----------------------------------------------------------------------------
def _get(p, key, default=None):
    return p.get(key, default) if isinstance(p, dict) else getattr(p, key, default)


def player_info(world, player_id: str) -> tuple[str, str] | None:
    """(name, colour) of a player id, or None if there is no such player."""
    for p in world.players:
        if str(_get(p, "id")) == str(player_id):
            return str(_get(p, "name", player_id)), str(_get(p, "color", "#FFFFFF"))
    return None


def player_choices(world) -> list[tuple[str, str, str]]:
    """(id, name, colour) for every player, in order."""
    return [
        (str(_get(p, "id")), str(_get(p, "name", "")), str(_get(p, "color", "#FFFFFF")))
        for p in world.players
        if _get(p, "id") is not None
    ]


def icons_owned_by(world, player_id: str) -> list:
    return [i for i in world.icons if player_id in i.owners]


# ---- arranging several icons in one hex ------------------------------------------------
ICON_AREA_W = 1.3  # the box inside a hex used for icons, in hex sizes
ICON_AREA_H = 1.0
ICON_AREA_DY = -0.18  # icons sit slightly above centre, leaving room for coordinates
ICON_FILL = 0.78  # icon size as a share of its grid cell


def icon_slots(n: int) -> tuple[float, list[tuple[float, float]]]:
    """Arrange n icons in a small grid inside a hex so they never overlap.
    Returns the cell size and each icon's centre offset, in units of the hex size."""
    if n <= 0:
        return 0.0, []
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    cell = min(ICON_AREA_W / cols, ICON_AREA_H / rows, 0.95)
    slots = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        x = (c - (in_row - 1) / 2) * cell
        y = (r - (rows - 1) / 2) * cell + ICON_AREA_DY
        slots.append((x, y))
    return cell, slots
