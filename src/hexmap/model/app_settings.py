"""App-wide defaults used for new worlds, stored as JSON in the user's config folder."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from hexmap.model.geometry import Orientation
from hexmap.model.world import DEFAULT_HEIGHT, DEFAULT_WIDTH, WorldSettings, Wrap, validate_size


def config_dir() -> Path:
    override = os.environ.get("HEXMAP_CONFIG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Hexmap"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "hexmap"


@dataclass
class AppDefaults:
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    orientation: Orientation = Orientation.FLAT
    wrap: Wrap = Wrap.OFF
    world: WorldSettings = field(default_factory=WorldSettings)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["orientation"] = self.orientation.value
        d["wrap"] = self.wrap.value
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "AppDefaults":
        out = cls()
        try:
            w, h = int(data.get("width", out.width)), int(data.get("height", out.height))
            validate_size(w, h)
            out.width, out.height = w, h
        except (TypeError, ValueError):
            pass
        try:
            out.orientation = Orientation(data.get("orientation", out.orientation.value))
            out.wrap = Wrap(data.get("wrap", out.wrap.value))
        except ValueError:
            pass
        try:
            out.world = WorldSettings.from_dict(data.get("world"))
        except TypeError:
            pass
        return out


def defaults_path() -> Path:
    return config_dir() / "defaults.json"


def load_defaults() -> AppDefaults:
    try:
        return AppDefaults.from_dict(json.loads(defaults_path().read_text("utf-8")))
    except (OSError, ValueError, AttributeError):
        return AppDefaults()


def save_defaults(defaults: AppDefaults) -> None:
    path = defaults_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(defaults.to_dict(), indent=2), "utf-8")
