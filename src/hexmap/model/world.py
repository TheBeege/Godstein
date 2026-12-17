"""The world: map grid, terrain types, icons, players, round and settings."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field, fields
from enum import Enum

from hexmap.model.geometry import Orientation
from hexmap.model.terrain import CORRUPTED_ID, OCEAN_ID, TerrainType, default_terrain_types

MIN_SIZE = 10
MAX_SIZE = 300
DEFAULT_WIDTH = 100
DEFAULT_HEIGHT = 75


class Wrap(str, Enum):
    OFF = "off"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    BOTH = "both"

    @property
    def label(self) -> str:
        return {
            Wrap.OFF: "Off",
            Wrap.HORIZONTAL: "Left to right",
            Wrap.VERTICAL: "Top to bottom",
            Wrap.BOTH: "Both",
        }[self]

    @property
    def horizontal(self) -> bool:
        return self in (Wrap.HORIZONTAL, Wrap.BOTH)

    @property
    def vertical(self) -> bool:
        return self in (Wrap.VERTICAL, Wrap.BOTH)


@dataclass
class WorldSettings:
    """Per-world settings. New worlds copy them from the app-wide defaults."""

    map_memory: bool = True
    patterns_enabled: bool = True
    vision_max: int = 15
    autosave_minutes: int = 5
    autosave_keep: int = 5
    export_px_per_hex: int = 48
    export_format: str = "png"  # "png", "pdf" or "jpg"
    export_folder: str = ""  # where End round and Export all write; asked for the first time

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "WorldSettings":
        data = data or {}
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def copy(self) -> "WorldSettings":
        return copy.deepcopy(self)


@dataclass
class Icon:
    """A placed icon. `owners` holds player ids; `vision_bonus` None means the icon
    type's bonus is used. See hexmap.model.icons for types and helpers."""

    id: int
    type_id: str
    col: int
    row: int
    name: str = ""
    notes: str = ""
    hidden: bool = False
    owners: list[str] = field(default_factory=list)
    vision_bonus: float | None = None
    blocks_vision: bool | None = None  # None: use the icon type's setting

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Icon":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def validate_size(width: int, height: int) -> None:
    for name, v in (("width", width), ("height", height)):
        if not (MIN_SIZE <= v <= MAX_SIZE):
            raise ValueError(f"Map {name} must be between {MIN_SIZE} and {MAX_SIZE}, got {v}")


class World:
    def __init__(
        self,
        width: int = DEFAULT_WIDTH,
        height: int = DEFAULT_HEIGHT,
        orientation: Orientation = Orientation.FLAT,
        wrap: Wrap = Wrap.OFF,
        settings: WorldSettings | None = None,
        terrain_types: dict[str, TerrainType] | None = None,
    ) -> None:
        validate_size(width, height)
        self.width = width
        self.height = height
        self.orientation = orientation
        self.wrap = wrap
        self.round = 0  # round 0 is the starting setup: the first maps show initial placements
        self.name = "New world"
        self.settings = settings.copy() if settings else WorldSettings()
        self.terrain_types = terrain_types if terrain_types is not None else default_terrain_types()
        fill = OCEAN_ID if OCEAN_ID in self.terrain_types else CORRUPTED_ID
        self.grid: list[str] = [fill] * (width * height)
        self.icons: list[Icon] = []
        self.icon_types: dict = {}  # id -> IconType: copies of the icon types this world uses
        self.players: list = []  # hexmap.model.players.Player
        self.memory: dict = {}  # player id -> round -> {hex: (terrain, icon snapshots)}; see model.memory
        self.vision: dict = {}  # player id -> PlayerVision; derived, recalculated, not saved
        self.placement_rules: list = []  # hexmap.model.placement.PlacementRule: saved random events
        self.snapshots: dict = {}  # round -> hexmap.model.rounds.MapSnapshot: the map as that round ended
        self.placement_runs: list = []  # hexmap.model.rounds.PlacementRun: every random placement run
        self.hex_notes: dict[tuple[int, int], str] = {}  # GM-only notes; never shown to players
        self.pattern_images: dict[str, bytes] = {}  # copies of the pattern files this world uses
        self.extra: dict = {}  # data from newer files that this version does not use

    # ---- terrain -------------------------------------------------------------
    def in_bounds(self, col: int, row: int) -> bool:
        return 0 <= col < self.width and 0 <= row < self.height

    def terrain_at(self, col: int, row: int) -> str:
        return self.grid[row * self.width + col]

    def set_terrain_at(self, col: int, row: int, terrain_id: str) -> None:
        self.grid[row * self.width + col] = terrain_id

    def terrain_type_at(self, col: int, row: int) -> TerrainType:
        t = self.terrain_types.get(self.terrain_at(col, row))
        return t if t is not None else self.terrain_types[CORRUPTED_ID]

    # ---- resizing -----------------------------------------------------------
    def icons_outside(self, width: int, height: int) -> list[Icon]:
        return [i for i in self.icons if i.col >= width or i.row >= height]

    def notes_outside(self, width: int, height: int) -> list[tuple[int, int]]:
        return [h for h in self.hex_notes if h[0] >= width or h[1] >= height]

    def resize(self, width: int, height: int) -> None:
        """Add or remove columns/rows on the right and bottom only. New hexes are ocean."""
        validate_size(width, height)
        fill = OCEAN_ID if OCEAN_ID in self.terrain_types else CORRUPTED_ID
        new_grid = [fill] * (width * height)
        for r in range(min(height, self.height)):
            keep = min(width, self.width)
            new_grid[r * width : r * width + keep] = self.grid[r * self.width : r * self.width + keep]
        self.grid = new_grid
        self.icons = [i for i in self.icons if i.col < width and i.row < height]
        self.hex_notes = {h: t for h, t in self.hex_notes.items() if h[0] < width and h[1] < height}
        self.width, self.height = width, height
