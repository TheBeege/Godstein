import os
import sys
import gzip
import json

import pytest

from hexmap.model.geometry import Orientation
from hexmap.model import storage
from hexmap.model.storage import (
    FORMAT_VERSION, WorldFileError, load_world, save_world, world_from_dict, world_to_dict,
)
from hexmap.model.terrain import CORRUPTED_ID
from hexmap.model.world import Icon, World, WorldSettings, Wrap


def make_world():
    w = World(30, 20, Orientation.POINTY, Wrap.VERTICAL, WorldSettings(map_memory=False, vision_max=12))
    w.set_terrain_at(0, 0, "forest")
    w.set_terrain_at(29, 19, "mountain")
    w.set_terrain_at(5, 7, "hills")
    w.round = 4
    w.icons = [Icon(1, "town", 5, 7, name="Ashford", owners=["Alice"], hidden=True)]
    w.terrain_types["grassland"].color = "#112233"
    return w


def test_round_trip(tmp_path):
    w = make_world()
    path = tmp_path / "w.hexworld"
    save_world(w, path)
    assert path.read_bytes()[:2] == b"\x1f\x8b"  # compressed
    w2 = load_world(path)
    assert (w2.width, w2.height, w2.orientation, w2.wrap, w2.round) == (30, 20, Orientation.POINTY, Wrap.VERTICAL, 4)
    assert w2.grid == w.grid
    assert w2.settings == w.settings
    assert w2.icons == w.icons
    assert w2.terrain_types["grassland"].color == "#112233"
    assert list(w2.terrain_types) == list(w.terrain_types)


def test_file_has_format_version(tmp_path):
    path = tmp_path / "w.hexworld"
    save_world(World(10, 10), path)
    doc = json.loads(gzip.decompress(path.read_bytes()))
    assert doc["format"] == "hexmap-world"
    assert doc["format_version"] == FORMAT_VERSION


def test_large_world_file_is_small(tmp_path):
    path = tmp_path / "big.hexworld"
    save_world(World(300, 300), path)
    assert path.stat().st_size < 50_000
    assert load_world(path).width == 300


def test_plain_json_also_opens(tmp_path):
    path = tmp_path / "w.json"
    path.write_text(json.dumps(world_to_dict(make_world())))
    assert load_world(path).round == 4


def test_newer_format_is_refused():
    doc = world_to_dict(World(10, 10))
    doc["format_version"] = FORMAT_VERSION + 1
    with pytest.raises(WorldFileError, match="newer version"):
        world_from_dict(doc)


def test_older_format_is_migrated(monkeypatch):
    """Simulate a future format 2 whose migration from 1 renames a field."""
    doc = world_to_dict(World(10, 10))
    doc["round"] = 7

    def upgrade_1_to_2(d):
        d["round_number"] = d.pop("round")
        return d

    monkeypatch.setattr(storage, "FORMAT_VERSION", 2)
    monkeypatch.setattr(storage, "MIGRATIONS", {1: upgrade_1_to_2})
    upgraded = storage.upgrade(doc)
    assert upgraded["format_version"] == 2 and upgraded["round_number"] == 7


def test_unknown_terrain_becomes_corrupted():
    doc = world_to_dict(make_world())
    doc["terrain_types"] = [t for t in doc["terrain_types"] if t["id"] != "hills"]
    w = world_from_dict(doc)
    assert w.terrain_at(5, 7) == CORRUPTED_ID
    assert w.terrain_at(0, 0) == "forest"


def test_corrupted_land_is_restored_if_missing():
    doc = world_to_dict(World(10, 10))
    doc["terrain_types"] = [t for t in doc["terrain_types"] if t["id"] != CORRUPTED_ID]
    w = world_from_dict(doc)
    assert w.terrain_types[CORRUPTED_ID].protected


def test_unknown_fields_survive_a_round_trip():
    doc = world_to_dict(World(10, 10))
    doc["future_thing"] = {"a": 1}
    assert world_to_dict(world_from_dict(doc))["future_thing"] == {"a": 1}


@pytest.mark.parametrize("content", [b"", b"hello", b"\x1f\x8bnot gzip", b'{"format": "other"}'])
def test_bad_files_give_clear_error(tmp_path, content):
    path = tmp_path / "bad.hexworld"
    path.write_bytes(content)
    with pytest.raises(WorldFileError):
        load_world(path)


def test_damaged_grid_is_refused():
    doc = world_to_dict(World(10, 10))
    doc["terrain_rows"] = doc["terrain_rows"][:5]
    with pytest.raises(WorldFileError):
        world_from_dict(doc)


def test_failed_save_leaves_old_file(tmp_path, monkeypatch):
    path = tmp_path / "w.hexworld"
    save_world(make_world(), path)
    before = path.read_bytes()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", boom)
    with pytest.raises(OSError):
        save_world(World(10, 10), path)
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["w.hexworld"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file permissions")
def test_saved_worlds_keep_normal_permissions(tmp_path):
    path = tmp_path / "w.hexworld"
    old = os.umask(0o022)
    try:
        save_world(World(10, 10), path)
        assert path.stat().st_mode & 0o777 == 0o644
        os.chmod(path, 0o664)
        save_world(World(10, 10), path)  # saving again keeps the file's permissions
        assert path.stat().st_mode & 0o777 == 0o664
    finally:
        os.umask(old)
