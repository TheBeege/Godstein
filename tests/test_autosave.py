import os
from datetime import datetime, timedelta

from hexmap.model import autosave
from hexmap.model.storage import load_world
from hexmap.model.world import World


def test_backups_keep_only_newest(tmp_path):
    w = World(10, 10)
    t = datetime(2026, 1, 1, 12, 0, 0)
    paths = []
    for n in range(7):
        w.round = n + 1
        paths.append(autosave.write_backup(w, "My World!", keep=5, now=t + timedelta(minutes=5 * n)))
    backups = autosave.list_backups()
    assert len(backups) == 5
    assert backups[0] == paths[-1]
    assert load_world(backups[0]).round == 7
    assert "My_World" in backups[0].name


def test_crash_marker():
    assert not autosave.previous_run_crashed()
    autosave.mark_running()
    assert not autosave.previous_run_crashed()  # this run is still going
    autosave.mark_clean_exit()
    assert not autosave.previous_run_crashed()


def test_crashed_run_is_detected_and_cleared(monkeypatch):
    autosave.autosave_dir().mkdir(parents=True)
    dead = autosave.autosave_dir() / "running-424242.json"
    dead.write_text('{"pid": 424242}', "utf-8")
    monkeypatch.setattr(autosave, "_pid_alive", lambda pid: pid == os.getpid())
    assert autosave.previous_run_crashed()
    autosave.mark_running()  # the crash has been offered; its marker goes
    assert not dead.exists()
    assert not autosave.previous_run_crashed()


def test_another_open_copy_is_not_a_crash(monkeypatch):
    autosave.autosave_dir().mkdir(parents=True)
    other = autosave.autosave_dir() / "running-424242.json"
    other.write_text('{"pid": 424242}', "utf-8")
    monkeypatch.setattr(autosave, "_pid_alive", lambda pid: True)
    assert not autosave.previous_run_crashed()
    autosave.mark_running()
    autosave.mark_clean_exit()  # closing this copy leaves the other copy's marker
    assert other.exists()


def test_marker_from_older_versions_counts_as_a_crash(monkeypatch):
    autosave.autosave_dir().mkdir(parents=True)
    (autosave.autosave_dir() / "running.json").write_text('{"pid": 424242}', "utf-8")
    monkeypatch.setattr(autosave, "_pid_alive", lambda pid: pid == os.getpid())
    assert autosave.previous_run_crashed()


def test_dead_process_is_not_alive():
    import subprocess
    import sys

    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    assert autosave._pid_alive(os.getpid())
    assert not autosave._pid_alive(proc.pid)
