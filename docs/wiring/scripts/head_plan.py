#!/usr/bin/env hart-python
"""The planned Digicon heads of docs/wiring/README.md: the head tables under each "### C<n>" node heading.

A row with a packed ID and one to three OU ports is a planned head (R, R and Y, or R, Y and G; "-" for a lamp it does
not have); a row marked "not placed" is a head listed on its node with no pins yet.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402
from hartlib.layout import wiring  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

WIRING_README = paths.REPO_ROOT / "docs/wiring/README.md"
# | 6LB | T | `IH432` | OU2-1 | OU2-2 | OU2-3 |   or   | 40LA | T | `IH1132` | OU2-1 | - | - |   or   | 6R | T | not placed |
ROW = re.compile(
    r"^\|\s*(\w+)\s*\|\s*([TB]?)\s*\|\s*(?:not placed\s*\||`IH(\d+)`\s*\|\s*(OU\d+-\d)\s*\|"
    r"\s*(OU\d+-\d|-)\s*\|\s*(OU\d+-\d|-)\s*\|)"
)


@dataclass(frozen=True)
class PlanHead:
    node: int
    packed: int
    ports: tuple[str, ...]  # R, Y, G in that order, only those the head lights

    @property
    def signal_index(self) -> int:
        """packed = node * 100 + UID, UID = the head offset + signal (hartlib.layout.wiring)."""
        return self.packed - self.node * 100 - wiring.LCOS["head"].uid


def read_plan(text: str) -> dict[tuple[str, str], PlanHead]:
    return _read_rows(text)[0]


def read_unplaced(text: str) -> dict[tuple[str, str], int]:
    return _read_rows(text)[1]


def _read_rows(text: str) -> tuple[dict[tuple[str, str], PlanHead], dict[tuple[str, str], int]]:
    plan, unplaced, node = {}, {}, None
    for line in text.splitlines():
        if line.startswith(("## ", "### ")):
            m = re.match(r"^### C(\d+)\b", line)
            node = int(m.group(1)) if m else None
        elif node is not None and (m := ROW.match(line)):
            key = (f"Mast {m.group(1)}", m.group(2) or "S")
            if not m.group(3):
                unplaced[key] = node
                continue
            cols = [m.group(4), m.group(5), m.group(6)]
            if "-" in cols and cols.index("-") < len(cols) - cols.count("-"):
                raise FactsError(
                    f"{WIRING_README.name}: {line.strip()}: a lamp after an unused one (R, then Y, then G)"
                )
            plan[key] = PlanHead(node, int(m.group(3)), tuple(p for p in cols if p != "-"))
    return plan, unplaced


def read(path: Path = WIRING_README) -> tuple[dict[tuple[str, str], PlanHead], dict[tuple[str, str], int]]:
    return _read_rows(path.read_text(encoding="utf-8"))
