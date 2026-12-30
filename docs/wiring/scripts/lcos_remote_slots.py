#!/usr/bin/env hart-python
"""Remote block and turnout slots per LCOS node (ruling 16 of wiki/projects/lcos-standard-build.md), from the heads
lcos_standard.py builds.

    python3 docs/wiring/scripts/lcos_remote_slots.py [--level N]    print each node's slots

A block or turnout is remote to a head when its detector's or turnout's node (the devices master's wiring text, as
lcos_head_rules reads it) is not the head's node. A node has 8 remote block slots and 8 remote turnout slots
(8 to 15), shared by every head on it: an item entered once serves all of them. Each node takes its remote items in
this order: required Stop first, then required Approach, then optional (for turnouts: otherwise Stop, then otherwise
Approach); within each, closest to the signal first, then one several of the node's heads need before one only one
head needs, then by name. Slots are numbered from 8 in that order. Past 8: O, then A-next drops (capping its
heads at Approach), OU-board moves are proposed; S and A-own, or an approved head's A-next, past 8 is an error.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal
from collections.abc import Iterable, Mapping, Sequence

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
from hartlib.layout import railroad_facts  # noqa: E402
from hartlib.layout import lcos_nodes  # noqa: E402
from hartlib.layout.levels import ALL_LEVELS, LOWER  # noqa: E402

import lcos_head_rules  # noqa: E402
import lcos_standard  # noqa: E402
from lcos_setup import Setup, head_setup, setup_of  # noqa: E402
from lcos_standard import BlockClass, HeadStandard, Status  # noqa: E402

FIRST = 8
SLOTS = 8
UNKNOWN = "?"
MAX_MOVES = 2
MAX_OU = 5
PLAN = hartlib.root.REPO_ROOT / "docs/wiring/lcos-lower-plan.json"
NOT_SIGNAL_NODE = re.compile(r"^inventory v\d+: [DM]\d+\b")
BOARD = re.compile(r"^(C\d+-OU\d+)-\d+$")
Kind = Literal["block", "turnout"]
Rank = Literal["Stop", "Approach", "optional"]
RANKS: tuple[Rank, ...] = ("Stop", "Approach", "optional")
CLASSES: tuple[BlockClass, ...] = ("S", "A-own", "A-next", "O")


@dataclass(frozen=True)
class Want:
    """A remote item the node's heads need, with the most required rank and class any of them gives it."""

    name: str
    rank: Rank
    distance: int
    heads: tuple[str, ...]
    home: str
    cls: BlockClass
    classes: tuple[BlockClass, ...] = ()

    @property
    def required(self) -> bool:
        return self.cls != "O"

    def key(self) -> tuple[int, int, int, str]:
        return (RANKS.index(self.rank), self.distance, -len(self.heads), self.name)


@dataclass(frozen=True)
class Slot:
    slot: int
    want: Want


@dataclass(frozen=True)
class Fill:
    slots: tuple[Slot, ...]
    not_entered: tuple[Want, ...]
    overflow: tuple[Want, ...]
    dropped: tuple[Want, ...] = ()

    @property
    def required(self) -> int:
        return sum(s.want.required for s in self.slots) + len(self.overflow) + len(self.dropped)


@dataclass(frozen=True)
class NodeCount:
    node: str
    blocks: int
    turnouts: int


@dataclass(frozen=True)
class Move:
    masts: tuple[str, ...]
    src: str
    dst: str
    after: tuple[NodeCount, ...]
    boards: tuple[str, ...] = ()
    status: Status = "proposed"

    @property
    def text(self) -> str:
        counts = ", ".join(f"{c.node} {c.blocks} blocks, {c.turnouts} turnouts" for c in self.after)
        on = f" ({', '.join(self.boards)})" if self.boards else ""
        return (
            f"{' and '.join(self.masts)}{on} from {self.src} to {self.dst} ({counts}; pins not checked) [{self.status}]"
        )


@dataclass(frozen=True, order=True)
class Unit:
    masts: tuple[str, ...]
    boards: tuple[str, ...]


def units(masts: Iterable[str], boards: Mapping[str, Iterable[str]]) -> list[Unit]:
    groups: list[tuple[set[str], set[str]]] = []
    for m in sorted(masts):
        ms, bs = {m}, set(boards.get(m, ()))
        for g in [g for g in groups if g[1] & bs]:
            groups.remove(g)
            ms |= g[0]
            bs |= g[1]
        groups.append((ms, bs))
    return sorted(Unit(tuple(sorted(ms)), tuple(sorted(bs))) for ms, bs in groups)


@dataclass(frozen=True)
class Cap:
    head: str
    block: str
    node: str
    own: Setup = setup_of(("red", "yellow", "green"))
    status: Status = "proposed"

    @property
    def line(self) -> str:
        return f"Approach not entered: {self.block}, no free remote slot on {self.node}"

    @property
    def setup(self) -> Setup:
        return Setup(self.own.type, {**self.own.map, "Clear": self.own.map.get("Approach", self.own.map["Clear"])})


@dataclass(frozen=True)
class NodeSlots:
    node: str
    blocks: Fill
    turnouts: Fill
    unknown: tuple[Want, ...] = ()
    moves: tuple[Move, ...] = ()
    setups: Mapping[str, Setup] = field(default_factory=dict)

    @property
    def errors(self) -> list[str]:
        moves = "; ".join(m.text for m in self.moves) or "none"
        out = [
            f"{self.node}: required remote {kind} {w.name} ({w.cls}, for {', '.join(w.heads)}) does not fit "
            f"in slots {FIRST} to {FIRST + SLOTS - 1}; moves proposed: {moves}"
            for kind, fill in (("block", self.blocks), ("turnout", self.turnouts))
            for w in fill.overflow
        ]
        return out + [
            f"{self.node}: required {w.name} ({w.rank}, for {', '.join(w.heads)}) has no node in the devices master"
            for w in self.unknown
            if w.required
        ]

    @property
    def notes(self) -> list[str]:
        return [
            f"{self.node}: optional {w.name} has no node in the devices master" for w in self.unknown if not w.required
        ]

    @property
    def caps(self) -> list[Cap]:
        return [
            Cap(h, w.name, self.node, self.setups.get(h, Cap.own))
            for w in self.blocks.dropped
            for h, c in zip(w.heads, w.classes)
            if c == "A-next"
        ]


def fill(
    wants: Iterable[Want],
    first: int = FIRST,
    slots: int = SLOTS,
    approved: frozenset[str] = frozenset(),
    leave: frozenset[str] = frozenset(),
) -> Fill:
    order = sorted(wants, key=Want.key)
    left = [w for w in order if w.name in leave and w.cls == "A-next"]
    order = [w for w in order if w not in left]
    fixed = [w for w in order if w.cls in ("S", "A-own")]
    nxt = sorted((w for w in order if w.cls == "A-next"), key=lambda w: (not approved & set(w.heads), w.key()))
    opt = [w for w in order if w.cls == "O"]
    entered, overflow = fixed[:slots], fixed[slots:]
    room = slots - len(entered)
    keep, drop = nxt[:room], nxt[room:]
    overflow += [w for w in drop if approved & set(w.heads)]
    room -= len(keep)
    taken = sorted(entered + keep + opt[:room], key=Want.key)
    return Fill(
        tuple(Slot(first + i, w) for i, w in enumerate(taken)),
        tuple(opt[room:]),
        tuple(sorted(overflow, key=Want.key)),
        tuple(left) + tuple(w for w in drop if not approved & set(w.heads)),
    )


def _merge(found: dict[str, Want], want: Want) -> None:
    name, rank, distance, head, home, cls = want.name, want.rank, want.distance, want.heads[0], want.home, want.cls
    old = found.get(name)
    if old is None:
        found[name] = want
        return
    own = dict(zip(old.heads, old.classes))
    own[head] = min(own.get(head, cls), cls, key=CLASSES.index)
    found[name] = Want(
        name,
        min(old.rank, rank, key=RANKS.index),
        min(old.distance, distance),
        tuple(own),
        home,
        min(old.cls, cls, key=CLASSES.index),
        tuple(own.values()),
    )


def _node(at: tuple[int, int] | None) -> str | None:
    return f"C{at[0]}" if at else None


def _wants(
    heads: Sequence[HeadStandard], detectors: Mapping[str, tuple[int, int]], turnouts: Mapping[str, tuple[int, int]]
) -> dict[str, tuple[dict[str, Want], dict[str, Want], dict[str, Want]]]:
    out: dict[str, tuple[dict[str, Want], dict[str, Want], dict[str, Want]]] = {}
    for h in heads:
        if not h.node:
            continue
        bs, ts, un = out.setdefault(h.node, ({}, {}, {}))
        for b in h.blocks:
            home = _node(detectors.get(b.sensor))
            if home != h.node:
                rank: Rank = "optional" if b.optional else b.set
                want = Want(b.sensor, rank, b.distance, (h.id,), home or UNKNOWN, b.cls, (b.cls,))
                _merge(un if home is None else bs, want)
        for c in h.checked:
            home = _node(turnouts.get(c.name))
            if home != h.node:
                cls: BlockClass = "S" if c.otherwise == "Stop" else "A-own"
                want = Want(c.name, c.otherwise, c.distance, (h.id,), home or UNKNOWN, cls, (cls,))
                _merge(un if home is None else ts, want)
    return out


def node_slots(
    heads: Sequence[HeadStandard],
    detectors: Mapping[str, tuple[int, int]],
    turnouts: Mapping[str, tuple[int, int]],
    approved: frozenset[str] = frozenset(),
    leave: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, NodeSlots]:
    """Each node's remote slots for `heads` (those with no node are skipped). `detectors`: sensor user name ->
    (node, block); `turnouts`: Switch N -> (node, turnout); `approved`: head ids kept first."""
    wants = _wants(heads, detectors, turnouts)
    leave = leave or {}
    return {
        n: NodeSlots(
            n,
            fill(bs.values(), approved=approved, leave=leave.get(n, frozenset())),
            fill(ts.values(), approved=approved),
            tuple(sorted(un.values(), key=Want.key)),
        )
        for n, (bs, ts, un) in sorted(wants.items(), key=lambda kv: (len(kv[0]), kv[0]))
    }


@dataclass(frozen=True)
class Zone:
    pool: str
    area: str


def zones(nodes: Iterable[lcos_nodes.LcosNode]) -> dict[str, tuple[Zone, bool]]:
    return {
        f"C{n.node}": (
            Zone("staging" if n.level == LOWER else "main and upper", n.area),
            not NOT_SIGNAL_NODE.match(n.source),
        )
        for n in nodes
    }


def _count(node: str, masts: Iterable[str], need: Mapping[str, tuple[dict[str, str], dict[str, str]]]) -> NodeCount:
    bs = {b for m in masts for b, home in need[m][0].items() if home != node}
    ts = {t for m in masts for t, home in need[m][1].items() if home != node}
    return NodeCount(node, len(bs), len(ts))


def _boards_on(node: str, place: Mapping[str, str], boards: Mapping[str, Iterable[str]]) -> int:
    return max((int(b.rsplit("OU", 1)[1]) for m, p in place.items() if p == node for b in boards.get(m, ())), default=0)


def _fits(c: NodeCount) -> bool:
    return c.blocks <= SLOTS and c.turnouts <= SLOTS


@dataclass(frozen=True)
class MoveBounds:
    approved: frozenset[str]
    zone_of: Mapping[str, tuple[Zone, bool]]
    boards: Mapping[str, Iterable[str]] = field(default_factory=dict)
    settled: frozenset[str] = frozenset()


def propose_moves(
    heads: Sequence[HeadStandard],
    detectors: Mapping[str, tuple[int, int]],
    turnouts: Mapping[str, tuple[int, int]],
    bounds: MoveBounds,
) -> dict[str, tuple[Move, ...]]:
    approved, zone_of, boards, settled = bounds.approved, bounds.zone_of, bounds.boards, bounds.settled
    plan = Placement.of(heads, detectors, turnouts, boards or {})
    place = plan.place
    stay = {h.mast for h in heads if h.id in approved}
    over = [
        c.node
        for c in plan.counts(place, sorted(set(place.values())))
        if not _fits(c) and c.node in zone_of and c.node not in settled
    ]
    out: dict[str, tuple[Move, ...]] = {}
    for zone in sorted({zone_of[n][0] for n in over}, key=lambda z: (z.pool, z.area)):
        mine = [n for n in over if zone_of[n][0] == zone]
        dests = sorted(n for n, (z, signal) in zone_of.items() if z == zone and signal)
        in_zone = sorted(set(dests) | {p for p in place.values() if zone_of.get(p, (None,))[0] == zone})
        movable = [u for u in units((m for m, p in place.items() if p in mine), plan.boards) if not stay & set(u.masts)]
        best: tuple[tuple[int, ...], tuple[Move, ...]] | None = None
        for k in range(1, MAX_MOVES + 1):
            for combo in itertools.combinations(movable, k):
                for to in itertools.product(dests, repeat=k):
                    tried = plan.try_moves(combo, to, in_zone, len(mine))
                    if tried is not None and (best is None or tried[0] < best[0]):
                        best = tried
        for n in mine:
            out[n] = tuple(m for m in best[1] if m.src == n) if best else ()
    return out


@dataclass(frozen=True)
class Placement:
    place: dict[str, str]
    need: dict[str, tuple[dict[str, str], dict[str, str]]]
    boards: Mapping[str, Iterable[str]]

    @classmethod
    def of(
        cls,
        heads: Sequence[HeadStandard],
        detectors: Mapping[str, tuple[int, int]],
        turnouts: Mapping[str, tuple[int, int]],
        boards: Mapping[str, Iterable[str]],
    ) -> Placement:
        place: dict[str, str] = {}
        need: dict[str, tuple[dict[str, str], dict[str, str]]] = {}
        for h in heads:
            if not h.node:
                continue
            place.setdefault(h.mast, h.node)
            bs, ts = need.setdefault(h.mast, ({}, {}))
            bs.update(
                {b.sensor: f"C{detectors[b.sensor][0]}" for b in h.blocks if not b.optional and b.sensor in detectors}
            )
            ts.update({c.name: f"C{turnouts[c.name][0]}" for c in h.checked if c.name in turnouts})
        return cls(place, need, boards)

    def counts(self, at: Mapping[str, str], nodes: Iterable[str]) -> list[NodeCount]:
        return [_count(n, [m for m, p in at.items() if p == n], self.need) for n in nodes]

    def try_moves(
        self, combo: tuple[Unit, ...], to: tuple[str, ...], in_zone: list[str], over: int
    ) -> tuple[tuple[int, ...], tuple[Move, ...]] | None:
        place = self.place
        if any(place[u.masts[0]] == d for u, d in zip(combo, to)):
            return None
        if any(
            _boards_on(d, place, self.boards) + sum(len(u.boards) for u, e in zip(combo, to) if e == d) > MAX_OU
            for d in set(to)
        ):
            return None
        at = {**place, **{m: d for u, d in zip(combo, to) for m in u.masts}}
        after = {c.node: c for c in self.counts(at, in_zone)}
        still = sum(not _fits(c) for c in after.values())
        if still >= over:
            return None
        rank = (still, len(combo), *sorted((c.blocks for c in after.values()), reverse=True))
        moves = tuple(
            Move(u.masts, place[u.masts[0]], d, (after[place[u.masts[0]]], after[d]), u.boards)
            for u, d in zip(combo, to)
        )
        return rank, moves


def approved_heads(path: Path = PLAN) -> frozenset[str]:
    return frozenset(json.loads(path.read_text(encoding="utf-8"))["heads"])


def left_out(path: Path = PLAN) -> dict[str, frozenset[str]]:
    rows = json.loads(path.read_text(encoding="utf-8")).get("left_out", [])
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(r["node"], set()).add(r["block"])
    return {n: frozenset(bs) for n, bs in out.items()}


def mast_boards(std: lcos_standard.Standard) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for h in std.heads:
        ports = lcos_head_rules.head_ports((h.mast, h.role), h.name, std.inputs)[1] or {}
        pins = (ports[k]["pin"] for k in "ABC" if k in ports)
        out.setdefault(h.mast, set()).update(m.group(1) for m in map(BOARD.match, pins) if m)
    return out


def build(
    std: lcos_standard.Standard,
    approved: frozenset[str] | None = None,
    leave: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, NodeSlots]:
    approved = approved_heads() if approved is None else approved
    leave = left_out() if leave is None else leave
    det, tw = std.inputs.detectors, std.inputs.turnout_wiring
    nodes = node_slots(std.heads, det, tw, approved, leave)
    facts = railroad_facts.Sources.under()
    bounds = MoveBounds(
        approved, zones(lcos_nodes.read_lcos_nodes(facts.lcos_nodes)), mast_boards(std), frozenset(leave)
    )
    moves = propose_moves(std.heads, det, tw, bounds)
    heads = lcos_head_rules.build(std.inputs)["heads"]
    setups = {h["id"]: head_setup(h["signal"]["jmri_lamps"], h["ports"]) for h in heads}
    return {n: replace(ns, moves=moves.get(n, ()), setups=setups) for n, ns in nodes.items()}


def failed(nodes: Mapping[str, NodeSlots]) -> bool:
    return any(ns.errors for ns in nodes.values())


def text(ns: NodeSlots) -> str:
    lines = [ns.node]
    for kind, f in (("block", ns.blocks), ("turnout", ns.turnouts)):
        lines += [
            f"  {kind} {s.slot}: {s.want.name} ({s.want.cls}, {s.want.home}; {', '.join(s.want.heads)})"
            for s in f.slots
        ]
        lines += [f"  {kind} not entered: {w.name} ({w.cls})" for w in f.not_entered]
    lines += [f"  move: {m.text}" for m in ns.moves]
    lines += [f"  cap {c.head}: {c.line} [{c.status}]" for c in ns.caps]
    lines += [f"  error: {e}" for e in ns.errors]
    lines += [f"  note: {n}" for n in ns.notes]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=" ".join(__doc__.split("\n\n")[0].split()))
    ap.add_argument("--level", type=int, action="append", choices=ALL_LEVELS, help="only masts on this level")
    args = ap.parse_args(argv)
    slots = build(lcos_standard.build(levels=args.level or ALL_LEVELS))
    for ns in slots.values():
        print(text(ns))
    return 1 if failed(slots) else 0


if __name__ == "__main__":
    raise SystemExit(main())
