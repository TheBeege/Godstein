"""Terrain types. The defaults are data (data/terrain_types.json), not code."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from importlib import resources

OCEAN_ID = "ocean"
CORRUPTED_ID = "corrupted"


@dataclass
class TerrainType:
    id: str
    name: str
    color: str
    pattern: str | None
    vision_cost: float
    protected: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TerrainType":
        return cls(
            id=str(data["id"]),
            name=str(data.get("name", data["id"])),
            color=str(data.get("color", "#FF00FF")),
            pattern=data.get("pattern"),
            vision_cost=float(data.get("vision_cost", 1)),
            protected=bool(data.get("protected", False)),
        )


def default_terrain_types() -> dict[str, TerrainType]:
    """Return a fresh, ordered copy of the built-in terrain types."""
    text = resources.files("hexmap.data").joinpath("terrain_types.json").read_text("utf-8")
    items = json.loads(text)["terrain_types"]
    types = {t.id: t for t in (TerrainType.from_dict(d) for d in items)}
    ensure_corrupted(types)
    return types


def ensure_corrupted(types: dict[str, TerrainType]) -> TerrainType:
    """Corrupted land must always exist and is always protected."""
    corrupted = types.get(CORRUPTED_ID)
    if corrupted is None:
        corrupted = TerrainType(CORRUPTED_ID, "Corrupted land", "#4A4446", "jagged_cracks", 3, True)
        types[CORRUPTED_ID] = corrupted
    corrupted.protected = True
    return corrupted
