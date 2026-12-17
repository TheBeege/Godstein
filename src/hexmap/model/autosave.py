"""Autosave backups and crash detection.

Backups go in <config>/autosave as backup-YYYYMMDD-HHMMSS-<name>.hexworld, and only
the newest `keep` are kept. Each running copy of the app keeps a marker file
(running-<pid>.json) that it removes on a clean exit. At startup, a marker whose
process is no longer running means that run crashed, and the app offers the newest
backup. Markers of copies that are still open are left alone.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from hexmap.model.app_settings import config_dir
from hexmap.model.storage import FILE_EXTENSION, save_world
from hexmap.model.world import World

_SAFE = re.compile(r"[^A-Za-z0-9_-]+")


def autosave_dir() -> Path:
    return config_dir() / "autosave"


def _marker(pid: int | None = None) -> Path:
    return autosave_dir() / f"running-{os.getpid() if pid is None else pid}.json"


def _markers() -> list[Path]:
    """Every marker, including running.json from versions before per-process markers."""
    folder = autosave_dir()
    if not folder.is_dir():
        return []
    return [p for p in folder.glob("running*.json") if p.is_file()]


def _marker_pid(path: Path) -> int | None:
    try:
        return int(json.loads(path.read_text("utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        # os.kill(pid, 0) would terminate the process on Windows, so ask the kernel.
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return kernel32.GetLastError() == 5  # access denied: it exists
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _crashed_markers() -> list[Path]:
    out = []
    for path in _markers():
        pid = _marker_pid(path)
        if pid is None or not _pid_alive(pid):
            out.append(path)
    return out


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
    """True if a run left its marker behind and its process is gone."""
    return bool(_crashed_markers())


def mark_running() -> None:
    """Clear markers of crashed runs (the crash has been dealt with) and mark this one."""
    autosave_dir().mkdir(parents=True, exist_ok=True)
    for path in _crashed_markers():
        path.unlink(missing_ok=True)
    _marker().write_text(json.dumps({"pid": os.getpid()}), "utf-8")


def mark_clean_exit() -> None:
    _marker().unlink(missing_ok=True)
