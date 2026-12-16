"""Start the app: `hexmap [world-file]` or `python -m hexmap [world-file]`.

`hexmap --self-test` starts the app without showing it, draws a small world with
icons and players, exports it as PNG, PDF and JPEG, and exits with 0 if all of
that worked. The installers' build checks the finished program with it.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _app_icon():
    from importlib import resources

    from PySide6.QtGui import QIcon

    return QIcon(str(resources.files("hexmap.data").joinpath("app_icon.png")))


def self_test() -> int:
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hexmap.model.icons import load_library
    from hexmap.model.players import Player
    from hexmap.model.vision import calculate_vision
    from hexmap.model.world import Icon, World
    from hexmap.ui.export import export_all
    from hexmap.ui.icon_images import IconImages

    app = QApplication.instance() or QApplication(["hexmap", "--self-test"])
    library, problems = load_library()
    if len(library) < 16 or problems:
        print(f"self-test: icon library incomplete ({len(library)} types; {problems})")
        return 1
    images = IconImages()
    if any(images.is_placeholder(t) for t in library.values()):
        print("self-test: some built-in icon images could not be read (SVG support missing?)")
        return 1
    w = World(12, 10)
    w.name = "Self test"
    w.players = [Player("p1", "Alice", vision=2)]
    w.icons = [Icon(1, "town", 3, 3, owners=["p1"]), Icon(2, "scout", 5, 5, owners=["p1"], hidden=True)]
    calculate_vision(w, library)
    with tempfile.TemporaryDirectory() as tmp:
        for fmt in ("png", "pdf", "jpg"):
            paths = export_all(w, Path(tmp), fmt, library, images)
            if not all(p.stat().st_size > 1000 for p in paths):
                print(f"self-test: {fmt} export failed")
                return 1
    del app
    print("self-test: ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if "--self-test" in argv[1:]:
        return self_test()
    if "--version" in argv[1:]:
        from hexmap import __version__

        print(f"hexmap {__version__}")
        return 0

    from PySide6.QtWidgets import QApplication

    from hexmap.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Hexmap")
    app.setDesktopFileName("hexmap")  # matches hexmap.desktop, so Linux docks show the right icon
    app.setWindowIcon(_app_icon())
    window = MainWindow()
    window.show()
    restored = window.offer_restore()
    if len(argv) > 1 and not restored:
        window.open_path(Path(argv[1]))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
