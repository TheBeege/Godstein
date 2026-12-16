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
    assert autosave.previous_run_crashed()
    autosave.mark_clean_exit()
    assert not autosave.previous_run_crashed()
