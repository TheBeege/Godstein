"""Export menu entries and the End round button."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

from hexmap.model.exports import FORMATS, export_filename, world_map_filename
from hexmap.model.actions import CompoundAction, SetRoundAction
from hexmap.model.memory import record_round_action
from hexmap.model.players import player_by_id
from hexmap.ui.export import MapExport, export_all, world_export_folder

FILTERS = {"png": "PNG image (*.png)", "pdf": "PDF (*.pdf)", "jpg": "JPEG image (*.jpg *.jpeg)"}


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
    def _saved_folder(self) -> Path | None:
        """The world's export folder, if it can be used on this computer. A world
        opened on another computer carries a path that may not exist there."""
        folder = self.world.settings.export_folder
        if not folder:
            return None
        path = Path(folder)
        if not path.is_absolute():
            return None
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        return path

    def _default_folder(self) -> str:
        saved = self._saved_folder()
        if saved is not None:
            return str(saved)
        if self.window.path:
            return str(Path(self.window.path).parent / "exports")
        return str(Path.home())

    def _ask_folder(self) -> Path | None:
        folder = QFileDialog.getExistingDirectory(self.window, "Export maps to folder", self._default_folder())
        if not folder:
            return None
        # remembered with the world; not an undoable edit, but the world needs saving
        if folder != self.world.settings.export_folder:
            self.world.settings.export_folder = folder
            self.window.history.mark_dirty()
            self.window._refresh_title()
        return Path(folder)

    # ---- commands ----------------------------------------------------------------------
    def export_current(self) -> Path | None:
        w = self.world
        viewer = self.window.players.viewer
        fmt = w.settings.export_format if w.settings.export_format in FORMATS else FORMATS[0]
        fname = (world_map_filename(w.name, w.round, fmt) if viewer is None
                 else export_filename(w.name, w.round, player_by_id(w, viewer).name, fmt))
        suggested = str(world_export_folder(w, Path(self._default_folder())) / fname)
        filters = ";;".join(FILTERS[f] for f in (fmt, *[f for f in FORMATS if f != fmt]))
        path, chosen = QFileDialog.getSaveFileName(self.window, "Export map", suggested, filters)
        if not path:
            return None
        p = Path(path)
        by_suffix = {".png": "png", ".pdf": "pdf", ".jpg": "jpg", ".jpeg": "jpg"}
        if p.suffix.lower() in by_suffix:
            fmt = by_suffix[p.suffix.lower()]
        else:  # no or unknown extension: use the type picked in the dialog
            fmt = next((f for f, label in FILTERS.items() if label == chosen), fmt)
            p = p.with_name(p.name + f".{fmt}")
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
        folder = None if ask_folder else self._saved_folder()
        if folder is None:
            folder = self._ask_folder()
        if folder is None:
            return []
        fmt = w.settings.export_format if w.settings.export_format in FORMATS else FORMATS[0]
        try:
            paths = export_all(w, folder, fmt, self._library(), self._images())
        except OSError as exc:
            QMessageBox.critical(self.window, "Export failed", str(exc))
            return []
        msg = f"Exported {len(paths)} map{'s' if len(paths) != 1 else ''} to {world_export_folder(w, folder)}"
        self.window.statusBar().showMessage(msg, 8000)
        if not quiet:
            QMessageBox.information(self.window, "Maps exported", msg + ":\n\n" + "\n".join(p.name for p in paths))
        return paths

    def end_round(self, confirm: bool = True) -> list[Path]:
        w = self.world
        if confirm and QMessageBox.question(
            self.window, "End round",
            f"End round {w.round}?\n\nThis recalculates vision, saves the round's memory, autosaves, "
            f"exports every player's map and the world map for round {w.round}, "
            f"and then advances to round {w.round + 1}.",
        ) != QMessageBox.Yes:
            return []
        if self._saved_folder() is None and self._ask_folder() is None:
            return []
        win = self.window
        ending = w.round
        win.players.recalculate()  # 1. recalculate vision for every player
        record = record_round_action(w, ending)
        win.do(record)  # 2. save the round's memory and a snapshot of the map
        win.autosave_if_due(force=True)  # 3. autosave
        paths = self.export_all_maps(quiet=True)  # 4. export, numbered with the round that is ending
        if not paths and QMessageBox.question(
            self.window, "End round",
            f"The maps for round {ending} were not exported.\n\n"
            f"Advance to round {ending + 1} anyway?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            win.history.undo()  # take back the recorded memory: the round stays as it was
            win.players.recalculate()
            return []
        # 5. advance the round last. Saving the memory and advancing undo as one step.
        advance = SetRoundAction(ending + 1)
        advance.apply(w)
        win.history.replace_last(CompoundAction("End round", [record, advance]))
        win.players.recalculate()
        return paths
