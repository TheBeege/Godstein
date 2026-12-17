"""GM hex notes in the main window: the note marker on the map, the hover tooltip,
the Note row in the Selected hex box, and the note dialog.

Notes are for the GM only. Nothing here draws or shows a note while a player's
vision view is picked, and exports never draw them (see hexmap.ui.export).
MainWindow creates one NotesController and calls refresh() whenever the world changes.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QToolTip, QVBoxLayout, QWidget,
)

from hexmap.model.coords import format_coord
from hexmap.model.notes import SetHexNoteAction, clean_note, note_at

MARKER_FILL = QColor("#FFE066")
MARKER_EDGE = QColor(70, 55, 0)
MIN_MARKER_SCALE = 3.0  # hex size in screen px below which markers are left out
SIDEBAR_CHARS = 160  # the sidebar shows this much of a note; the tooltip shows all of it


def _tooltip_html(coord: str, text: str) -> str:
    body = html.escape(text).replace("\n", "<br>")
    return f"<qt><b>GM note, {coord}</b><br>{body}</qt>"


class NoteDialog(QDialog):
    def __init__(self, coord: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Note for hex {coord}")
        lay = QVBoxLayout(self)
        hint = QLabel("Only you see this note. It is never shown in a player's vision view or on exported maps.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.edit = QPlainTextEdit(text)
        self.edit.setPlaceholderText("What is here, what a demon wants, what happened…")
        self.edit.setMinimumSize(380, 180)
        lay.addWidget(self.edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.delete_btn = buttons.addButton("Delete note", QDialogButtonBox.DestructiveRole)
        self.delete_btn.setEnabled(bool(text))
        self.delete_btn.clicked.connect(self._delete)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.edit.setFocus()
        self.edit.moveCursor(self.edit.textCursor().MoveOperation.End)

    def _delete(self) -> None:
        self.edit.setPlainText("")
        self.accept()

    def text(self) -> str:
        return clean_note(self.edit.toPlainText())


class NotesOverlay:
    """Draws a small note marker on hexes with a GM note and shows the note on hover,
    only in the GM view. Double-clicking a hex without an icon opens its note."""

    def __init__(self, controller: "NotesController") -> None:
        self.c = controller
        self._tip_hex: tuple[int, int] | None = None

    def paint(self, p: QPainter, view) -> None:
        w = view.world
        if w is None or not w.hex_notes or not self.c.gm_view() or view.scale < MIN_MARKER_SCALE:
            return
        s = view.scale
        size = max(4.0, min(14.0, s * 0.26))
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(MARKER_EDGE, max(0.6, min(1.2, size * 0.1))))
        p.setBrush(MARKER_FILL)
        lines = size >= 8
        for col, row in w.hex_notes:
            if not w.in_bounds(col, row):
                continue
            c = view.screen_center(col, row)
            if not (-s <= c.x() <= view.width() + s and -s <= c.y() <= view.height() + s):
                continue
            # a little sheet of paper at the top of the hex, above the icons
            x, y = c.x() - size / 2, c.y() - s * 0.80
            rect = QRectF(x, y, size, size * 1.2)
            p.drawRoundedRect(rect, size * 0.15, size * 0.15)
            if lines:
                for k in (0.35, 0.6, 0.85):
                    ly = y + size * 1.2 * k - size * 0.12
                    p.drawLine(QPointF(x + size * 0.22, ly), QPointF(x + size * 0.78, ly))
        p.restore()

    def mouse_move(self, view, event) -> bool:
        hexpos = view.hex_at(event.position())
        text = note_at(view.world, hexpos) if view.world is not None and self.c.gm_view() else ""
        if text and not event.buttons():
            if hexpos != self._tip_hex or not QToolTip.isVisible():
                w = view.world
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    _tooltip_html(format_coord(*hexpos, w.width, w.height), text), view,
                )
                self._tip_hex = hexpos
        elif self._tip_hex is not None:
            QToolTip.hideText()
            self._tip_hex = None
        return False

    def mouse_double_click(self, view, event) -> bool:
        # The icon layer comes first and takes double-clicks on icons and while placing.
        if event.button() != Qt.LeftButton or not self.c.gm_view():
            return False
        if getattr(getattr(view, "tool", None), "value", "select") != "select":
            return False
        hexpos = view.hex_at(event.position())
        if hexpos is None:
            return False
        QTimer.singleShot(0, lambda: self.c.edit_note(hexpos))
        return True

    def mouse_press(self, view, event) -> bool:
        return False

    mouse_release = mouse_press


class NotesController:
    def __init__(self, window) -> None:
        self.window = window
        self.overlay = NotesOverlay(self)
        window.map_view.overlays.append(self.overlay)  # on top of the icons
        self.note_label = QLabel("–")
        self.note_label.setWordWrap(True)
        self.note_label.setTextFormat(Qt.PlainText)
        self.note_btn = QPushButton("Add note…")
        self.note_btn.setToolTip(
            "A note only you see, e.g. what a demon here wants or what happened here. "
            "Hover over a hex to read its note; double-click an empty hex to edit it."
        )
        self.note_btn.clicked.connect(lambda: self.edit_note())

    @property
    def world(self):
        return self.window.world

    def gm_view(self) -> bool:
        return self.window.players.viewer is None

    def sidebar_row(self) -> QWidget:
        row = QWidget()
        lay = QVBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.note_label)
        buttons = QHBoxLayout()
        buttons.addWidget(self.note_btn)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        return row

    def install_menu(self, map_menu) -> None:
        a = self.window._act(map_menu, "Hex &note…", lambda: self.edit_note(), "Ctrl+Shift+N")
        a.setToolTip("Add or edit the GM note on the selected hex")
        self.menu_action = a

    # ---- refresh ------------------------------------------------------------------
    def refresh(self) -> None:
        hexpos = self.window.map_view.selected
        w = self.world
        gm = self.gm_view()
        has_hex = hexpos is not None and w is not None and w.in_bounds(*hexpos)
        self.note_btn.setEnabled(has_hex and gm)
        self.menu_action.setEnabled(gm)
        if not gm:
            self.note_label.setText("Hidden in a player's vision view")
            self.note_btn.setText("Add note…")
            return
        text = note_at(w, hexpos) if has_hex else ""
        shown = text if len(text) <= SIDEBAR_CHARS else text[: SIDEBAR_CHARS - 1].rstrip() + "…"
        self.note_label.setText(shown or "–")
        self.note_label.setToolTip(text)
        self.note_btn.setText("Edit note…" if text else "Add note…")

    # ---- commands -----------------------------------------------------------------
    def edit_note(self, hexpos: tuple[int, int] | None = None) -> bool:
        """Open the note dialog for a hex (the selected one by default). True if it changed."""
        w = self.world
        if not self.gm_view():
            return False
        hexpos = hexpos or self.window.map_view.selected
        if hexpos is None or not w.in_bounds(*hexpos):
            self.window.statusBar().showMessage("Select a hex first, then add its note.", 4000)
            return False
        old = note_at(w, hexpos)
        dlg = NoteDialog(format_coord(*hexpos, w.width, w.height), old, self.window)
        if dlg.exec() != QDialog.Accepted:
            return False
        return self.set_note(hexpos, dlg.text())

    def set_note(self, hexpos: tuple[int, int], text: str) -> bool:
        if clean_note(text) == note_at(self.world, hexpos):
            return False
        self.window.do(SetHexNoteAction(*hexpos, text))
        return True

