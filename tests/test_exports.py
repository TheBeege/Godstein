"""Exports (spec section 9) and the End round button."""
import os

import pytest

from hexmap.model.exports import clean_name, crop_range, export_filename, remembered_areas, world_map_filename
from hexmap.model.players import Player
from hexmap.model.world import Icon, World

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from hexmap.ui.export import RASTER_SCALE, MapExport, export_all  # noqa: E402


def test_clean_names():
    assert clean_name("Alice") == "Alice"
    assert clean_name("Bob the Bold") == "Bob_the_Bold"
    assert clean_name('Zoë: "Q"/<1>?') == "Zoe_Q_1"
    assert clean_name("CON") == "_CON"
    assert clean_name("???") == "player"


def test_file_names_follow_the_pattern_and_never_clash():
    taken = set()
    assert export_filename("Eldoria", 3, "Alice", "pdf", taken) == "Eldoria_3_Alice.pdf"
    assert export_filename("Eldoria", 3, "A B", "pdf", taken) == "Eldoria_3_A_B.pdf"
    assert export_filename("Eldoria", 3, "A/B", "pdf", taken) == "Eldoria_3_A_B_2.pdf"
    assert export_filename("The Shattered Isles", 1, "Bob", "jpg") == "The_Shattered_Isles_1_Bob.jpg"
    assert world_map_filename("Eldoria", 3, "pdf") == "Eldoria_3_world.pdf"


def test_crop_is_what_was_seen_plus_a_margin():
    w = World(30, 20)
    assert crop_range(w, {(5, 5), (8, 9)}) == (4, 4, 9, 10)
    assert crop_range(w, {(0, 0)}) == (0, 0, 1, 1)
    assert crop_range(w, None) == (0, 0, 29, 19)


def test_remembered_areas_group_by_round_and_contact():
    w = World(20, 12)
    areas = remembered_areas(w, {(1, 5): 1, (2, 5): 1, (3, 5): 2, (10, 5): 1})
    assert sorted((rnd, sorted(a)) for rnd, a in areas) == [(1, [(1, 5), (2, 5)]), (1, [(10, 5)]), (2, [(3, 5)])]


@pytest.fixture
def played(window):
    """A window two rounds into a game with Alice and Bob."""
    from hexmap.model.icon_actions import MoveIconAction

    w = World(30, 20)
    for c in range(30):
        for r in range(20):
            w.set_terrain_at(c, r, "grassland")
    w.players = [Player("p1", "Alice", vision=2), Player("p2", "Bob the Bold", vision=1)]
    w.icons = [Icon(1, "town", 5, 5, owners=["p1"]), Icon(2, "city", 20, 15, owners=["p2"]), Icon(3, "beast", 6, 6)]
    w.name = "Eldoria"
    window.set_world(w, None)
    window.round_spin.setValue(1)  # round 0 (setup) recorded
    window.do(MoveIconAction(1, 12, 5))
    window.players.recalculate()
    return window


def test_player_export_is_cropped_and_labelled(played):
    win = played
    lib, images = win.icons.library, win.icons.images
    alice = MapExport(win.world, "p1", lib, images)
    world = MapExport(win.world, None, lib, images)
    assert alice.title == "Alice – Eldoria – round 1"
    c0, r0, c1, r1 = alice.rng
    assert c1 - c0 < 29 and r1 - r0 < 19  # cropped
    assert world.rng == (0, 0, 29, 19)
    assert [rnd for rnd, _ in alice.areas] == [0]  # the area seen in round 0 gets a label
    kinds = [e[0] for e in alice.legend]
    assert "terrain" in kinds and "icon" in kinds and "remembered" in kinds and "unknown" in kinds
    assert all(e[1].name != "Bob the Bold" for e in alice.legend if e[0] == "player")
    img = alice.to_image()
    assert img.width() == alice.width * RASTER_SCALE and img.pixelColor(2, 2).name() == "#ffffff"


def test_png_is_the_default_format():
    from hexmap.model.exports import FORMATS

    assert World(10, 10).settings.export_format == "png" == FORMATS[0]


def test_save_png_jpeg_and_pdf(played, tmp_path):
    win = played
    ex = MapExport(win.world, "p1", win.icons.library, win.icons.images)
    ex.save(tmp_path / "a.jpg", "jpg")
    ex.save(tmp_path / "a.pdf", "pdf")
    ex.save(tmp_path / "a.png", "png")
    assert (tmp_path / "a.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert (tmp_path / "a.jpg").read_bytes()[:3] == b"\xff\xd8\xff"
    assert (tmp_path / "a.pdf").read_bytes()[:5] == b"%PDF-"


def test_export_all_names_files(played, tmp_path):
    win = played
    paths = export_all(win.world, tmp_path / "out", "pdf", win.icons.library, win.icons.images)
    assert [p.name for p in paths] == ["Eldoria_1_Alice.pdf", "Eldoria_1_Bob_the_Bold.pdf", "Eldoria_1_world.pdf"]
    assert all(p.parent == tmp_path / "out" / "Eldoria" for p in paths)  # a folder per world


def test_end_round(played, tmp_path, monkeypatch):
    win = played
    w = win.world
    w.settings.export_folder = str(tmp_path / "maps")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    backups = []
    monkeypatch.setattr(win, "autosave_if_due", lambda force=False: backups.append(force))
    rounds_at_export = []
    real_export_all = win.exports.export_all_maps
    monkeypatch.setattr(win.exports, "export_all_maps",
                        lambda **k: rounds_at_export.append(w.round) or real_export_all(**k))
    paths = win.exports.end_round()
    assert rounds_at_export == [1]  # exported before the round advanced
    assert w.round == 2  # advancing is the last step
    assert 1 in w.memory["p1"]  # the round's memory was saved
    assert backups == [True]
    assert sorted(p.name for p in paths) == ["Eldoria_1_Alice.png", "Eldoria_1_Bob_the_Bold.png", "Eldoria_1_world.png"]
    assert all(p.exists() for p in paths)
    win.undo()  # one step back to round 1, memory of round 1 gone
    assert w.round == 1 and 1 not in w.memory["p1"]
    win.redo()
    assert w.round == 2 and 1 in w.memory["p1"]


def test_end_round_cancelled_changes_nothing(played, monkeypatch):
    win = played
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    assert win.exports.end_round() == []
    assert win.world.round == 1


def test_world_name_is_saved_shown_and_renamable(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    from hexmap.model.storage import load_world, save_world

    w = World(10, 10)
    w.name = "Eldoria"
    window.set_world(w, None)
    assert window.windowTitle().startswith("Eldoria")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("The Shattered Isles", True))
    window.rename_world()
    assert w.name == "The Shattered Isles" and window.name_label.text() == "The Shattered Isles"
    window.undo()
    assert w.name == "Eldoria"
    save_world(w, tmp_path / "a.hexworld")
    assert load_world(tmp_path / "a.hexworld").name == "Eldoria"


def test_old_files_take_their_name_from_the_file(window, tmp_path):
    import gzip
    import json

    from hexmap.model.storage import save_world

    path = tmp_path / "Old Campaign.hexworld"
    save_world(World(10, 10), path)
    doc = json.loads(gzip.decompress(path.read_bytes()))
    del doc["name"]
    path.write_bytes(gzip.compress(json.dumps(doc).encode()))
    assert window.open_path(path)
    assert window.world.name == "Old Campaign"


def test_first_end_round_exports_round_0_setup_maps(window, tmp_path, monkeypatch):
    w = World(12, 10)
    w.name = "Eldoria"
    w.players = [Player("p1", "Alice", vision=1)]
    w.icons = [Icon(1, "town", 3, 3, owners=["p1"])]
    w.settings.export_folder = str(tmp_path)
    window.set_world(w, None)
    assert w.round == 0 and window.round_spin.value() == 0
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(window, "autosave_if_due", lambda force=False: None)
    paths = window.exports.end_round()
    assert sorted(p.name for p in paths) == ["Eldoria_0_Alice.png", "Eldoria_0_world.png"]
    assert w.round == 1 and 0 in w.memory["p1"]


def test_big_maps_are_rasterised_at_layout_size(qapp):
    from hexmap.ui.export import MAX_RASTER_PIXELS

    small = MapExport(World(30, 20), None, {}, None)
    big = MapExport(World(300, 300), None, {}, None)
    assert small.raster_scale() == RASTER_SCALE
    assert big.width * big.height * RASTER_SCALE**2 > MAX_RASTER_PIXELS
    assert big.raster_scale() == 1


def test_end_round_does_not_advance_when_the_export_fails(played, tmp_path, monkeypatch):
    win = played
    w = win.world
    w.settings.export_folder = str(tmp_path / "maps")
    answers = iter([QMessageBox.Yes, QMessageBox.No])  # end the round; then don't advance
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: next(answers))
    monkeypatch.setattr(win, "autosave_if_due", lambda force=False: None)
    monkeypatch.setattr(win.exports, "export_all_maps", lambda **k: [])
    memory_before = {pid: sorted(rounds) for pid, rounds in w.memory.items()}
    assert win.exports.end_round() == []
    assert w.round == 1
    assert {pid: sorted(rounds) for pid, rounds in w.memory.items()} == memory_before


def test_end_round_can_advance_after_a_failed_export_if_asked(played, tmp_path, monkeypatch):
    win = played
    w = win.world
    w.settings.export_folder = str(tmp_path / "maps")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(win, "autosave_if_due", lambda force=False: None)
    monkeypatch.setattr(win.exports, "export_all_maps", lambda **k: [])
    win.exports.end_round()
    assert w.round == 2 and 1 in w.memory["p1"]


def test_export_folder_from_another_computer_is_asked_again(played, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    win = played
    w = win.world
    w.settings.export_folder = "Z:\\Users\\Ian\\maps" if os.name != "nt" else "/home/ian/maps"
    win.history.mark_clean()
    asked = []
    chosen = str(tmp_path / "here")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: asked.append(1) or chosen)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    paths = win.exports.export_all_maps()
    assert asked == [1]
    assert paths and all(str(p).startswith(chosen) for p in paths)
    assert w.settings.export_folder == chosen
    assert win.history.is_dirty  # the new folder is saved with the world
    assert win.isWindowModified()
