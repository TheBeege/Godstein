"""GM hex notes: a free-text note on any hex, for the GM only.

    world.hex_notes[(col, row)] = "The demon here wants the bell of Ostra back."

Notes are kept in the world file and in each round's snapshot, so the Round history
shows when a note was added, changed or removed, and going back to an earlier round
brings back that round's notes. They are never part of what a player sees: not in a
player's vision view, their memory, or any export.
"""

from __future__ import annotations

from hexmap.model.actions import Action
from hexmap.model.world import World

NOTES = "notes"  # hex notes changed: redraw the note markers

Hex = tuple[int, int]


def clean_note(text: str) -> str:
    """Notes keep their line breaks; whitespace at either end is dropped."""
    return text.replace("\r\n", "\n").strip()


def note_at(world: World, hexpos: Hex | None) -> str:
    if hexpos is None:
        return ""
    return world.hex_notes.get(tuple(hexpos), "")


class SetHexNoteAction(Action):
    """Set, change or (with empty text) remove the note on one hex."""

    affects = frozenset({NOTES})

    def __init__(self, col: int, row: int, text: str) -> None:
        self.hex = (col, row)
        self.text = clean_note(text)
        self._old = ""
        self.label = "Edit hex note" if self.text else "Delete hex note"

    def apply(self, world: World) -> None:
        if not world.in_bounds(*self.hex):
            raise ValueError("That hex is not on the map")
        self._old = world.hex_notes.get(self.hex, "")
        if not self._old and self.text:
            self.label = "Add hex note"
        _put(world, self.hex, self.text)

    def revert(self, world: World) -> None:
        _put(world, self.hex, self._old)


def _put(world: World, hexpos: Hex, text: str) -> None:
    if text:
        world.hex_notes[hexpos] = text
    else:
        world.hex_notes.pop(hexpos, None)


# ---- world file -----------------------------------------------------------------------
def notes_to_doc(notes: dict[Hex, str]) -> list[dict]:
    return [{"col": c, "row": r, "text": notes[(c, r)]} for c, r in sorted(notes, key=lambda h: (h[1], h[0]))]


def notes_from_doc(doc) -> dict[Hex, str]:
    out: dict[Hex, str] = {}
    for d in doc or []:
        text = clean_note(str(d.get("text") or ""))
        if text:
            out[(int(d["col"]), int(d["row"]))] = text
    return out
