#!/usr/bin/env hart-python
"""The takeover branch's resync step is retired with the ship step (takeover_ship.py)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", root=hartlib.root.find_root(__file__))
from takeover_ship import RETIRED  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("tree", type=Path)
    ap.add_argument("page", help="the project page, relative to the tree")
    ap.add_argument("--name", required=True)
    ap.add_argument("--at", required=True, help="the takeover event's time, ISO 8601")
    ap.parse_args(argv)
    print(f"takeover_resync: {RETIRED}", flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())
