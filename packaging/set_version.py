"""Set the app version from a release tag before building.

    python packaging/set_version.py v0.1.1 [project folder]   # -> 0.1.1 in pyproject.toml and hexmap/__init__.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def version_from_tag(tag: str) -> str:
    v = tag.strip().removeprefix("refs/tags/").lstrip("vV")
    if not re.fullmatch(r"\d+(\.\d+)*([.-]?[0-9A-Za-z.]+)?", v):
        raise SystemExit(f"Release tag {tag!r} does not look like a version such as v0.1.1")
    return v


def set_version(v: str, root: Path = ROOT) -> None:
    for path, pattern, repl in (
        (root / "pyproject.toml", r'(?m)^version = "[^"]*"', f'version = "{v}"'),
        (root / "src" / "hexmap" / "__init__.py", r'(?m)^__version__ = "[^"]*"', f'__version__ = "{v}"'),
    ):
        text = path.read_text("utf-8")
        new, n = re.subn(pattern, repl, text, count=1)
        if n != 1:
            raise SystemExit(f"No version line found in {path}")
        path.write_text(new, "utf-8")


if __name__ == "__main__":
    v = version_from_tag(sys.argv[1])
    set_version(v, Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT)
    print(f"Version set to {v}")
