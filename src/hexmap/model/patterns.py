"""Terrain pattern image files.

Built-in tiles ship in hexmap/data/patterns. The GM adds more by putting image
files in the user patterns folder (see user_patterns_dir); a user file with the
same name as a built-in one replaces it. A pattern's id is its file name without
the extension. Worlds keep a copy of the pattern images they use, so they look
the same on another computer.
"""

from __future__ import annotations

import shutil
from importlib import resources
from pathlib import Path

from hexmap.model.app_settings import config_dir

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}


def builtin_patterns_dir() -> Path:
    return Path(str(resources.files("hexmap.data").joinpath("patterns")))


def user_patterns_dir() -> Path:
    return config_dir() / "patterns"


def _scan(folder: Path) -> dict[str, Path]:
    if not folder.is_dir():
        return {}
    return {
        p.stem: p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
    }


def available_patterns() -> dict[str, Path]:
    found = _scan(builtin_patterns_dir())
    found.update(_scan(user_patterns_dir()))
    return found


def import_pattern(source: Path) -> str:
    """Copy an image into the user patterns folder and return its pattern id."""
    if source.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError("Pattern files must be images (PNG, JPEG, BMP, GIF or WebP).")
    folder = user_patterns_dir()
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, folder / source.name)
    return source.stem


def pattern_bytes(pattern_id: str, embedded: dict[str, bytes]) -> bytes | None:
    """Image bytes for a pattern: the library file if present, else the world's copy."""
    path = available_patterns().get(pattern_id)
    if path is not None:
        try:
            return path.read_bytes()
        except OSError:
            pass
    return embedded.get(pattern_id)
