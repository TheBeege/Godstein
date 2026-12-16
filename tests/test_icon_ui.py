"""Offscreen tests of placing, selecting, moving and editing icons in the window."""

import pytest

from hexmap.model.players import Player

pytest.importorskip("pytestqt")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from hexmap.model.geometry import hex_center  # noqa: E402
from hexmap.model.icons import icon_slots, icons_at, user_icons_dir  # noqa: E402
from hexmap.model.world import Icon, World  # noqa: E402
from hexmap.ui import icon_panel  # noqa: E402
from hexmap.ui.map_view import Tool  # noqa: E402


@pytest.fixture
def window(window, monkeypatch):
    # A quick second click is a double click, which opens the editor: never block on it.
    monkeypatch.setattr(icon_panel.IconDialog, "exec", lambda self: QDialog.Rejected)
    w = window
    w.set_world(World(12, 10), None)
    w.map_view.scale = 40.0
    w.map_view.offset = QPointF(10, 10)
    return w


def hex_point(window, col, row, slot=None, n=1) -> QPoint:
    v = window.map_view
    cx, cy = hex_center(col, row, window.world.orientation, v.scale)
    if slot is not None:
        cell, slots = icon_slots(n)
        cx += slots[slot][0] * v.scale
        cy += slots[slot][1] * v.scale
    return (QPointF(cx, cy) + v.offset).toPoint()


def pick_palette(window, type_id):
    pal = window.icons.palette
    for i in range(pal.count()):
        if pal.item(i).data(Qt.UserRole) == type_id:
            window.icons._on_palette_click(pal.item(i))
            return
    raise AssertionError(type_id)


def test_palette_lists_default_icons(window):
    names = [window.icons.palette.item(i).text() for i in range(window.icons.palette.count())]
    assert names[:3] == ["Hamlet", "Village", "Town"] and "Scout" in names and len(names) == 16


def test_place_icons_by_clicking(window, qtbot):
    pick_palette(window, "town")
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 2, 2))
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 2, 2))
    pick_palette(window, "scout")
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 2, 2))
    icons = icons_at(window.world, 2, 2)
    assert [i.type_id for i in icons] == ["town", "town", "scout"]
    assert [i.hidden for i in icons] == [False, False, True]  # scouts are hidden by default
    assert window.icons.hex_list.count() == 3
    assert window.isWindowModified()
    window.icons.stop_action.trigger()
    assert window.icons.layer.placing is None
    window.undo()
    assert len(window.world.icons) == 2


def test_click_selects_icon_and_drag_moves_it(window, qtbot):
    window.world.icons = [Icon(1, "town", 3, 3), Icon(2, "city", 3, 3)]
    window.icons.refresh()
    view = window.map_view
    qtbot.mouseClick(view, Qt.LeftButton, pos=hex_point(window, 3, 3, slot=1, n=2))
    assert window.icons.layer.selected_id == 2
    assert view.selected == (3, 3)
    assert window.icons.hex_list.currentItem().data(Qt.UserRole) == 2
    qtbot.wait(QApplication.doubleClickInterval() + 50)
    qtbot.mousePress(view, Qt.LeftButton, pos=hex_point(window, 3, 3, slot=1, n=2))
    qtbot.mouseMove(view, hex_point(window, 6, 5))
    qtbot.mouseRelease(view, Qt.LeftButton, pos=hex_point(window, 6, 5))
    assert [i.id for i in icons_at(window.world, 6, 5)] == [2]
    assert view.selected == (6, 5)
    window.undo()
    assert [i.id for i in icons_at(window.world, 3, 3)] == [1, 2]


def test_hide_and_delete_selected_icon(window, qtbot):
    window.world.icons = [Icon(1, "town", 1, 1)]
    window.icons.refresh()
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 1, 1, slot=0))
    window.icons.hide_btn.click()
    assert window.world.icons[0].hidden
    assert window.icons.hide_btn.text() == "Show"
    window.icons.delete_btn.click()
    assert window.world.icons == []
    assert not window.icons.delete_btn.isEnabled()
    window.undo()
    window.undo()
    assert window.world.icons[0].hidden is False


def test_edit_dialog_changes_type_name_and_owners(window, monkeypatch):
    window.world.players = [Player("p1", "Alice", "#ff0000")]
    window.world.icons = [Icon(1, "village", 1, 1, notes="keep me")]
    window.icons.refresh()

    def fake_exec(dlg):
        dlg.type_combo.setCurrentIndex(dlg.type_combo.findData("city"))
        dlg.name_edit.setText("Ashford")
        dlg.owner_list.item(0).setCheckState(Qt.Checked)
        dlg.bonus_override.setChecked(True)
        dlg.bonus_spin.setValue(2)
        return QDialog.Accepted

    monkeypatch.setattr(icon_panel.IconDialog, "exec", fake_exec)
    window.icons.edit_icon(1)
    i = window.world.icons[0]
    assert (i.type_id, i.name, i.owners, i.vision_bonus, i.notes) == ("city", "Ashford", ["p1"], 2, "keep me")
    assert "city" in window.world.icon_types
    window.undo()  # one step
    assert (window.world.icons[0].type_id, window.world.icons[0].name) == ("village", "")


def test_add_custom_icon_type(window, monkeypatch, tmp_path):
    img = tmp_path / "tower.svg"
    img.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>')

    def fake_exec(dlg):
        assert dlg.load_image_file(img)
        dlg.name_edit.setText("Wizard tower")
        dlg.shape_combo.setCurrentIndex(dlg.shape_combo.findData("hexagon"))
        return QDialog.Accepted

    monkeypatch.setattr(icon_panel.IconTypeDialog, "exec", fake_exec)
    window.icons.import_type()
    assert (user_icons_dir() / "wizard_tower.json").exists()
    assert (user_icons_dir() / "wizard_tower.svg").exists()
    assert window.icons.layer.placing == "wizard_tower"
    t = window.icons.library["wizard_tower"]
    assert t.gives_vision and t.shape == "hexagon"


def test_icons_survive_save_and_reopen(window, qtbot, tmp_path):
    pick_palette(window, "fortress")
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 4, 4))
    path = tmp_path / "w.hexworld"
    assert window._write(path)
    assert window.open_path(path)
    assert [i.type_id for i in window.world.icons] == ["fortress"]
    assert "fortress" in window.world.icon_types
    assert window.icons.layer.placing is None


@pytest.mark.parametrize("zoom", [0.2, 1, 3])
def test_renders_icons_at_every_zoom(window, zoom):
    window.world.players = [Player("p1", "Alice", "#ff0000")]
    window.world.icons = [
        Icon(n, t, n % 12, n % 10, owners=["p1", "gone"] if n % 2 else [], hidden=n % 3 == 0)
        for n, t in enumerate(["town", "scout", "dragon", "missing_type", "landmark"] * 4, 1)
    ]
    window.icons.refresh()
    window.map_view.zoom_by(zoom)
    window.map_view.grab()  # paints without error


def test_terrain_tool_and_icon_placing_exclude_each_other(window, qtbot):
    pick_palette(window, "town")
    window.set_tool(Tool.BRUSH)
    assert window.icons.layer.placing is None
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 2, 2))
    assert window.world.icons == []  # the brush painted, it did not place an icon
    pick_palette(window, "town")
    assert window.map_view.tool is Tool.SELECT


def test_owner_can_be_chosen_before_placing(window, qtbot):
    from hexmap.model.players import DeletePlayerAction

    window.world.players = [Player("p1", "Alice", "#ff0000"), Player("p2", "Bob", "#0000ff")]
    window.icons.refresh()
    combo = window.icons.owner_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["No owner", "Alice", "Bob"]
    window.icons.set_place_owner("p2")
    pick_palette(window, "town")
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 2, 2))
    window.icons.set_place_owner(None)
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 3, 3))
    assert [i.owners for i in window.world.icons] == [["p2"], []]
    window.icons.set_place_owner("p1")
    window.do(DeletePlayerAction("p1"))
    assert combo.currentData() is None  # back to "No owner" when the player is deleted


def test_placing_shows_no_tool_as_on_and_double_click_opens_settings(window, qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(icon_panel.IconDialog, "exec", lambda dlg: opened.append(dlg.icon.id) or QDialog.Rejected)
    pick_palette(window, "town")
    assert not any(b.isChecked() for b in window.tool_buttons.values())
    # a real double-click arrives as press, release, double-click, release
    qtbot.mouseClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 4, 4))
    qtbot.mouseDClick(window.map_view, Qt.LeftButton, pos=hex_point(window, 4, 4))
    assert len(window.world.icons) == 1  # a double-click places one icon, not two
    assert opened == [window.world.icons[0].id]
    assert window.icons.layer.placing == "town"  # still placing afterwards
    window.set_tool(Tool.SELECT)  # Esc
    assert window.icons.layer.placing is None and window.tool_buttons[Tool.SELECT].isChecked()
