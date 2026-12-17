"""Painting tools, driven through the real map view offscreen."""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from hexmap.model import autosave  # noqa: E402
from hexmap.model.storage import save_world  # noqa: E402
from hexmap.model.world import World  # noqa: E402
from hexmap.ui.map_view import Tool  # noqa: E402


@pytest.fixture
def window(window):
    window.set_world(World(20, 20), None)
    window.map_view.fit()
    return window


def pt(window, c, r) -> QPoint:
    return window.map_view.screen_center(c, r).toPoint()


def drag(qtbot, view, points, button=Qt.LeftButton):
    """Press, move through the points with the button held, release.
    Move events are sent directly: QTest.mouseMove cannot hold a button down."""
    qtbot.mousePress(view, button, pos=points[0])
    for p in points[1:]:
        ev = QMouseEvent(QEvent.MouseMove, QPointF(p), QPointF(view.mapToGlobal(p)), Qt.NoButton, button, Qt.NoModifier)
        QApplication.sendEvent(view, ev)
    qtbot.mouseRelease(view, button, pos=points[-1])


def test_choosing_terrain_turns_on_brush(window):
    item = window.terrain_list.item(1)  # Forest
    window.terrain_list.itemClicked.emit(item)
    assert window.map_view.tool is Tool.BRUSH
    assert window.map_view.terrain_id == "forest"


def test_brush_stroke_is_one_undo_step(window, qtbot):
    window.select_terrain("forest")
    window.set_tool(Tool.BRUSH)
    view = window.map_view
    # one fast move down a column: every hex between must still be painted
    drag(qtbot, view, [pt(window, 4, 2), pt(window, 4, 12)])
    w = window.world
    assert all(w.terrain_at(4, r) == "forest" for r in range(2, 13))
    assert w.grid.count("forest") == 11
    window.undo()
    assert all(t == "ocean" for t in w.grid)
    assert not window.history.can_undo()


def test_brush_radius_and_shortcuts(window, qtbot):
    window.select_terrain("hills")
    window.set_tool(Tool.BRUSH)
    qtbot.keyClick(window, Qt.Key_BracketRight)
    assert window.map_view.brush_radius == 1
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=pt(window, 8, 8))
    assert window.world.grid.count("hills") == 7
    qtbot.keyClick(window, Qt.Key_BracketLeft)
    qtbot.keyClick(window, Qt.Key_BracketLeft)
    assert window.map_view.brush_radius == 0


def test_fill(window, qtbot):
    w = window.world
    for c in range(20):
        w.set_terrain_at(c, 10, "mountain")  # splits the map
    window.map_view.invalidate()
    window.select_terrain("desert")
    window.set_tool(Tool.FILL)
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=pt(window, 3, 3))
    assert w.terrain_at(0, 0) == "desert"
    assert w.terrain_at(0, 15) == "ocean"
    assert w.terrain_at(5, 10) == "mountain"
    window.undo()
    assert w.terrain_at(0, 0) == "ocean"


def test_rectangle(window, qtbot):
    window.select_terrain("swamp")
    window.set_tool(Tool.RECTANGLE)
    nudge = QPoint(int(window.map_view.scale * 0.3), int(window.map_view.scale * 0.3))
    drag(qtbot, window.map_view, [pt(window, 2, 2) - nudge, pt(window, 5, 4) + nudge])
    hexes = {(c, r) for r in range(20) for c in range(20) if window.world.terrain_at(c, r) == "swamp"}
    assert hexes == {(c, r) for c in range(2, 6) for r in range(2, 5)}


def test_only_paint_over(window, qtbot):
    w = window.world
    w.set_terrain_at(5, 5, "forest")
    window.select_terrain("desert")
    window.only_over_check.setChecked(True)
    window.only_over_combo.setCurrentIndex(window.only_over_combo.findData("forest"))
    window.set_tool(Tool.RECTANGLE)
    drag(qtbot, window.map_view, [pt(window, 2, 2), pt(window, 8, 8)])
    assert w.terrain_at(5, 5) == "desert"
    assert w.grid.count("desert") == 1


def test_eyedropper_right_click(window, qtbot):
    window.world.set_terrain_at(4, 4, "glacier")
    qtbot.mouseClick(window.map_view, Qt.RightButton, pos=pt(window, 4, 4))
    assert window.map_view.terrain_id == "glacier"


def test_right_drag_pans_instead_of_picking(window, qtbot):
    view = window.map_view
    before = view.offset
    drag(qtbot, view, [pt(window, 4, 4), pt(window, 9, 9)], Qt.RightButton)
    assert view.offset != before
    assert view.terrain_id is None


def test_autosave_writes_backup_after_change(window):
    assert window.autosave_if_due(force=True) is None  # nothing changed yet
    window.round_spin.setValue(2)
    path = window.autosave_if_due(force=True)
    assert path is not None and path.exists()


def test_restore_after_crash(window, monkeypatch):
    w = World(15, 15)
    w.round = 9
    autosave.write_backup(w, "x", keep=5)
    # a previous run that never exited cleanly and whose process is gone
    (autosave.autosave_dir() / "running-424242.json").write_text('{"pid": 424242}', "utf-8")
    monkeypatch.setattr(autosave, "_pid_alive", lambda pid: pid != 424242)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    assert window.offer_restore()
    assert window.world.round == 9 and window.isWindowModified()


def test_no_restore_offer_after_clean_exit(window, monkeypatch):
    autosave.write_backup(World(15, 15), "x", keep=5)
    autosave.mark_clean_exit()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("should not ask"))
    assert not window.offer_restore()


def test_delete_terrain_updates_palette(window):
    from hexmap.model.actions import DeleteTerrainTypeAction

    window.select_terrain("forest")
    window.do(DeleteTerrainTypeAction("forest"))
    names = [window.terrain_list.item(i).text() for i in range(window.terrain_list.count())]
    assert "Forest" not in names
    assert window.map_view.terrain_id is None


def test_saving_big_world_with_painting(window, tmp_path):
    window.set_world(World(300, 300), None)
    window.select_terrain("forest")
    window.set_tool(Tool.FILL)
    window.map_view._fill((0, 0))
    save_world(window.world, tmp_path / "big.hexworld")
