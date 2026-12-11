#!/usr/bin/env hart-python
"""The planned Digicon heads of docs/wiring/README.md: the head tables under each "### C<n>" node heading.

A row with a packed ID and one to three OU ports is a planned head (PlanHead): a head has only the pins it lights,
R, R and Y, or R, Y and G, with "-" in the columns of the lamps it does not have (the README's rule); a row marked
"not placed" is a head listed on its node with no pins yet. build_lcos_node_pages.py and write_inventory.py (so the wiring viewer) read the plan here.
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
PLAN_NODE_RE = re.compile(r"^### C(\d+)\b")
# A head row of the README: | 6LB | T | `IH432` | OU2-1 | OU2-2 | OU2-3 |  (blank disc: a single head); a head that
# lights fewer lamps has "-" for the rest: | 40LA | T | `IH1132` | OU2-1 | - | - |
PLAN_ROW_RE = re.compile(
    r"^\|\s*(\w+)\s*\|\s*([TB]?)\s*\|\s*`IH(\d+)`\s*\|\s*(OU\d+-\d)\s*\|\s*(OU\d+-\d|-)\s*\|"
    r"\s*(OU\d+-\d|-)\s*\|"
)
# A head the README lists on its node with no pins yet: | 6R | T | not placed | | | |
UNPLACED_ROW_RE = re.compile(r"^\|\s*(\w+)\s*\|\s*([TB]?)\s*\|\s*not placed\s*\|")


@dataclass(frozen=True)
class PlanHead:
    """A head row of docs/wiring/README.md: the node it is planned on, its packed ID and its R, Y, G ports."""

    node: int
    packed: int
    ports: tuple[str, ...]  # R, Y, G in that order, only those the head lights: (OU2-1, OU2-2, OU2-3), (OU3-1, OU3-2)

    @property
    def signal_index(self) -> int:
        """The LCOS signal: packed = node * 100 + UID, UID = the head offset + signal (hartlib.layout.wiring)."""
        return self.packed - self.node * 100 - wiring.LCOS["head"].uid


def read_plan(text: str) -> dict[tuple[str, str], PlanHead]:
    """{(mast user name, head role): PlanHead} of the README's head tables, each under its "### C<n>" node heading.
    A blank disc is a single head (S)."""
    return _read_rows(text)[0]


def read_unplaced(text: str) -> dict[tuple[str, str], int]:
    """{(mast user name, head role): node} of the README's "not placed" rows: a head listed on a node with no pins."""
    return _read_rows(text)[1]


def _read_rows(text: str) -> tuple[dict[tuple[str, str], PlanHead], dict[tuple[str, str], int]]:
    plan: dict[tuple[str, str], PlanHead] = {}
    unplaced: dict[tuple[str, str], int] = {}
    node = None
    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("### "):
            m = PLAN_NODE_RE.match(line)
            node = int(m.group(1)) if m else None
            continue
        if node is None:
            continue
        m = PLAN_ROW_RE.match(line)
        if m:
            cols: list[str] = [m.group(4), m.group(5), m.group(6)]
            if "-" in cols and cols.index("-") < len(cols) - cols.count("-"):
                raise FactsError(
                    f"{WIRING_README.name}: {line.strip()}: a lamp after an unused one (R, then Y, then G)"
                )
            ports = tuple(p for p in cols if p != "-")
            plan[(f"Mast {m.group(1)}", m.group(2) or "S")] = PlanHead(node, int(m.group(3)), ports)
            continue
        m = UNPLACED_ROW_RE.match(line)
        if m:
            unplaced[(f"Mast {m.group(1)}", m.group(2) or "S")] = node
    return plan, unplaced


def read(path: Path = WIRING_README) -> tuple[dict[tuple[str, str], PlanHead], dict[tuple[str, str], int]]:
    """(read_plan, read_unplaced) of the README at path."""
    return _read_rows(path.read_text(encoding="utf-8"))
