#!/usr/bin/env python3
"""Remote block and turnout slots per LCOS node (ruling 16 of wiki/projects/lcos-standard-build.md), from the heads
lcos_standard.py builds.

    python3 tools/wiring/lcos_remote_slots.py [--level N]    print each node's slots

A block or turnout is remote to a head when its detector's or turnout's node (the devices master's wiring text, as
lcos_head_rules reads it) is not the head's node. A node has 8 remote block slots and 8 remote turnout slots
(8 to 15), shared by every head on it: an item entered once serves all of them. Each node takes its remote items in
this order: required Stop first, then required Approach, then optional (for turnouts: otherwise Stop, then otherwise
Approach); within each, closest to the signal first, then one several of the node's heads need before one only one
head needs, then by name. Slots are numbered from 8 in that order. An optional block that does not fit is not
entered; a required item that does not fit is an error of the node.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lcos_standard  # noqa: E402
from lcos_standard import HeadStandard  # noqa: E402

FIRST = 8
SLOTS = 8
UNKNOWN = "?"                     # the home of an item the devices master gives no node
Kind = Literal["block", "turnout"]
Rank = Literal["Stop", "Approach", "optional"]
RANKS: tuple[Rank, ...] = ("Stop", "Approach", "optional")


@dataclass(frozen=True)
class Want:
    """A remote item the node's heads need, with the most required rank any of them gives it."""
    name: str
    rank: Rank
    distance: int
    heads: tuple[str, ...]          # head ids, in the order the heads came
    home: str                       # the node the item is wired on

    @property
    def required(self) -> bool:
        return self.rank != "optional"

    def key(self) -> tuple[int, int, int, str]:
        return (RANKS.index(self.rank), self.distance, -len(self.heads), self.name)


@dataclass(frozen=True)
class Slot:
    slot: int
    want: Want


@dataclass(frozen=True)
class Fill:
    slots: tuple[Slot, ...]
    not_entered: tuple[Want, ...]         # optional items past the last slot
    overflow: tuple[Want, ...]            # required items past the last slot: errors


@dataclass(frozen=True)
class NodeSlots:
    node: str
    blocks: Fill
    turnouts: Fill
    unknown: tuple[Want, ...] = ()        # items whose node the devices master does not give (home UNKNOWN)

    @property
    def errors(self) -> list[str]:
        out = [f"{self.node}: required remote {kind} {w.name} ({w.rank}, for {', '.join(w.heads)}) does not fit "
               f"in slots {FIRST} to {FIRST + SLOTS - 1}"
               for kind, fill in (("block", self.blocks), ("turnout", self.turnouts)) for w in fill.overflow]
        return out + [f"{self.node}: required {w.name} ({w.rank}, for {', '.join(w.heads)}) has no node in the "
                      "devices master" for w in self.unknown if w.required]

    @property
    def notes(self) -> list[str]:
        return [f"{self.node}: optional {w.name} has no node in the devices master" for w in self.unknown
                if not w.required]


def fill(wants: Iterable[Want], first: int = FIRST, slots: int = SLOTS) -> Fill:
    """Number `wants` from `first` in the ruling's order, `slots` of them; the rest split into not entered (optional)
    and overflow (required)."""
    order = sorted(wants, key=Want.key)
    taken, rest = order[:slots], order[slots:]
    return Fill(tuple(Slot(first + i, w) for i, w in enumerate(taken)),
                tuple(w for w in rest if not w.required), tuple(w for w in rest if w.required))


def _merge(found: dict[str, Want], name: str, rank: Rank, distance: int, head: str, home: str) -> None:
    old = found.get(name)
    if old is None:
        found[name] = Want(name, rank, distance, (head,), home)
        return
    found[name] = Want(name, min(old.rank, rank, key=RANKS.index), min(old.distance, distance),
                       old.heads if head in old.heads else (*old.heads, head), home)


def _node(at: tuple[int, int] | None) -> str | None:
    return f"C{at[0]}" if at else None


def node_slots(heads: Sequence[HeadStandard], detectors: Mapping[str, tuple[int, int]],
               turnouts: Mapping[str, tuple[int, int]]) -> dict[str, NodeSlots]:
    """Each node's remote slots for `heads` (those with no node are skipped). `detectors`: sensor user name ->
    (node, block); `turnouts`: Switch N -> (node, turnout), as lcos_head_rules.Inputs gives them."""
    blocks: dict[str, dict[str, Want]] = {}
    switches: dict[str, dict[str, Want]] = {}
    unknown: dict[str, dict[str, Want]] = {}
    for h in heads:
        if not h.node:
            continue
        bs, ts, un = blocks.setdefault(h.node, {}), switches.setdefault(h.node, {}), unknown.setdefault(h.node, {})
        for b in h.blocks:
            home = _node(detectors.get(b.sensor))
            if home != h.node:
                _merge(un if home is None else bs, b.sensor, "optional" if b.optional else b.set, b.distance, h.id,
                       home or UNKNOWN)
        for c in h.checked:
            home = _node(turnouts.get(c.name))
            if home != h.node:
                _merge(un if home is None else ts, c.name, c.otherwise, c.distance, h.id, home or UNKNOWN)
    return {n: NodeSlots(n, fill(blocks[n].values()), fill(switches[n].values()),
                         tuple(sorted(unknown[n].values(), key=Want.key)))
            for n in sorted(blocks, key=lambda n: (len(n), n))}


def build(std: lcos_standard.Standard) -> dict[str, NodeSlots]:
    return node_slots(std.heads, std.inputs.detectors, std.inputs.turnout_wiring)


def text(ns: NodeSlots) -> str:
    lines = [ns.node]
    for kind, f in (("block", ns.blocks), ("turnout", ns.turnouts)):
        lines += [f"  {kind} {s.slot}: {s.want.name} ({s.want.rank}, {s.want.home}; {', '.join(s.want.heads)})"
                  for s in f.slots]
        lines += [f"  {kind} not entered: {w.name} ({w.rank})" for w in f.not_entered]
    lines += [f"  error: {e}" for e in ns.errors]
    lines += [f"  note: {n}" for n in ns.notes]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=" ".join(__doc__.split("\n\n")[0].split()))
    ap.add_argument("--level", type=int, action="append", choices=(1, 2, 3), help="only masts on this level")
    args = ap.parse_args(argv)
    slots = build(lcos_standard.build(levels=args.level or (1, 2, 3)))
    for ns in slots.values():
        print(text(ns))
    return 1 if any(ns.errors for ns in slots.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
