"""A road's spellings on a car photo and the text normaliser the road matching shares (no image libraries)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.ops import operations  # noqa: E402

# A road's spellings on a car photo -> its roster road code: ops/hart-ops/data/roads.csv (hartlib.ops.operations).
ROAD_ALIASES: dict[str, str] = operations.read_roads().car_aliases


def norm_text(s: str) -> str:
    """``s`` in capitals with everything but letters and digits removed."""
    return re.sub(r"[^A-Z0-9]", "", s.upper())
