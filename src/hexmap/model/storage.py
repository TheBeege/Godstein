"""World files: one gzip-compressed JSON file per world (extension .hexworld).

Every file carries a format name and version. Older files are upgraded step by
step through MIGRATIONS when they are opened; files from a newer app version
are refused with a clear message instead of being half-read.
"""

from __future__ import annotations

import base64
import binascii
import gzip
import json
import os
import tempfile
import zlib
from pathlib import Path
from typing import Callable

from hexmap import __version__
from hexmap.model.geometry import Orientation
from hexmap.model.icons import IconType
from hexmap.model.memory import memory_from_doc, memory_to_doc
from hexmap.model.notes import notes_from_doc, notes_to_doc
from hexmap.model.placement import PlacementRule
from hexmap.model.players import players_from_list
from hexmap.model.rounds import PlacementRun, snapshots_from_doc, snapshots_to_doc
from hexmap.model.terrain import CORRUPTED_ID, TerrainType, ensure_corrupted
from hexmap.model.world import Icon, World, WorldSettings, Wrap, validate_size

FORMAT_NAME = "hexmap-world"
FORMAT_VERSION = 1
FILE_EXTENSION = ".hexworld"

# MIGRATIONS[n] upgrades a version-n document to version n+1.
MIGRATIONS: dict[int, Callable[[dict], dict]] = {}

_KNOWN_KEYS = {
    "format", "format_version", "app_version", "width", "height", "orientation", "wrap",
    "round", "settings", "terrain_types", "terrain_palette", "terrain_rows", "icons", "players", "pattern_images",
    "icon_types", "memory", "name", "placement_rules", "round_snapshots", "placement_runs",
    "hex_notes",
}


class WorldFileError(Exception):
    """The file cannot be opened as a world. The message is shown to the GM."""


def world_to_dict(world: World) -> dict:
    palette: list[str] = []
    index: dict[str, int] = {}
    rows = []
    for r in range(world.height):
        row = []
        for tid in world.grid[r * world.width : (r + 1) * world.width]:
            if tid not in index:
                index[tid] = len(palette)
                palette.append(tid)
            row.append(index[tid])
        rows.append(row)
    doc = dict(world.extra)
    doc.update(
        {
            "format": FORMAT_NAME,
            "format_version": FORMAT_VERSION,
            "app_version": __version__,
            "width": world.width,
            "height": world.height,
            "orientation": world.orientation.value,
            "wrap": world.wrap.value,
            "round": world.round,
            "settings": world.settings.to_dict(),
            "terrain_types": [t.to_dict() for t in world.terrain_types.values()],
            "terrain_palette": palette,
            "terrain_rows": rows,
            "icons": [i.to_dict() for i in world.icons],
            "icon_types": [t.to_dict() for t in world.icon_types.values()],
            "players": [p.to_dict() for p in world.players],
            "memory": memory_to_doc(world.memory),
            "name": world.name,
            "placement_rules": [r.to_dict() for r in world.placement_rules],
            "round_snapshots": snapshots_to_doc(world),
            "placement_runs": [r.to_dict() for r in world.placement_runs],
            "hex_notes": notes_to_doc(world.hex_notes),
            "pattern_images": {
                k: base64.b64encode(v).decode("ascii") for k, v in _used_patterns(world).items()
            },
        }
    )
    return doc


def _used_patterns(world: World) -> dict[str, bytes]:
    from hexmap.model.patterns import pattern_bytes

    out = {}
    for t in world.terrain_types.values():
        if t.pattern and t.pattern not in out:
            data = pattern_bytes(t.pattern, world.pattern_images)
            if data:
                out[t.pattern] = data
    return out


def upgrade(doc: dict) -> dict:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT_NAME:
        raise WorldFileError("This file is not a hexmap world.")
    version = doc.get("format_version")
    if not isinstance(version, int) or version < 1:
        raise WorldFileError("This world file has no valid format version.")
    if version > FORMAT_VERSION:
        raise WorldFileError(
            f"This world was saved by a newer version of the app (file format {version}; "
            f"this app reads up to {FORMAT_VERSION}). Update the app to open it."
        )
    while version < FORMAT_VERSION:
        doc = MIGRATIONS[version](doc)
        version += 1
        doc["format_version"] = version
    return doc


def world_from_dict(doc: dict) -> World:
    doc = upgrade(doc)
    try:
        width, height = int(doc["width"]), int(doc["height"])
        validate_size(width, height)
        types = {t.id: t for t in (TerrainType.from_dict(d) for d in doc.get("terrain_types", []))}
        ensure_corrupted(types)
        world = World(
            width,
            height,
            Orientation(doc.get("orientation", Orientation.FLAT.value)),
            Wrap(doc.get("wrap", Wrap.OFF.value)),
            WorldSettings.from_dict(doc.get("settings")),
            types,
        )
        world.round = max(0, int(doc.get("round", 0)))
        palette = [p if p in types else CORRUPTED_ID for p in doc["terrain_palette"]]
        rows = doc["terrain_rows"]
        if len(rows) != height or any(len(row) != width for row in rows):
            raise WorldFileError("The map data does not match the map size.")
        world.grid = [
            palette[i] if 0 <= i < len(palette) else CORRUPTED_ID for row in rows for i in row
        ]
        world.icons = [Icon.from_dict(i) for i in doc.get("icons", [])]
        world.icon_types = {t.id: t for t in (IconType.from_dict(d) for d in doc.get("icon_types", []))}
        world.players = players_from_list(doc.get("players", []))
        world.memory = memory_from_doc(doc.get("memory"))
        world.name = str(doc.get("name") or "")  # older files: the app uses the file name
        world.placement_rules = [PlacementRule.from_dict(r) for r in doc.get("placement_rules") or []]
        world.snapshots = snapshots_from_doc(doc.get("round_snapshots"))
        world.placement_runs = [PlacementRun.from_dict(r) for r in doc.get("placement_runs") or []]
        world.hex_notes = {h: t for h, t in notes_from_doc(doc.get("hex_notes")).items() if world.in_bounds(*h)}
        world.pattern_images = {
            k: base64.b64decode(v) for k, v in (doc.get("pattern_images") or {}).items()
        }
        world.extra = {k: v for k, v in doc.items() if k not in _KNOWN_KEYS}
    except WorldFileError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, zlib.error, binascii.Error) as exc:
        raise WorldFileError(f"The world file is damaged: {exc}") from exc
    return world


def save_world(world: World, path: str | os.PathLike) -> None:
    """Write atomically: a crash mid-save never leaves a half-written world."""
    path = Path(path)
    data = json.dumps(world_to_dict(world), separators=(",", ":")).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            with gzip.GzipFile(fileobj=fh, mode="wb", mtime=0) as gz:
                gz.write(data)
        os.chmod(tmp, _file_mode(path))  # mkstemp makes owner-only files
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _file_mode(path: Path) -> int:
    """Keep an existing file's permissions; give a new file the usual ones."""
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        umask = os.umask(0)
        os.umask(umask)
        return 0o666 & ~umask


def load_world(path: str | os.PathLike) -> World:
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise WorldFileError(f"Could not read the file: {exc.strerror or exc}") from exc
    try:
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorldFileError("This file is not a hexmap world, or it is damaged.") from exc
    return world_from_dict(doc)
