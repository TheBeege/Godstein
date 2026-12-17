# Hexmap world tool

A desktop app for a game master to build and run a hexmap world for a Godstein TRPG.
The full specification is in [docs/hexmap_spec.md](docs/hexmap_spec.md). It is being
built in the stages that spec lists.

## Screenshots

The world below is a made-up demo (a 48×34 map called Eldoria with three players),
built only for these pictures.

**GM view of the whole world:** terrain painted with the palette, and icons for cities,
villages, a dragon, sacred sites and so on.

![The main window in the GM view, showing the whole world map](docs/screenshots/gm-world-view.png)

**Zoomed in:** hex coordinates, terrain patterns, and owner names under each icon in the
player's colour. Hidden icons are drawn in purple.

![The GM view zoomed in, with hex coordinates and icon owners](docs/screenshots/gm-zoomed-in.png)

**One player's vision view in round 2:** only what Alice sees now. Hatched hexes are
ones she saw in an earlier round and remembers; white hexes she has never seen.

![Alice's vision view, with remembered hexes hatched and unseen hexes white](docs/screenshots/player-vision-view.png)

**Exported player map:** what *End round* or *Export map…* writes for a player, with the
round, "seen round N" labels in the margin and a legend.

![Alice's exported round 2 map with legend](docs/screenshots/player-map-export.png)

**Player settings:** colour, vision range, per-terrain vision costs and custom variables.

<img src="docs/screenshots/player-dialog.png" alt="The player edit dialog" width="260">

## Status: all six stages

**Stage 1 – map, view and files**

- Every world has a name, set in *File → New world…* and changed with *Map → Rename world…*. It shows in the window title and the sidebar, is suggested as the file name when saving, and names the export folder and files. Older world files take their file name as the world name.

- Main window with a sidebar, the map area, a round counter and the vision view selector. New worlds start at round 0, the setup round: the first End round exports the initial placements as round 0. Resizing warns from round 1 on, once players have maps.
- New worlds from 10×10 up to 300×300 hexes (default 100×75, flat side up, all ocean).
- Zoom with the mouse wheel; pan by dragging with the middle or right mouse button, or with the arrow keys. *View → Fit map to window* (Ctrl+0) recentres.
- Hex coordinates like `034012` (column 34, row 12), drawn once you zoom in far enough to read them.
- Point-up / flat-side-up toggle (*Map → Toggle hex orientation*, Ctrl+T).
- Resizing (*Map → Resize…*) adds or removes columns and rows on the right and bottom only, with the warnings the spec asks for.
- Wrap-around setting (*Map → Wrap-around*), which offers to add a column or row when the hexes would not line up.
- World settings, with "Save as default for new worlds".
- Saving and opening worlds as one `.hexworld` file with a format version.

**Stage 2 – terrain and painting**

- Terrain palette in the sidebar. Picking a terrain turns the mouse into a brush.
- Tools: **Brush** (B) with a radius of 1 hex up to 10, changed with `[` and `]` and shown as an outline; **Fill** (F) for a connected area; **Rectangle** (R) to drag a box; **Select** (Esc).
- **Eyedropper:** right-click a hex (without dragging) to pick up its terrain. Right-drag still pans.
- **Only paint over** limits every tool to one terrain type.
- Brushes and fill follow wrap-around across the map edges.
- *Edit → Edit terrain types…* edits name, colour, pattern and default vision cost, adds new types and deletes them. Deleted terrain becomes Corrupted land, which can be edited but not deleted.
- Terrain patterns are drawn in a shade of the terrain colour and can be turned off in *Map → World settings*. Add your own with *Add pattern file…* in the terrain dialog, or by putting images in the patterns folder (below). A world file keeps a copy of the patterns it uses.
- Every stroke, fill and rectangle is one undo step (Ctrl+Z / Ctrl+Y); terrain type edits undo too.
- **Autosave** writes a backup every 5 minutes (change it in World settings) when something changed, and keeps the newest 5. If the app did not close properly, it offers the newest backup at the next start.

**Stage 3 – icons**

- The **Icons** box in the sidebar lists the icon types (the 16 from the spec to start with). Click one, then click hexes to place it; click it again, press Esc or pick a terrain tool to stop. New icons start hidden or visible according to their type.
- While placing, double-click a hex to place an icon and open its settings straight away (Ctrl+E also edits the icon you just placed). No tool button is lit while placing, since no terrain tool is in use.
- **Owner** (in the Icons box): pick a player, or *No owner*, before placing; every icon you place gets that owner.
- Several icons in one hex sit in a small grid so they never overlap. Click an icon to select it, drag it to another hex to move it, double-click it (or *Edit…*) to edit it.
- **Icons in selected hex** lists every icon in the hex you clicked, with its owners, and has *Edit…*, *Hide/Show* and *Delete* (also *Icons* menu: Ctrl+E, Ctrl+H, Delete).
- The edit dialog changes the type (keeping name, notes, owners and the rest), name, notes, hidden, the icon's own vision bonus, and owners. Any owner can be removed, including the last one.
- Visible icons are drawn in black and hidden ones in purple, with a thin white outline. Owner names are written under icons in each player's colour; zoomed out, they become dots in the player colour, and further out the icons are hidden too. An icon type whose image is missing is drawn as an empty hexagon.
- **Custom icons:** *Add type…* picks an image (SVG, PNG, JPG…) and its settings: name, shape group, hidden by default, gives vision, show owners on exports, vision bonus. It is saved to your icons folder. You can also put an image plus a settings file there yourself (copy one from `src/hexmap/data/icons/`), then use *Icons → Reload icons folder*. *Edit type…* changes a type for this world, and optionally for all worlds.
- A world file keeps a copy of every icon type it uses, image included, so it opens the same on another computer.
- Placing, moving, editing, deleting and type edits are all undoable.
- **Random placement** (*Random placement…* under the icon types, or *Icons → Random placement…*, Ctrl+Shift+R) places icons at random for events that change the map on their own. Pick the icon type and a number (or *every hex that fits*), then the rules: required terrain, banned terrain, icons the hex must already hold, and distance conditions such as "at least 5 hexes from" settlements or "within 3 hexes of" a city. The dialog shows how many hexes fit. One run is one undo step, and rules can be saved in the world to run again in a later round. For example: 10 monsters at least 5 hexes from any settlement, or a demon in every underworld entrance.
- Owners are stored as player ids, so renaming a player never breaks ownership.

**Stage 4 – players and vision**

- **Players** box in the sidebar: *Add…*, *Edit…* (or double-click) and *Delete*. Each player has a unique name, a colour, a vision from 0 to 15 (the maximum is in *World settings*), a vision cost for every terrain type (`default, 0.5, 1, 2, 3, 4, 5, 99`), and any number of named variables. Deleting a player warns first and removes their ownership from every icon. All of it is undoable.
- Make a player an owner in the icon's *Edit…* dialog.
- **Vision** spreads from every vision-giving icon a player owns, paying each hex's cost to see *past* it, with the icon's own hex free. Impassable hexes (99) are seen but not seen past. Icon vision bonuses add to the range and can go above 15. Scouts also reveal every icon in their range, hidden ones included. Players always see the hexes of icons they own.
- **Vision-blocking icons:** an icon type (*Edit type…*) or a single icon (*Edit…*, "Blocks vision") can block vision for players who don't own it. For them its hex is like impassable terrain: seen, but not seen past. Owners see past it as normal.
- Vision is recalculated by **Recalculate vision** in the toolbar, when the round counter goes up, when a world is opened, and when an owner, an icon or a player is removed. After other changes the toolbar says *Vision may be out of date*.
- **Vision view:** pick a player in the toolbar to see only what they see: hexes outside their vision are drawn as blank white hexes with a thin grey outline (print-friendly; exports will match), and only the icons they can see are drawn (visible icons in vision, hidden icons they own or their scouts found). Owner names follow each icon type's *show owners* setting, and a player always sees their own name. *All (GM view)* shows everything.
- Every worked example from the spec is an automated test (`tests/test_vision.py`).

**Stage 5 – map memory and round history**

- When the round counter goes up, the app recalculates vision, records what every player sees as the memory of the round being left, then moves on. It is one undo step.
- In a player's vision view, hexes they saw before but cannot see now are drawn as they last saw them, with a grey diagonal hatch and faded icons. Hovering over one says "seen round N". Hexes they never saw stay blank white.
- Seeing a hex again replaces what they remember with what is there now. Hidden icons they once saw (through a scout, or because they owned them) stay in their memory until one of their scouts looks at that hex again, so losing an icon keeps the last view it gave.
- **Going back in time:** lower the round counter to see exactly what each player knew in that round, never anything later. Advancing again from there replaces the memory of the later rounds with the newly calculated one.
- Each round stores only the hexes seen that round, which keeps world files small. Memory can be turned off in *World settings* (Map memory).

**Stage 6 – exports and End round**

- *File → Export map…* (Ctrl+P) exports the map the vision view shows: one player's, or the whole world in the GM view. Pick PNG, PDF or JPEG in the save dialog.
- *File → Export all maps…* writes every player's map and the full world map into a folder named after the world, inside the export folder you pick: `Eldoria/Eldoria_3_Alice.png`, `Eldoria/Eldoria_3_world.png` and so on (world name, round, player). Names are cleaned up for file names.
- A player's map shows only what they see now and what they remember, cropped to that area plus one hex. Remembered areas are hatched and labelled "seen round N" in the left margin; hexes they never saw are white with a thin grey outline, so it prints well. Every export has the player's name, the round, hex coordinates, and a legend of the terrain, icons and players on it.
- *World settings* sets the export format (PNG by default, or PDF or JPEG) and the resolution (pixels per hex).
- **End round** (toolbar) asks first, then recalculates vision, saves the round's memory, autosaves, exports every map numbered with the round that is ending, and advances the round as the last step. The export folder is asked for the first time, then remembered in the world. It is one undo step.

**Round history and undo**

- Every time a round ends (*End round* or raising the round counter), the app saves a snapshot of the whole GM map: terrain and icons, exactly as that round's maps were exported. It is part of the same undo step and is kept in the world file.
- *View → Round history* (Ctrl+Shift+H, or *Round history* in the toolbar) opens a panel on the right. It lists every recorded round and the round being played (*Now*), with how many terrain hexes changed and how many icons were added, removed or edited since the round before.
- **Compare:** pick any two rounds (or *now*) and the panel lists what changed: terrain grouped by change (*Forest → Hills: 3*), icons added, removed and edited (owners, hidden, name…). Click an entry to jump to its hex. *Highlight changes on the map* outlines them: orange for terrain, green for icons added, red for icons removed, blue for icons edited.
- **Go back to the end of a round:** pick a round and press *Go back to the end of round N…*. The terrain and icons return to how they were when that round ended, the round counter goes to N + 1, and the later rounds' snapshots, player memory and placement runs are removed. Players, terrain types and settings stay as they are. It is one undo step: Ctrl+Z brings the later rounds back.
![The Round history panel comparing round 1 with round 2, with the changes outlined on the map](docs/screenshots/round-history.png)

- **Random placement runs** are listed with their round and how many of their icons are still on the map. *Take back this run…* removes those icons, even rounds later or after reopening the world, as one undo step. (Right after a run, Ctrl+Z still takes it back too.)

**GM hex notes**

- Any hex can carry a free-text note that only the GM sees: what a demon wants, what happened there, what to remember next round. Select a hex and press *Add note…* in the *Selected hex* box, use *Map → Hex note…* (Ctrl+Shift+N), or double-click a hex that has no icon. Leave the text empty or press *Delete note* to remove it.
- In the GM view a small yellow note marker sits at the top of the hex, hovering over it shows the whole note, and the *Selected hex* box shows it too.
- Notes are never shown to players: not in a player's vision view (the sidebar says *Hidden in a player's vision view* and editing is off there), not in their memory, and not on any exported map, the world map included.
- Notes are saved in the world file and are undoable. Each round's snapshot keeps the notes as they were, so *Round history* counts note changes per round, lists them under *GM hex notes changed* (highlighted in purple), and going back to the end of a round brings back that round's notes.
- Shrinking the map warns about notes in the hexes it removes.

![A GM note on the selected hex, shown in the sidebar, with note markers on the map](docs/screenshots/hex-notes.png)

## Where the app keeps its files

- Defaults for new worlds: `defaults.json`
- Your own pattern images: `patterns/`
- Your own icon types: `icons/` (an image and a `.json` settings file each)
- Autosave backups: `autosave/`

all inside `%APPDATA%\Hexmap` on Windows and `~/.config/hexmap` on Linux.

## Installing

Download the file for your computer from the
[Releases page](https://github.com/ThePhobomancer/Godstein/releases). No Python needed.

- **Windows:** `Hexmap-<version>-windows-x64.exe`. It is the whole app in one file: put it
  anywhere and double-click it. Windows may warn that it is from an unknown publisher
  (the file is not code-signed); choose *More info → Run anyway*.
- **Linux, portable (no install):** `Hexmap-<version>-linux-amd64-PC` for a normal PC
  (Intel or AMD) or `Hexmap-<version>-linux-arm64-RaspberryPi-ARM` for a Raspberry Pi
  (64-bit Raspberry Pi OS) or other ARM computer. It is the whole app in one file and
  needs no admin rights. Put it anywhere, make it runnable once (right-click →
  *Properties → Permissions → Allow executing file as program*, or
  `chmod +x Hexmap-*-linux-*`), then double-click it or run it from a terminal. It
  takes a few seconds to start, since it unpacks itself each time. It does not add a
  menu entry or open `.hexworld` files on double-click; use the `.deb` below for that.
- **Linux, installed (Raspberry Pi OS 64-bit, Debian, Ubuntu):** there are two
  files. Use `hexmap_<version>_amd64_PC.deb` on a normal PC (Intel or AMD) and
  `hexmap_<version>_arm64_RaspberryPi-ARM.deb` on a Raspberry Pi or other ARM computer.
  Install it with

  ```bash
  sudo apt install ./hexmap_0.1.0_amd64_PC.deb
  ```

  which also installs the libraries Qt needs. Then start *Hexmap* from the menu (under
  Games), run `hexmap`, or double-click a `.hexworld` file. Remove it with
  `sudo apt remove hexmap`. Raspberry Pi OS needs the 64-bit version (Pi 3, 4 or 5);
  the 32-bit one is not supported by Qt for Python.

Each push to `main` builds the installers (*Actions → build installers*, downloadable
as artifacts). To publish a version, create a release on GitHub (*Releases → Draft a new
release*, new tag such as `v0.2.0`, target `main`); the installers are built and attached
to it within about ten minutes. The version in the file names comes from the tag
(`v0.2.0` gives `0.2.0`). To rebuild the installers of an existing release, run
*Actions → build installers → Run workflow* with its tag. To build one
yourself: `pip install . pyinstaller`, then `python packaging/build.py exe` on Windows
or `python packaging/build.py deb` / `python packaging/build.py portable` on Linux (add `-c packaging/linux-constraints.txt`
to the pip command there).

## Running it from source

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
- `src/hexmap/data/` – default terrain types and built-in pattern tiles (regenerate the tiles with `python tools/make_patterns.py`).
- `tests/` – pytest tests, including offscreen smoke tests of the window.

## World file format

A `.hexworld` file is gzip-compressed JSON with `"format": "hexmap-world"` and a
`"format_version"` number. When the format changes, bump `FORMAT_VERSION` in
`src/hexmap/model/storage.py` and add a step to `MIGRATIONS` that upgrades the
previous version, so older worlds still open. Files from a newer app version are
refused with a message rather than half-read.
