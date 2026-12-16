from pathlib import Path

import pytest

from hexmap.model.patterns import available_patterns, import_pattern, pattern_bytes, user_patterns_dir
from hexmap.model.storage import world_from_dict, world_to_dict
from hexmap.model.terrain import default_terrain_types
from hexmap.model.world import World

PNG = b"\\x89PNG\\r\\n\\x1a\\n fake"


def test_every_default_terrain_pattern_ships():
    pats = available_patterns()
    for t in default_terrain_types().values():
        if t.pattern:
            assert t.pattern in pats, t.pattern


def test_user_pattern_files_are_found_and_override(tmp_path):
    folder = user_patterns_dir()
    folder.mkdir(parents=True)
    (folder / "stars.png").write_bytes(PNG)
    (folder / "waves.png").write_bytes(PNG)
    (folder / "notes.txt").write_text("not an image")
    pats = available_patterns()
    assert pats["stars"].parent == folder
    assert pats["waves"].parent == folder
    assert "notes" not in pats


def test_import_pattern(tmp_path):
    src = tmp_path / "Scales.png"
    src.write_bytes(PNG)
    assert import_pattern(src) == "Scales"
    assert (user_patterns_dir() / "Scales.png").exists()
    with pytest.raises(ValueError):
        import_pattern(tmp_path / "x.txt")


def test_world_file_carries_its_patterns(tmp_path):
    folder = user_patterns_dir()
    folder.mkdir(parents=True)
    (folder / "stars.png").write_bytes(PNG)
    w = World(10, 10)
    w.terrain_types["grassland"].pattern = "stars"
    doc = world_to_dict(w)
    assert "stars" in doc["pattern_images"] and "waves" in doc["pattern_images"]
    (folder / "stars.png").unlink()  # "another computer" without the file
    w2 = world_from_dict(doc)
    assert pattern_bytes("stars", w2.pattern_images) == PNG
