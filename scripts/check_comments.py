"""Fail when Python sources contain ``#`` comments (docstrings are the documentation).

Usage: ``python scripts/check_comments.py [paths...]``; defaults to the
package, the tests, the scripts and ``main.py``.
"""

from __future__ import annotations

import sys
import tokenize
from pathlib import Path

DEFAULT_ROOTS = ("userbot", "tests", "scripts", "examples", "main.py")


def comments(path: Path) -> list[tuple[int, str]]:
    """``(line, text)`` of every comment token in ``path``."""
    with path.open("rb") as handle:
        return [
            (token.start[0], token.string)
            for token in tokenize.tokenize(handle.readline)
            if token.type == tokenize.COMMENT
        ]


def main(argv: list[str]) -> int:
    """Report every comment; exit status 1 when any exists."""
    roots = [Path(arg) for arg in argv] or [Path(root) for root in DEFAULT_ROOTS if Path(root).exists()]
    files = sorted(file for root in roots for file in ([root] if root.is_file() else root.rglob("*.py")))
    found = 0
    for file in files:
        for line, text in comments(file):
            found += 1
            print(f"{file}:{line}: {text}")
    print(f"files={len(files)} comments={found}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
