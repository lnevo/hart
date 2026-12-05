from __future__ import annotations

import sys
from pathlib import Path

MARKER = "tools/hartlib/src"


def find_root(start: str | Path) -> Path:
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        if (folder / MARKER).is_dir():
            return folder
    raise LookupError(f"no {MARKER} above {here}")


def _own_root() -> Path:
    here = Path(__file__).resolve()
    message = (
        f"hartlib at {here} is not inside a repo checkout; put <repo>/{MARKER} "
        "on sys.path instead of installing a copy (tools/hartlib/README.md)"
    )
    try:
        root = find_root(here)
    except LookupError as err:
        raise ImportError(message) from err
    if root / MARKER not in here.parents:
        raise ImportError(message)
    return root


REPO_ROOT = _own_root()


def use(*folders: str, root: Path | None = None) -> None:
    base = root or REPO_ROOT
    entries = []
    for rel in folders:
        folder = base / rel
        if not folder.is_dir():
            raise FileNotFoundError(f"use({rel!r}): no folder {folder}")
        entries.append(str(folder))
    sys.path[:] = entries + [p for p in sys.path if p not in entries]
