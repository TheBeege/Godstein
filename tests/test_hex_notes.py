"""GM hex notes: the model, the world file, round history, and the GM-only UI."""

import pytest

from hexmap.model.actions import History, ResizeAction
from hexmap.model.notes import SetHexNoteAction, note_at, notes_from_doc, notes_to_doc
from hexmap.model.players import Player
from hexmap.model.rounds import MapSnapshot, RewindAction, compare
from hexmap.model.rules import plan_resize
from hexmap.model.storage import load_world, save_world, world_from_dict, world_to_dict
from hexmap.model.world import Icon, World


def test_add_change_delete_and_undo():
    w = World(20, 15)
    h = History(w)
    h.push(SetHexNoteAction(3, 4, "  The demon wants the bell back.\n"))
    assert w.hex_notes == {(3, 4): "The demon wants the bell back."}
    assert h.undo_label() == "Add hex note"
    h.push(SetHexNoteAction(3, 4, "Line one\r\nLine two"))
    assert note_at(w, (3, 4)) == "Line one\nLine two"
    h.push(SetHexNoteAction(3, 4, "   "))  # empty text removes the note
    assert w.hex_notes == {}
    assert h.undo_label() == "Delete hex note"
    h.undo()
    assert note_at(w, (3, 4)) == "Line one\nLine two"
    h.undo()
    h.undo()
    assert w.hex_notes == {}
    with pytest.raises(ValueError):
        SetHexNoteAction(20, 0, "off the map").apply(w)


def test_notes_are_saved_in_the_world_file(tmp_path):
    w = World(20, 15)
    w.hex_notes = {(3, 4): "Ambush here in round 2", (0, 0): "Corner\nwith two lines"}
    path = tmp_path / "w.hexworld"
    save_world(w, path)
    back = load_world(path)
    assert back.hex_notes == w.hex_notes
    # files from before hex notes open with none; notes outside the map are dropped
    doc = world_to_dict(w)
    del doc["hex_notes"]
    assert world_from_dict(doc).hex_notes == {}
    doc["hex_notes"] = [{"col": 50, "row": 1, "text": "gone"}, {"col": 1, "row": 1, "text": " kept "}]
    assert world_from_dict(doc).hex_notes == {(1, 1): "kept"}
    assert "hex_notes" not in world_from_dict(doc).extra
    assert notes_from_doc(notes_to_doc(w.hex_notes)) == w.hex_notes


def test_shrinking_the_map_warns_about_and_removes_notes():
    w = World(20, 15)
    w.hex_notes = {(18, 2): "east", (2, 2): "west"}
    assert plan_resize(w, 15, 15).lost_note_hexes == ["1903"]
    h = History(w)
    h.push(ResizeAction(15, 15))
    assert w.hex_notes == {(2, 2): "west"}
    h.undo()
    assert w.hex_notes == {(18, 2): "east", (2, 2): "west"}


def test_round_snapshots_keep_notes_and_compare_them():
    w = World(20, 15)
    w.hex_notes = {(1, 1): "old", (2, 2): "stays", (3, 3): "removed later"}
    a = MapSnapshot.of(w, 0)
    w.hex_notes = {(1, 1): "new", (2, 2): "stays", (4, 4): "added"}
    b = MapSnapshot.of(w, 1)
    d = compare(a, b)
    assert d.notes == {(1, 1): ("old", "new"), (3, 3): ("removed later", ""), (4, 4): ("", "added")}
    assert not d.empty and {(1, 1), (3, 3), (4, 4)} <= d.hexes()
    # snapshots are saved with their notes; older snapshots without notes still load
    assert MapSnapshot.from_dict(a.to_dict()).notes == a.notes
    data = a.to_dict()
    del data["notes"]
    assert MapSnapshot.from_dict(data).notes == {}


def test_going_back_restores_that_rounds_notes():
    w = World(20, 15)
    w.hex_notes = {(1, 1): "round 0"}
    w.snapshots[0] = MapSnapshot.of(w, 0)
    w.round = 2
    w.hex_notes = {(1, 1): "edited", (5, 5): "new"}
    h = History(w)
    h.push(RewindAction(0))
    assert w.hex_notes == {(1, 1): "round 0"} and w.round == 1
    h.undo()
    assert w.hex_notes == {(1, 1): "edited", (5, 5): "new"}


# ---- UI --------------------------------------------------------------------------------
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QDialog, QMessageBox, QToolTip  # noqa: E402

from hexmap.ui.hex_notes import NoteDialog  # noqa: E402


@pytest.fixture
def gm(window):
    w = World(20, 15)
    w.grid = ["grassland"] * (w.width * w.height)
    w.players = [Player("p1", "Alice", vision=2)]
    w.icons = [Icon(1, "town", 5, 5, owners=["p1"])]
    w.name = "Eldoria"
    window.set_world(w, None)
    window.players.recalculate()
    return window


def select(win, h):
    win.map_view.selected = h
    win.map_view.hexSelected.emit(h)


def test_edit_a_note_from_the_sidebar(gm, monkeypatch):
    win = gm
    assert not win.notes.note_btn.isEnabled()  # no hex selected
    select(win, (5, 5))
    assert win.notes.note_btn.isEnabled() and win.notes.note_btn.text() == "Add note…"

    def fake_exec(dlg):
        dlg.edit.setPlainText("The demon wants the bell of Ostra.")
        return QDialog.Accepted

    monkeypatch.setattr(NoteDialog, "exec", fake_exec)
    win.notes.note_btn.click()
    assert win.world.hex_notes == {(5, 5): "The demon wants the bell of Ostra."}
    assert win.notes.note_label.text() == "The demon wants the bell of Ostra."
    assert win.notes.note_btn.text() == "Edit note…"
    assert win.history.is_dirty
    win.undo()
    assert win.world.hex_notes == {} and win.notes.note_label.text() == "–"


def test_delete_button_and_cancel(gm, monkeypatch):
    win = gm
    win.notes.set_note((2, 2), "something")
    monkeypatch.setattr(NoteDialog, "exec", lambda dlg: QDialog.Rejected)
    assert not win.notes.edit_note((2, 2))
    assert win.world.hex_notes == {(2, 2): "something"}

    def press_delete(dlg):
        assert dlg.delete_btn.isEnabled()
        dlg.delete_btn.click()
        return dlg.result()

    monkeypatch.setattr(NoteDialog, "exec", press_delete)
    assert win.notes.edit_note((2, 2))
    assert win.world.hex_notes == {}


def _grab(win):
    win.map_view.repaint()
    return win.map_view.grab().toImage()


def test_notes_never_show_in_a_players_view(gm):
    win = gm
    view = win.map_view
    view.scale = 30.0
    c = view.screen_center(5, 5)
    view.offset = view.offset + QPointF(view.width() / 2 - c.x(), view.height() / 2 - c.y())
    select(win, (5, 5))
    gm_plain = _grab(win)
    win.notes.set_note((5, 5), "Secret: the town is cursed")
    assert _grab(win) != gm_plain  # the GM sees the note marker
    assert win.notes.note_label.text() == "Secret: the town is cursed"

    win.players.set_viewer("p1")
    assert "cursed" not in win.notes.note_label.text()
    assert not win.notes.note_btn.isEnabled() and not win.notes.menu_action.isEnabled()
    assert not win.notes.edit_note((5, 5))
    with_note = _grab(win)
    win.world.hex_notes.clear()
    assert _grab(win) == with_note  # nothing of the note is drawn for Alice

    # hovering shows the note in the GM view only
    win.world.hex_notes[(5, 5)] = "Secret: the town is cursed"
    centre = view.screen_center(5, 5)
    move = QMouseEvent(QEvent.MouseMove, centre, view.mapToGlobal(centre), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    win.notes.overlay.mouse_move(view, move)
    assert win.notes.overlay._tip_hex is None
    view.mouseMoveEvent(move)
    assert "cursed" not in win.hover_label.text() and "GM note" not in win.hover_label.text()
    win.players.set_viewer(None)
    win.notes.overlay.mouse_move(view, move)
    assert win.notes.overlay._tip_hex == (5, 5)
    if QToolTip.isVisible():
        assert "cursed" in QToolTip.text()
    view.hovered = None
    view.mouseMoveEvent(move)
    assert "GM note" in win.hover_label.text()


def test_double_click_an_empty_hex_opens_its_note(gm, qtbot, monkeypatch):
    win = gm
    view = win.map_view
    view.scale = 30.0
    opened = []
    monkeypatch.setattr(win.notes, "edit_note", lambda h=None: opened.append(h))
    pos = view.screen_center(8, 8)
    qtbot.mouseDClick(view, Qt.LeftButton, pos=QPoint(int(pos.x()), int(pos.y())))
    qtbot.waitUntil(lambda: opened == [(8, 8)])
    # double-clicking an icon still edits the icon
    edited = []
    monkeypatch.setattr(win.icons, "edit_icon", lambda icon_id=None: edited.append(icon_id))
    win.icons.layer.editRequested.disconnect()
    win.icons.layer.editRequested.connect(win.icons.edit_icon)
    pos = view.screen_center(5, 5)
    qtbot.mouseDClick(view, Qt.LeftButton, pos=QPoint(int(pos.x()), int(pos.y())))
    qtbot.wait(20)
    assert edited == [1] and opened == [(8, 8)]


def test_exports_never_contain_notes(gm):
    from hexmap.ui.export import MapExport

    win = gm
    lib, images = win.icons.library, win.icons.images
    before = {v: MapExport(win.world, v, lib, images).to_image(1) for v in ("p1", None)}
    win.world.hex_notes = {(5, 5): "Secret", (6, 5): "Another secret"}
    for viewer, img in before.items():
        assert MapExport(win.world, viewer, lib, images).to_image(1) == img


def test_round_history_lists_note_changes(gm, monkeypatch):
    win = gm
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    win.round_spin.setValue(1)  # round 0 ends
    win.notes.set_note((4, 4), "Dragon sighted")
    win.rounds.show()
    win.rounds._refresh_now()
    tree = win.rounds.rounds_tree
    now = tree.topLevelItem(tree.topLevelItemCount() - 1)
    assert now.text(5) == "1"
    changes = win.rounds.changes_tree
    top = changes.topLevelItem(changes.topLevelItemCount() - 1)
    assert top.text(0) == "GM hex notes changed: 1"
    assert top.child(0).text(0) == "0505: added: “Dragon sighted”"
    win.rounds.highlight_check.setChecked(True)
    assert (4, 4) in win.rounds.overlay.hexes
    # going back to the end of round 0 takes the note away; undo brings it back
    assert win.rounds.rewind(0, confirm=False)
    assert win.world.hex_notes == {}
    win.undo()
    assert win.world.hex_notes == {(4, 4): "Dragon sighted"}
