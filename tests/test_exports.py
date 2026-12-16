"""Exports (spec section 9) and the End round button."""

import pytest

from hexmap.model.exports import clean_name, crop_range, export_filename, remembered_areas
from hexmap.model.players import Player
from hexmap.model.world import Icon, World

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from hexmap.ui.export import MapExport, export_all  # noqa: E402


def test_clean_names():
    assert clean_name("Alice") == "Alice"
    assert clean_name("Bob the Bold") == "Bob_the_Bold"
    assert clean_name('Zoë: "Q"/<1>?') == "Zoe_Q_1"
    assert clean_name("CON") == "_CON"
    assert clean_name("???") == "player"


def test_file_names_follow_the_pattern_and_never_clash():
    taken = set()
    assert export_filename(3, "Alice", "pdf", taken) == "round3_Alice.pdf"
    assert export_filename(3, "A B", "pdf", taken) == "round3_A_B.pdf"
    assert export_filename(3, "A/B", "pdf", taken) == "round3_A_B_2.pdf"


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
    window.set_world(w, None)
    window.round_spin.setValue(2)
    window.do(MoveIconAction(1, 12, 5))
    window.players.recalculate()
    return window


def test_player_export_is_cropped_and_labelled(played):
    win = played
    lib, images = win.icons.library, win.icons.images
    alice = MapExport(win.world, "p1", lib, images)
    world = MapExport(win.world, None, lib, images)
    assert alice.title == "Alice – round 2"
    c0, r0, c1, r1 = alice.rng
    assert c1 - c0 < 29 and r1 - r0 < 19  # cropped
    assert world.rng == (0, 0, 29, 19)
    assert [rnd for rnd, _ in alice.areas] == [1]  # the area seen in round 1 gets a label
    kinds = [e[0] for e in alice.legend]
    assert "terrain" in kinds and "icon" in kinds and "remembered" in kinds and "unknown" in kinds
    assert all(e[1].name != "Bob the Bold" for e in alice.legend if e[0] == "player")
    img = alice.to_image()
    assert img.width() == alice.width and img.pixelColor(2, 2).name() == "#ffffff"


def test_save_jpeg_and_pdf(played, tmp_path):
    win = played
    ex = MapExport(win.world, "p1", win.icons.library, win.icons.images)
    ex.save(tmp_path / "a.jpg", "jpg")
    ex.save(tmp_path / "a.pdf", "pdf")
    assert (tmp_path / "a.jpg").read_bytes()[:3] == b"\xff\xd8\xff"
    assert (tmp_path / "a.pdf").read_bytes()[:5] == b"%PDF-"


def test_export_all_names_files(played, tmp_path):
    win = played
    paths = export_all(win.world, tmp_path / "out", "pdf", win.icons.library, win.icons.images)
    assert [p.name for p in paths] == ["round2_Alice.pdf", "round2_Bob_the_Bold.pdf", "round2_world.pdf"]


def test_end_round(played, tmp_path, monkeypatch):
    win = played
    w = win.world
    w.settings.export_folder = str(tmp_path / "maps")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    backups = []
    monkeypatch.setattr(win, "autosave_if_due", lambda force=False: backups.append(force))
    paths = win.exports.end_round()
    assert w.round == 3
    assert 2 in w.memory["p1"]  # the round's memory was saved
    assert backups == [True]
    assert sorted(p.name for p in paths) == ["round3_Alice.pdf", "round3_Bob_the_Bold.pdf", "round3_world.pdf"]
    assert all(p.exists() for p in paths)
    win.undo()  # one step back to round 2, memory of round 2 gone
    assert w.round == 2 and 2 not in w.memory["p1"]


def test_end_round_cancelled_changes_nothing(played, monkeypatch):
    win = played
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    assert win.exports.end_round() == []
    assert win.world.round == 2
