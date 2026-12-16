"""Start the app: `hexmap [world-file]` or `python -m hexmap [world-file]`."""

from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication

    from hexmap.ui.main_window import MainWindow

    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Hexmap")
    window = MainWindow()
    window.show()
    restored = window.offer_restore()
    if len(argv) > 1 and not restored:
        window.open_path(Path(argv[1]))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
