# Hexmap world tool

A desktop app for a game master to build and run a hexmap world for a board game.
The full specification is in [docs/hexmap_spec.md](docs/hexmap_spec.md). It is being
built in the stages that spec lists.

## Status: stage 1

- Main window with a sidebar, the map area, a round counter and the vision view selector.
- New worlds from 10×10 up to 300×300 hexes (default 100×75, flat side up, all ocean).
- Zoom with the mouse wheel; pan by dragging with the middle or right mouse button, or with the arrow keys. *View → Fit map to window* (Ctrl+0) recentres.
- Hex coordinates like `034-012`, drawn once you zoom in far enough to read them.
- Point-up / flat-side-up toggle (*Map → Toggle hex orientation*, Ctrl+T).
- Resizing (*Map → Resize…*) adds or removes columns and rows on the right and bottom only, with the warnings the spec asks for.
- Wrap-around setting (*Map → Wrap-around*), which offers to add a column or row when the hexes would not line up.
- World settings, with "Save as default for new worlds".
- Saving and opening worlds as one `.hexworld` file with a format version.
- Undo and redo (Ctrl+Z / Ctrl+Y) for every change, through one action system that later stages build on.

Terrain painting, icons, players, vision, memory and exports arrive in stages 2 to 6.

## Running it

You need Python 3.11 or newer.

**Windows (PowerShell):**

```powershell
git clone https://github.com/ThePhobomancer/godstein.git
cd godstein
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
hexmap
```

**Linux** (including Raspberry Pi OS):

Qt 6.5 and newer needs the `xcb-cursor` library to open a window under X11. Without it
the app stops with "Could not load the Qt platform plugin "xcb"". Install it first
(Debian, Ubuntu, Raspberry Pi OS):

```bash
sudo apt install libxcb-cursor0
```

Then:

```bash
git clone https://github.com/ThePhobomancer/godstein.git
cd godstein
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
hexmap
```

`python -m hexmap` works too, and `hexmap path/to/world.hexworld` opens a world directly.

## Tests

```bash
pytest
```

On a Linux machine without a display, run `QT_QPA_PLATFORM=offscreen pytest`.

## Code layout

- `src/hexmap/model/` – the world, geometry, actions (undo/redo), rules and file format. No Qt here, so it is easy to test.
- `src/hexmap/ui/` – the PySide6 window, map view and dialogs.
- `src/hexmap/data/` – default terrain types as data.
- `tests/` – pytest tests, including offscreen smoke tests of the window.

## World file format

A `.hexworld` file is gzip-compressed JSON with `"format": "hexmap-world"` and a
`"format_version"` number. When the format changes, bump `FORMAT_VERSION` in
`src/hexmap/model/storage.py` and add a step to `MIGRATIONS` that upgrades the
previous version, so older worlds still open. Files from a newer app version are
refused with a message rather than half-read.
