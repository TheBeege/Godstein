"""Autosave backups and crash detection.

Backups go in <config>/autosave as backup-YYYYMMDD-HHMMSS-<name>.hexworld, and only
the newest `keep` are kept. A "running" marker file exists while the app is open
and is removed on a clean exit; if it is still there at startup, the last run
crashed and the app offers the newest backup.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from hexmap.model.app_settings import config_dir
from hexmap.model.storage import FILE_EXTENSION, save_world
from hexmap.model.world import World

_SAFE = re.compile(r"[^A-Za-z0-9_-]+")


def autosave_dir() -> Path:
    return config_dir() / "autosave"


def _marker() -> Path:
    return autosave_dir() / "running.json"


def list_backups() -> list[Path]:
    """Backups, newest first."""
    folder = autosave_dir()
    if not folder.is_dir():
        return []
    files = [p for p in folder.glob(f"backup-*{FILE_EXTENSION}") if p.is_file()]
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def write_backup(world: World, name: str, keep: int, now: datetime | None = None) -> Path:
    folder = autosave_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    safe = _SAFE.sub("_", name).strip("_")[:40] or "world"
    path = folder / f"backup-{stamp}-{safe}{FILE_EXTENSION}"
    n = 1
    while path.exists():
        n += 1
        path = folder / f"backup-{stamp}-{safe}-{n}{FILE_EXTENSION}"
    save_world(world, path)
    for old in list_backups()[max(1, keep):]:
        old.unlink(missing_ok=True)
    return path


def previous_run_crashed() -> bool:
    return _marker().exists()


def mark_running() -> None:
    autosave_dir().mkdir(parents=True, exist_ok=True)
    _marker().write_text(json.dumps({"pid": os.getpid()}), "utf-8")


def mark_clean_exit() -> None:
    _marker().unlink(missing_ok=True)
