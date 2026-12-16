"""Export menu entries and the End round button."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

from hexmap.model.exports import FORMATS, export_filename
from hexmap.model.memory import advance_round_action
from hexmap.model.players import player_by_id
from hexmap.ui.export import MapExport, export_all

FILTERS = {"pdf": "PDF (*.pdf)", "jpg": "JPEG image (*.jpg *.jpeg)"}


class ExportController:
    def __init__(self, window) -> None:
        self.window = window

    @property
    def world(self):
        return self.window.world

    def _library(self):
        return self.window.icons.library

    def _images(self):
        return self.window.icons.images

    def install_menu(self, file_menu, before) -> None:
        w = self.window
        a = QAction("&Export map…", w)
        a.setShortcut(QKeySequence("Ctrl+P"))
        a.setToolTip("Export the map shown in the vision view: one player's, or the whole world")
        a.triggered.connect(self.export_current)
        file_menu.insertAction(before, a)
        b = QAction("Export &all maps…", w)
        b.triggered.connect(lambda: self.export_all_maps(ask_folder=True))
        file_menu.insertAction(before, b)
        file_menu.insertSeparator(before)

    def build_toolbar(self, tb) -> None:
        self.end_round_btn = QPushButton("End round")
        self.end_round_btn.setToolTip(
            "Recalculate vision, save the round's memory, autosave, advance the round, "
            "and export every player's map and the world map for the new round"
        )
        self.end_round_btn.clicked.connect(lambda: self.end_round())
        tb.addWidget(self.end_round_btn)

    # ---- folders -----------------------------------------------------------------------
    def _default_folder(self) -> str:
        if self.world.settings.export_folder:
            return self.world.settings.export_folder
        if self.window.path:
            return str(Path(self.window.path).parent / "exports")
        return str(Path.home())

    def _ask_folder(self) -> Path | None:
        folder = QFileDialog.getExistingDirectory(self.window, "Export maps to folder", self._default_folder())
        if not folder:
            return None
        # remembered with the world; not an undoable edit
        self.world.settings.export_folder = folder
        return Path(folder)

    # ---- commands ----------------------------------------------------------------------
    def export_current(self) -> Path | None:
        w = self.world
        viewer = self.window.players.viewer
        fmt = w.settings.export_format if w.settings.export_format in FORMATS else "pdf"
        name = "world" if viewer is None else player_by_id(w, viewer).name
        suggested = str(Path(self._default_folder()) / export_filename(w.round, name, fmt))
        filters = ";;".join(FILTERS[f] for f in (fmt, *[f for f in FORMATS if f != fmt]))
        path, chosen = QFileDialog.getSaveFileName(self.window, "Export map", suggested, filters)
        if not path:
            return None
        p = Path(path)
        fmt = "jpg" if p.suffix.lower() in (".jpg", ".jpeg") or (not p.suffix and "JPEG" in chosen) else "pdf"
        if not p.suffix:
            p = p.with_suffix(f".{fmt}")
        self.window.players.recalculate()
        try:
            MapExport(w, viewer, self._library(), self._images()).save(p, fmt)
        except OSError as exc:
            QMessageBox.critical(self.window, "Export failed", str(exc))
            return None
        self.window.statusBar().showMessage(f"Exported {p.name}", 5000)
        return p

    def export_all_maps(self, ask_folder: bool = False, quiet: bool = False) -> list[Path]:
        w = self.world
        folder = Path(w.settings.export_folder) if w.settings.export_folder and not ask_folder else self._ask_folder()
        if folder is None:
            return []
        fmt = w.settings.export_format if w.settings.export_format in FORMATS else "pdf"
        try:
            paths = export_all(w, folder, fmt, self._library(), self._images())
        except OSError as exc:
            QMessageBox.critical(self.window, "Export failed", str(exc))
            return []
        msg = f"Exported {len(paths)} map{'s' if len(paths) != 1 else ''} to {folder}"
        self.window.statusBar().showMessage(msg, 8000)
        if not quiet:
            QMessageBox.information(self.window, "Maps exported", msg + ":\n\n" + "\n".join(p.name for p in paths))
        return paths

    def end_round(self, confirm: bool = True) -> list[Path]:
        w = self.world
        if confirm and QMessageBox.question(
            self.window, "End round",
            f"End round {w.round}?\n\nThis recalculates vision, saves the round's memory, autosaves, "
            f"advances to round {w.round + 1} and exports every player's map and the world map.",
        ) != QMessageBox.Yes:
            return []
        if not w.settings.export_folder and self._ask_folder() is None:
            return []
        win = self.window
        win.players.recalculate()  # 1. recalculate vision for every player
        win.do(advance_round_action(w, w.round + 1))  # 2. save the round's memory, 4. advance
        win.autosave_if_due(force=True)  # 3. autosave
        win.players.recalculate()  # vision for the new round, which the exports show
        return self.export_all_maps(quiet=True)  # 5. export
