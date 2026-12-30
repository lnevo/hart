"""Remote slot fit of the placed main and upper heads: ruling 17 of wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
import lcos_remote_slots as lrs  # noqa: E402
import lcos_standard  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from hartlib.layout.levels import MAIN_UPPER  # noqa: E402

LEVELS = MAIN_UPPER
NO_ROW = "no row"


@dataclass(frozen=True)
class NodeFit:
    node: str
    required: int
    over: tuple[lrs.Want, ...]
    capped: tuple[lrs.Want, ...]
    moves: tuple[str, ...]
    uncounted: tuple[lrs.Want, ...]

    @property
    def lines(self) -> list[str]:
        out = []
        moves = "; ".join(self.moves) or "none"
        if self.over:
            out.append(
                f"{self.node}: {self.required} required remote blocks, over {lrs.SLOTS}: "
                + ", ".join(f"{w.name} ({w.cls}, for {', '.join(w.heads)})" for w in self.over)
                + f"; moves proposed: {moves}"
            )
        elif self.moves:
            out.append(
                f"{self.node}: {self.required} required remote blocks, fits with "
                f"{len(self.capped)} A-next capped ({', '.join(w.name for w in self.capped)}); "
                f"moves proposed: {moves}"
            )
        return out


def fit(ns: lrs.NodeSlots) -> NodeFit:
    return NodeFit(
        ns.node,
        ns.blocks.required,
        ns.blocks.overflow + ns.turnouts.overflow,
        ns.blocks.dropped,
        tuple(m.text for m in ns.moves),
        tuple(w for w in ns.unknown if w.required),
    )


def uncounted_lines(fits: Iterable[NodeFit], why: Mapping[str, str]) -> list[str]:
    return [
        f"{f.node}: not counted, no node in the devices master: "
        + ", ".join(f"{w.name} ({w.cls}, {why.get(w.name, NO_ROW)})" for w in f.uncounted)
        for f in fits
        if f.uncounted
    ]


def lines(nodes: Mapping[str, lrs.NodeSlots], why: Mapping[str, str]) -> list[str]:
    fits = [fit(ns) for ns in nodes.values()]
    blocks = sorted({w.name for f in fits for w in f.uncounted})
    out = [line for f in fits for line in f.lines] + uncounted_lines(fits, why)
    if not out:
        return []
    head = (
        f"remote slots, main and upper (ruling 17): warning only while {len(blocks)} required blocks or "
        "turnouts have no node in the devices master, so the counts are low"
    )
    return [head, *out] if blocks else out


def why_no_node(rows: Iterable[devices.MasterRow]) -> dict[str, str]:
    out = {}
    for r in rows:
        if r.layer == "occupancy":
            out[r.user_name] = f"detector {r.cells().get('detector') or 'unknown'}"
        elif r.layer == "turnout" and r.role == "turnout":
            out[r.user_name] = "hand-thrown" if r.cells().get("notes", "").startswith("hand-thrown") else "not wired"
    return out


def report(levels: Iterable[int] = LEVELS) -> list[str]:
    return lines(lrs.build(lcos_standard.build(levels=tuple(levels))), why_no_node(devices.load()))
