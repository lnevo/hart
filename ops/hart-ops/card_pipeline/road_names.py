from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations  # noqa: E402

# A road's spellings on a car photo -> its roster road code: ops/hart-ops/data/roads.csv (hartops.operations).
ROAD_ALIASES: dict[str, str] = operations.read_roads().car_aliases


def norm_text(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())
