# Hexmap world tool – specification (v2)

## 1. Overview

Build a desktop application in Python for managing a hexmap for a board game. One game master (GM) uses the app on one computer to build and run the world, and exports maps for the players to reference each round. It is not a multi-user or networked application.

- Runs on Linux and Windows. Use Python 3.11 or later and PySide6 (Qt) for the interface. Package it so it can be distributed as a Windows .exe (for example with PyInstaller).
- In general, values and options should be editable and expandable: terrain types, icon types, patterns and default settings are data, not hard-coded.
- Settings have app-wide defaults that are used for new worlds. Each world keeps its own copy, which can be changed for that world only. Provide a "save as default for new worlds" option.

### How to build it

Build in stages, and make sure each stage works and is tested before starting the next:

1. Main window, hexmap rendering, zoom/pan, coordinates, saving and loading.
2. Terrain types, terrain painting tools, undo/redo, autosave.
3. Icons: placing, editing, ownership, custom icon files.
4. Players, vision calculation, vision view.
5. Map memory and round history.
6. Exports and the End round button.

Every change to the world goes through a single action system from stage 1, so that undo/redo and autosave work for every feature added later. Write automated tests for the vision rules, including every worked example in section 6.

## 2. User interface

- A **sidebar** with tool buttons, terrain and painting tools, information about the selected hex and icons, and the list of players.
- A larger **map area** showing the whole hexmap, with zoom (mouse wheel) and pan (drag with the middle or right mouse button, or the arrow keys).
- A **round counter** that the GM can increase or decrease. A new world starts at **round 0**, the setup: the first maps exported (at the end of round 0) show only the initial placements.
- A **vision view selector**: "All (GM view)" or one player. Only one player's vision can be shown at a time.

## 3. Worlds and map management

- Each world map and all connected information is saved as one file, so different worlds can be opened without losing information.
- Each world has a **name**, set when it is created and changeable at any time. It is shown in the window title, suggested as the file name when saving, and used for the export folder and file names (section 9), so files from different worlds are easy to tell apart and never overwrite each other.
- Map size can be set from 10×10 up to 300×300 hexes. The default for a new world is 100 wide by 75 tall, flat side up. A new world starts as all ocean.
- **Hex orientation toggle:** point up or flat side up. Switching keeps all terrain and icons in the same column and row.
- **Resizing** adds or removes columns and rows on the right and bottom only, so existing coordinates never change. The map can be resized at any time, but:
  - show a warning if the round counter is 1 or higher (play has begun, and players already have maps);
  - when shrinking, warn and list the hexes with icons that will be deleted.
- **Wrap-around** (world setting): off (default), left to right, top to bottom, or both. When an edge wraps, vision continues across it onto the opposite edge. When wrap-around is off, vision stops at the map edge.
  - For the hexes to line up across a wrapped edge, flat-side-up maps need an even number of columns to wrap left to right, and point-up maps need an even number of rows to wrap top to bottom.
  - If turning on wrap-around, switching hex orientation or resizing would break this, show a warning that a column or row must be added (on the right or bottom). Add it only if the GM accepts; otherwise keep the previous setting or size.

## 4. Hexmap rendering

### Coordinates

- Each hex has a column and a row number, both starting at 1, displayed like `034012` (column 34, row 12; no separator).
- Both numbers are zero-padded to the number of digits of the largest map dimension (2 or 3 digits), and the padding stays fixed for that map size.
- Coordinates are only drawn when zoomed in far enough to be readable.

### Terrain

Each hex has one terrain type. Each terrain type has a name, a colour, a pattern and a default vision cost, all editable. The GM can add new terrain types. The default terrain types:

| Terrain | Colour | Hex code | Pattern | Default vision cost |
|---|---|---|---|---|
| Grassland | light green | #9CCF6A | none (plain) | 1 |
| Forest | dark green | #2F6B33 | small tree triangles | 2 |
| Hills | tan | #C9A66B | small arcs | 2 |
| Swamp | teal | #3A8C80 | short horizontal dashes (reeds) | 3 |
| Desert | yellow | #EED45E | fine dots | 3 |
| Badlands | orange | #D9772B | broken diagonal lines | 3 |
| Tundra | off-white | #EEF0EA | sparse small crosses | 3 |
| Mountain | brown | #7A5230 | peaks (inverted V) | 99 (impassable) |
| Glacier | pale ice blue | #BFE4F2 | crack lines | 99 (impassable) |
| Ocean | deep blue | #2E6AB0 | wave lines | 99 (impassable) |
| Corrupted land | dark charcoal grey | #4A4446 | jagged cracks | 3 |

- Patterns are drawn in a slightly darker or lighter shade of the terrain colour, so terrain can be told apart without relying on colour alone (for example by colourblind players). Patterns can be turned off in settings.
- Patterns are image files in a `patterns` folder. The GM can add new pattern files and assign them to new or existing terrain types.
- **Deleting a terrain type** is a rare admin action, behind a confirmation. All hexes of the deleted terrain become **Corrupted land**, and any player settings for the deleted terrain are removed. Corrupted land is also used for any hex whose terrain type is missing, for example in a world file that refers to a terrain that no longer exists. Corrupted land is protected: it cannot be deleted, but its colour, pattern and vision cost can be edited like any other terrain. Every other terrain type, including grassland, can be deleted.

### Zoom levels

- At low zoom, draw from a cached image of the map so it stays responsive at 300×300.
- Coordinates, icons and owner names are hidden when zoomed out too far to read or recognise them. When owner names are hidden, show a small dot in each owner's player colour instead.

## 5. Terrain painting

- Selecting a terrain in the sidebar turns the mouse into a brush: click or drag to paint hexes.
- Brush size is adjustable from 1 hex up to a radius of 10 hexes, with keyboard shortcuts `[` and `]`. A preview outline shows which hexes will change.
- **Fill:** change a connected area of the same terrain in one click.
- **Rectangle:** drag a box to paint every hex inside it.
- **Eyedropper:** right-click a hex to pick up its terrain.
- **Only paint over:** optional setting that limits the brush to one terrain type.
- Each stroke, fill or rectangle is one undo step.

## 6. Players and vision

### Players

- A button adds a new player. Each player has a name, a colour and a set of variables, all editable at any time.
- Player names must be unique; the app refuses a duplicate name.
- A player can be deleted after a warning. Deleting a player removes their ownership from all icons.
- **Vision:** a number from 0 to 15 inclusive. 15 is a soft cap based on the expected scope of play: the maximum is an editable setting, and icon vision bonuses may take an icon's range above it.
- **Terrain costs:** for each terrain type, a dropdown with `default, 0.5, 1, 2, 3, 4, 5, 99`. "Default" uses the terrain type's default vision cost. Any other value overrides it for that player. 99 means impassable.

### Vision rules

- Vision is calculated as a path from each vision-giving icon the player owns. The icon's own hex is free and always visible.
- The cost of a hex is paid to **see past** it, not to see into it. A hex is visible if it can be reached by a path whose total cost, counting every hex passed through before it, is less than or equal to the player's vision.
- With cost 0.5, a player sees past two hexes of that terrain for every point of vision.
- Impassable hexes (cost 99) can be seen, but the player cannot see past them. Hexes behind them are only visible if a path around them is cheap enough.
- **Vision bonus:** each icon type has a vision bonus, 0 by default, which can be overridden on an individual icon. That icon's vision range is the player's vision plus the bonus, and the bonus may take the total above 15.
- Players always see the hexes of icons they own.
- Each icon type has a "gives vision" setting. By default, square and hexagon icons give vision. Circle icons, triangle icons, Sacred Sites and Artifacts do not.
- **Scouts** use the vision and terrain costs of the player who owns them, and reveal every icon in their range, including hidden icons.
- An icon with several owners gives vision to each owner. When an owner is removed or an icon is deleted, that player's vision is recalculated.
- Terrain under an icon does not change vision costs.
- **Vision-blocking icons:** an icon can block vision for players who do not own it (for example a monster guarding a pass). For every player who is not one of its owners, the icon's hex counts as impassable: they can see into it, but not past it, so hexes behind it are only visible by a path around it. Its owners see past it as normal, and a player's own icon in the same hex still gives vision from that hex. A hidden icon blocks too. Each icon type has a "blocks vision for non-owners" setting (off by default), which can be overridden on an individual icon.
- Vision is recalculated when the GM clicks "Recalculate vision" and when the round advances.

### Worked examples (use as tests)

1. A player owns an icon and has 3 vision. Going out from the icon through grassland (1), hills (2), grassland: the player sees the first grassland, the hills, and the second grassland, but nothing past the second grassland (1 + 2 = 3 points spent to reach it).
2. A player with 2 vision next to an ocean hex sees the ocean hex but nothing past it.
3. A player with grassland cost 0.5 and 2 vision sees past 4 grassland hexes and into the 5th.

### Vision view

- Selecting a player in the vision view selector shows only what that player can see, plus their remembered hexes (section 8). Selecting "All" shows the whole map.
- **Unknown hexes** (neither seen nor remembered) are drawn white with a thin light grey outline, never dark or black, so player maps print well. The vision view and the exports draw them the same way.

## 7. Icons

- Icons represent locations and things on the map. Each icon has a type, a name, notes, a visible or hidden state, and zero or more owners.
- Multiple icons can be in one hex. They are arranged in a small grid inside the hex so they never overlap, and the GM can click to select an individual icon.
- The GM can place, move, edit and delete icons, change their type without losing other information, add and remove owners (including the last owner), and set them visible or hidden.
- **Owner for new icons:** next to the icon types, the GM picks one player or "No owner". Every icon placed while it is set gets that player as its owner. It stays set until changed, and goes back to "No owner" if that player is deleted.
- Visible icons are drawn in black and hidden icons in purple. Every icon has a thin white outline so it stays readable on dark terrain.
- Owner names are shown next to icons (all owners for a shared icon), in each player's colour.

### Icon types

Icon types are defined by image files in an `icons` folder, each with a small settings file (for example JSON) that holds:

- name, shape group (square, circle, triangle, hexagon);
- hidden by default (yes/no);
- gives vision (yes/no);
- show owners on player exports (yes/no);
- vision bonus (number, default 0);
- blocks vision for non-owners (yes/no, default no).

The GM can add custom icons by adding an image and settings file to the folder. When a world uses an icon, the icon's image and settings are stored inside the world file, so the world opens correctly on another computer. If an icon image is missing, show an empty hexagon as a placeholder.

Default icon types:

| Icon | Image | Hidden by default | Gives vision | Shows owners |
|---|---|---|---|---|
| Hamlet | square with H | no | yes | yes |
| Village | square with V | no | yes | yes |
| Town | square with T | no | yes | yes |
| City | square with C | no | yes | yes |
| Metropolis | square with M | no | yes | yes |
| Fortress | square with F | no | yes | yes |
| Monster | circle with M | no | no | no |
| Beast | circle with B | no | no | no |
| Demon | circle with D | no | no | no |
| Dragon | circle with DR | no | no | no |
| Landmark | triangle | no | no | no |
| Underworld entrance | triangle with U | yes | no | no |
| Enchant | triangle with E | no | no | no |
| Sacred Site | hexagon with SS | yes | no | yes |
| Artifact | hexagon with A | yes | no | yes |
| Scout | hexagon with S | yes | yes | yes |

### Random placement

Events can change the map on their own, independent of the players' choices: monsters appear, a dragon wakes, demons come out of the underworld. **Icons > Random placement…** (also a button under the icon types) places icons of one type at random on hexes that fit rules:

- **How many:** a set number, or every hex that fits.
- **Required terrain:** the hex must be one of the ticked terrains (none ticked: any terrain).
- **Banned terrain:** the hex must not be any of the ticked terrains.
- **Hex must hold:** the hex must already hold at least one icon of the ticked types.
- **Distance conditions**, any number of them: "at least N hexes from" or "within N hexes of" icons of the chosen types. A shortcut ticks every settlement (hamlet, village, town, city, metropolis). Distance is counted in steps across the map and honours wrap-around. Icons placed in the same run count too, so "at least 3 hexes from Monster" while placing monsters spreads them out.
- By default a hex that already holds the type being placed is skipped, so running "demons in every underworld entrance" twice does not double them. Placed icons are visible or hidden as their type says, unless the GM picks otherwise. They have no owner.

The dialog shows how many hexes fit while the GM sets the rules. If fewer hexes fit than the number asked for, as many as fit are placed and the GM is told. One run is one undo step. Rules can be saved by name in the world, to run the same event again in a later round.

Examples: 10 monsters at least 5 hexes from any settlement; a demon in every hex with an underworld entrance.

### Who sees what

- **GM view:** everything, including all owners of every icon.
- **A player's view and exports:** the terrain of hexes in vision; visible icons in vision; hidden icons they own; hidden icons revealed by their scouts; and their remembered hexes. Owner names are shown only for icon types with "show owners" on, except that a player always sees their own name on icons they own.

## 8. Map memory and rounds

- **Map memory** (world setting, on by default): every hex a player has seen is remembered after it leaves their vision, together with its terrain and every icon they saw there. This includes hidden icons revealed by scouts or seen because the player owned them, so a player who loses ownership of an icon keeps the last view it gave them.
- Remembered hexes outside current vision are drawn with a grey diagonal hatch over the terrain and with faded icons. The hatch must look clearly different from the terrain patterns.
- When a player sees a remembered hex again, its terrain and visible icons are replaced with what they see now. A remembered hidden icon is only removed from memory when one of the player's scouts sees that hex again.
- Memory is stored for each round. Lowering the round counter shows exactly what each player knew in that round; information from later rounds is never shown. When the GM advances again from the lower round, the old later-round memory is replaced with the newly calculated one. To keep save files small, store only what changed each round.

## 9. Exports

- Player maps can be exported as PNG (the default), PDF or JPEG, in full colour. The format is a world setting.
- A player's map shows only what that player sees (section 7, "Who sees what"), plus remembered hexes. Unknown hexes are white with a thin light grey outline (section 6, "Vision view"), so the export prints without large dark areas. Each remembered area is labelled "seen round N" in the margin of the export, next to that area.
- Every export includes the player's name, the round number, hex coordinates, a terrain legend and an icon legend.
- One action exports every player's map and a full world map as separate files, into a folder named after the world (inside the chosen export folder), named `worldname_round#_playername` and `worldname_round#_world` (for example `Eldoria/Eldoria_3_Alice.png`, `Eldoria/Eldoria_3_world.png`). World and player names are cleaned up for use in file and folder names.
- Exports are cropped to the area the player can see or remember, plus a small margin. The export resolution (pixels per hex) is a setting; PNG and JPEG files are drawn at twice that so small text stays sharp. Hex coordinates are printed in a clear, slightly bold font with a thin halo so they read on any terrain; in a hex with icons the coordinate moves to the top, above the icon, so it never collides with owner names.

### End round button

One button that, after a confirmation:

1. recalculates vision for every player;
2. saves the round's memory;
3. autosaves;
4. exports all player maps and the world map for the round that is ending, numbered with that round;
5. advances the round counter by 1, as the last step.

## 10. Saving, undo and autosave

- Each world is saved as one file containing: the map, terrain settings, icon types used (with images), icons, players, round counter, memory for every round, and world settings.
- Every save file includes a format version number, so worlds made with older versions of the app can still be opened after updates.
- **Undo/redo** (Ctrl+Z / Ctrl+Y) covers all edits: terrain painting, icon changes, player changes, resizing and round changes. The history holds at least 100 steps and is cleared when a different world is loaded.
- **Autosave** writes a backup every 5 minutes (adjustable) and keeps the last 5 backups. On startup after a crash, the app offers to restore the newest backup.
