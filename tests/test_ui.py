"""Smoke tests of the window, run offscreen."""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from hexmap.model.geometry import Orientation, hex_center  # noqa: E402
from hexmap.model.world import World, Wrap  # noqa: E402
from hexmap.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_starts_with_default_world(window):
    assert (window.world.width, window.world.height) == (100, 75)
    assert window.size_label.text() == "100 × 75"
    assert not window.isWindowModified()


def test_round_counter_is_undoable(window):
    window.round_spin.setValue(3)
    assert window.world.round == 3
    assert window.isWindowModified()
    window.undo()
    assert window.world.round == 1 and window.round_spin.value() == 1


def test_toggle_orientation(window):
    window.toggle_orientation()
    assert window.world.orientation is Orientation.POINTY
    window.undo()
    assert window.world.orientation is Orientation.FLAT


def test_wrap_asks_to_add_column(window, monkeypatch):
    window.set_world(World(11, 10), None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    window.set_wrap(Wrap.HORIZONTAL)
    assert (window.world.wrap, window.world.width) == (Wrap.HORIZONTAL, 12)
    window.undo()
    assert (window.world.wrap, window.world.width) == (Wrap.OFF, 11)


def test_wrap_declined_keeps_setting(window, monkeypatch):
    window.set_world(World(11, 10), None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    window.set_wrap(Wrap.HORIZONTAL)
    assert (window.world.wrap, window.world.width) == (Wrap.OFF, 11)
    assert window.wrap_actions[Wrap.OFF].isChecked()


def test_save_and_reopen(window, tmp_path):
    window.round_spin.setValue(2)
    path = tmp_path / "w.hexworld"
    assert window._write(path)
    assert not window.isWindowModified()
    window.round_spin.setValue(5)
    assert window.open_path(path)
    assert window.world.round == 2
    assert not window.history.can_undo()  # history is cleared on load


def test_click_selects_hex(window, qtbot):
    view = window.map_view
    view.zoom_by(4)
    cx, cy = hex_center(0, 0, window.world.orientation, view.scale)
    pos = QPointF(cx, cy) + view.offset
    qtbot.mouseClick(view, Qt.LeftButton, pos=pos.toPoint())
    assert view.selected == (0, 0)
    assert window.sel_coord.text() == "001-001"
    assert window.sel_terrain.text() == "Ocean"


@pytest.mark.parametrize("zoom", [1, 6, 40])
def test_renders_at_every_zoom(window, zoom):
    window.set_world(World(300, 300), None)
    window.map_view.zoom_by(zoom)
    window.map_view.grab()  # paints without error
