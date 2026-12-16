"""Regenerate the built-in terrain pattern tiles in src/hexmap/data/patterns.

Each tile is a 64x64 PNG: white marks on a transparent background. The app tints
the marks a shade darker or lighter than the terrain colour and repeats the tile,
so the marks must wrap cleanly at the tile edges.

Run: python tools/make_patterns.py
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QPen  # noqa: E402

N = 64
OUT = Path(__file__).resolve().parent.parent / "src" / "hexmap" / "data" / "patterns"


def tile(draw) -> QImage:
    img = QImage(N, N, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(Qt.white, 2.4)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    # draw everything 9 times shifted by the tile size so marks wrap seamlessly
    for dx in (-N, 0, N):
        for dy in (-N, 0, N):
            p.save()
            p.translate(dx, dy)
            draw(p)
            p.restore()
    p.end()
    return img


def trees(p):
    p.setBrush(Qt.white)
    for x, y in ((14, 18), (46, 18), (30, 46), (62, 46)):
        path = QPainterPath(QPointF(x, y - 8))
        path.lineTo(x - 6, y + 4)
        path.lineTo(x + 6, y + 4)
        path.closeSubpath()
        p.drawPath(path)


def arcs(p):
    for x, y in ((14, 22), (46, 22), (30, 52), (62, 52)):
        p.drawArc(int(x - 9), int(y - 6), 18, 14, 20 * 16, 140 * 16)


def reeds(p):
    for x, y in ((6, 12), (38, 12), (22, 28), (54, 28), (6, 44), (38, 44), (22, 60), (54, 60)):
        p.drawLine(QPointF(x, y), QPointF(x + 12, y))


def dots(p):
    p.setBrush(Qt.white)
    p.setPen(Qt.NoPen)
    for i in range(4):
        for j in range(4):
            x = i * 16 + 8 + (8 if j % 2 else 0)
            p.drawEllipse(QPointF(x, j * 16 + 8), 1.8, 1.8)


def broken_diagonals(p):
    for k in range(-1, 3):
        o = k * 32
        p.drawLine(QPointF(o + 2, 62), QPointF(o + 14, 50))
        p.drawLine(QPointF(o + 20, 44), QPointF(o + 30, 34))
        p.drawLine(QPointF(o + 34, 30), QPointF(o + 46, 18))
        p.drawLine(QPointF(o + 52, 12), QPointF(o + 62, 2))


def crosses(p):
    for x, y in ((16, 16), (48, 48)):
        p.drawLine(QPointF(x - 5, y), QPointF(x + 5, y))
        p.drawLine(QPointF(x, y - 5), QPointF(x, y + 5))


def peaks(p):
    for x, y in ((16, 24), (48, 56)):
        p.drawPolyline([QPointF(x - 10, y + 6), QPointF(x, y - 8), QPointF(x + 10, y + 6)])


def cracks(p):
    p.drawPolyline([QPointF(4, 10), QPointF(18, 20), QPointF(26, 14), QPointF(40, 30)])
    p.drawPolyline([QPointF(36, 50), QPointF(48, 42), QPointF(60, 52)])
    p.drawLine(QPointF(18, 20), QPointF(16, 32))


def waves(p):
    for y in (16, 48):
        for x0 in (0, 32):
            path = QPainterPath(QPointF(x0 + 4, y))
            path.quadTo(QPointF(x0 + 10, y - 7), QPointF(x0 + 16, y))
            path.quadTo(QPointF(x0 + 22, y + 7), QPointF(x0 + 28, y))
            p.drawPath(path)


def jagged_cracks(p):
    p.drawPolyline([QPointF(0, 20), QPointF(10, 12), QPointF(18, 24), QPointF(28, 10),
                    QPointF(38, 22), QPointF(48, 8), QPointF(56, 20), QPointF(64, 20)])
    p.drawPolyline([QPointF(8, 52), QPointF(20, 42), QPointF(30, 56), QPointF(44, 44)])


PATTERNS = {f.__name__: f for f in (trees, arcs, reeds, dots, broken_diagonals, crosses, peaks, cracks, waves, jagged_cracks)}


def main() -> int:
    QGuiApplication.instance() or QGuiApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in PATTERNS.items():
        tile(fn).save(str(OUT / f"{name}.png"))
        print("wrote", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
