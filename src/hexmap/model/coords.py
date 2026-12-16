"""Hex coordinate labels such as 034012 (column then row, both starting at 1)."""

from __future__ import annotations


def coord_digits(width: int, height: int) -> int:
    """Digits used for both numbers: those of the largest map dimension, at least 2."""
    return max(2, len(str(max(width, height))))


def format_coord(col: int, row: int, width: int, height: int) -> str:
    """Format a zero-based (col, row) as a 1-based, zero-padded label."""
    d = coord_digits(width, height)
    return f"{col + 1:0{d}d}{row + 1:0{d}d}"
