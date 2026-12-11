#!/usr/bin/env hart-python
"""The LCOS standard (ruling 15 of wiki/projects/lcos-standard-build.md) as code: per signal head, the LCOS Signal
Manager settings the standard gives, from JMRI's resolved Signal Mast Logic (sml_resolved.json).

    python3 docs/wiring/scripts/lcos_standard.py [--level N]    print every head's settings

Per mast, its routes are its enabled SML pairs (and a Digicon mast's stored-disabled ones, as lcos_head_rules reads
them). A two-head mast's picking switch is the first switch where its routes part: Normal lights the top head,
Reverse the bottom; each head keeps the routes on its side and checks the picking switch (its side clear, otherwise
Stop). Every other switch of a head's routes is classed:

- needed one way by every route: checked that way, otherwise Stop at an interlocking (interlockings.csv), Approach
  at a yard switch;
- needed one way by some routes only: unchecked, blocks cover it;
- needed both ways, both legs ending at bumpers: a track pick, unchecked;
- one leg ending only at bumpers: a yard or spur, clear toward the other leg, otherwise Approach;
- both legs reaching masts: a change of line when only one leg runs through both halves of the switch's crossover
  (clear toward the other leg, otherwise Approach), else a track pick, unchecked.

Blocks: Stop from the mast through the OS of the first unchecked switch on the first route that agrees with every
check (its whole route when it has no unchecked switch); on each route that starts with those Stop blocks, Approach
on the next block (at a route's end, the next mast's first block), the rest optional up to a checked yard switch;
a route that leaves the clear path at an Approach check adds its blocks up to the yard switch as optional. An
Approach block on one half of a split loop block (det:block:X#1 and #2) brings the other half.

Staging heads (masts.csv level 1) are ruled; on a main or upper head every call past the picking switch is the
advisor's proposal (status "proposed") until the owner rules it from the page's review table.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from collections.abc import Iterable, Mapping, Sequence

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
from hartlib.layout import devices  # noqa: E402
from hartlib.layout import railroad_facts  # noqa: E402

import lcos_head_rules  # noqa: E402
import sml_snapshot  # noqa: E402
from build_lcos_node_pages import TWO_HEAD, heads_of, mast_type  # noqa: E402

Need = Literal["N", "R"]
Otherwise = Literal["Stop", "Approach"]
Status = Literal["ruled", "proposed"]
Kind = Literal["pick", "every_route", "not_every_route", "yard", "change_of_line", "track_pick"]
BlockSet = Literal["Stop", "Approach"]
BlockClass = Literal["S", "A-own", "A-next", "O"]
STAGING = 1
OS_RE = re.compile(r"^OS Switch (\d+)([a-d]?)$")
SPLIT_RE = re.compile(r"^det:(block:.*)#([12])$")
REASON: Mapping[Kind, str] = {
    "pick": "picks the head",
    "every_route": "every route needs it",
    "not_every_route": "not on every route: blocks cover it",
    "yard": "yard or spur: the other leg ends only at bumpers",
    "change_of_line": "change of line: the other leg runs through the crossover",
    "track_pick": "track pick",
}


class StandardError(ValueError):
    """The standard cannot be built from the inputs; the message names the mast or head."""


@dataclass(frozen=True)
class Route:
    """An SML pair of the mast, read for the standard: the switches in the order their OS blocks come (only those the
    pair needs), the occupancy sensors in order, each switch's OS halves and the index of its last OS sensor."""

    dest: str
    need: Mapping[str, Need]
    sensors: tuple[str, ...]
    switches: tuple[str, ...]
    halves: Mapping[str, frozenset[str]]
    os_at: Mapping[str, int]

    @property
    def bumper(self) -> bool:
        return self.dest.startswith("Bumper")

    @classmethod
    def of(cls, pair: sml_snapshot.Pair) -> Route:
        need = {t.name: t.need for t in pair.turnouts}
        sensors: list[str] = []
        switches: list[str] = []
        halves: dict[str, set[str]] = {}
        os_at: dict[str, int] = {}
        for b in pair.blocks:
            if b.sensor not in sensors:
                sensors.append(b.sensor)
            m = OS_RE.match(b.name)
            if not m:
                continue
            name = f"Switch {m.group(1)}"
            halves.setdefault(name, set()).add(m.group(2))
            if name in need:
                if name not in switches:
                    switches.append(name)
                os_at[name] = sensors.index(b.sensor)
        return cls(
            pair.dest, need, tuple(sensors), tuple(switches), {k: frozenset(v) for k, v in halves.items()}, os_at
        )


@dataclass(frozen=True)
class SwitchCall:
    """A switch the head checks: clear position, the aspect when it is not there, and why."""

    name: str
    clear: Need
    otherwise: Otherwise
    kind: Kind
    status: Status
    distance: int

    @property
    def reason(self) -> str:
        return REASON[self.kind]


@dataclass(frozen=True)
class Unchecked:
    name: str
    kind: Kind
    status: Status
    detail: str = ""

    @property
    def reason(self) -> str:
        return f"{REASON[self.kind]} ({self.detail})" if self.detail else REASON[self.kind]


@dataclass(frozen=True)
class HeadBlock:
    """A block (occupancy sensor) the head watches: Stop or Approach, optional, its distance from the signal and its
    class (S, A-own, A-next or O)."""

    sensor: str
    set: BlockSet
    optional: bool
    distance: int
    cls: BlockClass


@dataclass(frozen=True)
class HeadStandard:
    mast: str
    role: str
    name: str
    level: int
    node: str | None
    pick: str | None
    dests: tuple[str, ...]
    checked: tuple[SwitchCall, ...]
    unchecked: tuple[Unchecked, ...]
    blocks: tuple[HeadBlock, ...]
    notes: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return f"{self.mast} {self.role}"

    @property
    def stop(self) -> tuple[str, ...]:
        return tuple(b.sensor for b in self.blocks if b.set == "Stop")

    @property
    def approach(self) -> tuple[str, ...]:
        return tuple(b.sensor for b in self.blocks if b.set == "Approach" and not b.optional)

    @property
    def optional(self) -> tuple[str, ...]:
        return tuple(b.sensor for b in self.blocks if b.optional)

    @property
    def status(self) -> Status:
        statuses = [c.status for c in self.checked] + [u.status for u in self.unchecked]
        return "proposed" if "proposed" in statuses else "ruled"


@dataclass(frozen=True)
class Context:
    """What the standard reads besides a mast's own routes."""

    by_source: Mapping[str, Sequence[sml_snapshot.Pair]]
    interlocking: frozenset[str]
    loop_half: Mapping[str, str] = field(default_factory=dict)


def picking(routes: Sequence[Route]) -> str | None:
    """The first switch where the routes part: every route reaches the same switches in the same order up to it and
    needs it both ways between them. None when they diverge in their switch order first or one runs out."""
    i = 0
    while True:
        names = {r.switches[i] if i < len(r.switches) else None for r in routes}
        if len(names) != 1 or None in names:
            return None
        name = names.pop()
        assert name is not None
        if len({r.need[name] for r in routes}) == 2:
            return name
        i += 1


def _status(level: int, kind: Kind) -> Status:
    return "ruled" if level == STAGING or kind == "pick" else "proposed"


@dataclass(frozen=True)
class HeadSeat:
    mast: str
    role: str
    name: str
    level: int
    node: str | None


@dataclass(frozen=True)
class Pick:
    switch: str
    side: Need


def _both_ways(cross: Sequence[Route], name: str) -> tuple[Need, Kind] | str:
    legs: dict[Need, list[Route]] = {x: [r for r in cross if r.need[name] == x] for x in ("N", "R")}
    bumpers = {x: all(r.bumper for r in legs[x]) for x in legs}
    if bumpers["N"] and bumpers["R"]:
        return "both legs end at bumpers"
    if bumpers["N"] or bumpers["R"]:
        return ("R" if bumpers["N"] else "N"), "yard"
    xover = {x: any(len(r.halves.get(name, ())) > 1 for r in legs[x]) for x in legs}
    if xover["N"] != xover["R"]:
        return ("N" if xover["R"] else "R"), "change_of_line"
    return "both legs reach masts"


def _classify(
    routes: Sequence[Route], pick: Pick | None, level: int, ctx: Context
) -> tuple[list[SwitchCall], list[Unchecked], set[str]]:
    """(checked, unchecked, the yard switches checked) for a head's routes."""
    order: list[str] = []
    for r in routes:
        order += [n for n in r.switches if n not in order]
    checked: list[SwitchCall] = []
    unchecked: list[Unchecked] = []
    yard: set[str] = set()

    def call(name: str, clear: Need, otherwise: Otherwise, kind: Kind) -> None:
        dist = min(r.os_at[name] for r in routes if name in r.os_at)
        checked.append(SwitchCall(name, clear, otherwise, kind, _status(level, kind), dist))

    def skip(name: str, kind: Kind, detail: str = "") -> None:
        unchecked.append(Unchecked(name, kind, _status(level, kind), detail))

    for name in order:
        cross = [r for r in routes if name in r.need]
        needs = {r.need[name] for r in cross}
        if pick is not None and name == pick.switch:
            call(name, pick.side, "Stop", "pick")
            continue
        if len(needs) == 1:
            if len(cross) == len(routes):
                inside = name in ctx.interlocking
                call(name, needs.pop(), "Stop" if inside else "Approach", "every_route")
            else:
                skip(name, "not_every_route")
            continue
        found = _both_ways(cross, name)
        if isinstance(found, str):
            skip(name, "track_pick", found)
            continue
        call(name, found[0], "Approach", found[1])
        if found[1] == "yard":
            yard.add(name)
    return checked, unchecked, yard


def _first_sensor(dest: str, ctx: Context) -> str | None:
    pairs = ctx.by_source.get(dest, ())
    return pairs[0].blocks[0].sensor if pairs and pairs[0].blocks else None


def _past_stop(r: Route, n_stop: int, yard: set[str], ctx: Context) -> tuple[str | None, BlockClass, list[str]]:
    rest = list(r.sensors[n_stop:])
    if not rest:
        return (None if r.bumper else _first_sensor(r.dest, ctx)), "A-next", []
    first, more = rest[0], rest[1:]
    cut = [r.os_at[n] for n in r.switches if n in yard and r.os_at[n] >= n_stop]
    if cut:
        more = [x for x in more if r.sensors.index(x) <= min(cut)]
    return first, "A-own", more


def _off_stop(r: Route, stop: list[str], yard: set[str]) -> list[str]:
    k = 0
    while k < len(r.sensors) and k < len(stop) and r.sensors[k] == stop[k]:
        k += 1
    more = list(r.sensors[k:])
    cut = [r.os_at[n] for n in r.switches if n in yard]
    if cut:
        more = [x for x in more if r.sensors.index(x) < min(cut)]
    return more


def _stop_sensors(
    routes: Sequence[Route], checked: Sequence[SwitchCall], unchecked: Sequence[Unchecked]
) -> list[str] | None:
    clear = {c.name: c.clear for c in checked}
    skipped = {u.name for u in unchecked}
    lined = [r for r in routes if all(r.need[n] == clear[n] for n in r.switches if n in clear)]
    if not lined:
        return None
    r0 = lined[0]
    first_unchecked = next((n for n in r0.switches if n in skipped), None)
    end = r0.os_at[first_unchecked] if first_unchecked else len(r0.sensors) - 1
    return list(r0.sensors[: end + 1])


def _add_loop_halves(approach: dict[str, BlockClass], stop: list[str], ctx: Context) -> list[tuple[str, str]]:
    added = []
    for a in list(approach):
        other = ctx.loop_half.get(a)
        if other and other not in approach and other not in stop:
            approach[other] = approach[a]
            added.append((a, other))
    return added


def _blocks(
    routes: Sequence[Route], checked: Sequence[SwitchCall], unchecked: Sequence[Unchecked], yard: set[str], ctx: Context
) -> tuple[list[HeadBlock], list[str]]:
    stop = _stop_sensors(routes, checked, unchecked)
    if stop is None:
        return [], ["no route agrees with every check: no blocks"]
    dist: dict[str, int] = {s: i for i, s in enumerate(stop)}
    approach: dict[str, BlockClass] = {}
    optional: list[str] = []
    notes: list[str] = []

    def at(sensor: str, d: int) -> None:
        dist[sensor] = min(dist.get(sensor, d), d)

    for r in routes:
        if r.sensors[: len(stop)] == tuple(stop):
            first, cls, more = _past_stop(r, len(stop), yard, ctx)
            if first:
                at(first, len(stop) if cls == "A-own" else len(r.sensors))
            if first and approach.get(first) != "A-own":
                approach[first] = cls
        else:
            more = _off_stop(r, stop, yard)
        for x in more:
            at(x, r.sensors.index(x))
            if x not in optional and x not in stop:
                optional.append(x)
    for a, other in _add_loop_halves(approach, stop, ctx):
        at(other, dist[a])
        notes.append(f"{other}: the other half of {a}'s loop block")
    optional = [x for x in optional if x not in approach and x not in stop]
    out = (
        [HeadBlock(s, "Stop", False, dist[s], "S") for s in stop]
        + [HeadBlock(s, "Approach", False, dist[s], c) for s, c in approach.items()]
        + [HeadBlock(s, "Approach", True, dist[s], "O") for s in optional]
    )
    return out, notes


def head(seat: HeadSeat, routes: Sequence[Route], pick: Pick | None, ctx: Context) -> HeadStandard:
    """One head's settings under the standard, for the routes it lights."""
    checked, unchecked, yard = _classify(routes, pick, seat.level, ctx)
    blocks, notes = _blocks(routes, checked, unchecked, yard, ctx)
    return HeadStandard(
        seat.mast,
        seat.role,
        seat.name,
        seat.level,
        seat.node,
        pick.switch if pick else None,
        tuple(r.dest for r in routes),
        tuple(checked),
        tuple(unchecked),
        tuple(blocks),
        tuple(notes),
    )


def mast_heads(
    mast: Mapping[str, str], routes: Sequence[Route], nodes: Mapping[str, str | None], ctx: Context
) -> tuple[list[HeadStandard], list[str]]:
    """(the mast's heads under the standard, notes on heads it cannot build). `nodes`: head role -> node."""
    heads = {h.role: h for h in heads_of(dict(mast))}
    level = int(mast["level"])
    name = mast["mast"]
    if not heads:
        return [], []
    if not routes:
        return [], [f"{name}: no routes in the snapshot"]
    if mast_type(dict(mast)) not in TWO_HEAD:
        role = next(iter(heads))
        return [head(HeadSeat(name, role, heads[role].name, level, nodes.get(role)), routes, None, ctx)], []
    missing = [r for r in ("T", "B") if r not in heads]
    if missing:
        return [], [f"{name}: a two-head type without a {' or '.join(missing)} head in masts.csv; not built"]
    pick = picking(routes)
    if pick is None:
        notes = [f"{name}: its routes part in their switch order before any switch picks a head; top head only"]
        return [head(HeadSeat(name, "T", heads["T"].name, level, nodes.get("T")), routes, None, ctx)], notes
    out: list[HeadStandard] = []
    notes = []
    sides: tuple[tuple[str, Need], ...] = (("T", "N"), ("B", "R"))
    for role, side in sides:
        mine = [r for r in routes if r.need[pick] == side]
        if not mine:
            notes.append(f"{name} {role}: no route on the {side} side of {pick}")
            continue
        out.append(head(HeadSeat(name, role, heads[role].name, level, nodes.get(role)), mine, Pick(pick, side), ctx))
    return out, notes


def loop_halves(rows: Iterable[devices.MasterRow]) -> dict[str, str]:
    """Sensor user name -> the other half of its split loop block (det:block:X#1 and det:block:X#2)."""
    by_id = {r.id: r.user_name for r in rows if r.layer == "occupancy" and r.user_name}
    out: dict[str, str] = {}
    for i, name in by_id.items():
        m = SPLIT_RE.match(i)
        other = by_id.get(f"det:{m.group(1)}#{'2' if m.group(2) == '1' else '1'}") if m else None
        if other:
            out[name] = other
    return out


def mast_nodes(mast: Mapping[str, str], inp: lcos_head_rules.Inputs) -> dict[str, str | None]:
    heads = heads_of(dict(mast))
    out: dict[str, str | None] = {
        h.role: lcos_head_rules.head_ports((mast["mast"], h.role), h.name, inp)[0] for h in heads
    }
    for h in heads:
        dev = inp.device_heads.get(h.name)
        if out[h.role] is None and dev is not None:
            out[h.role] = f"C{dev.node}"
    placed = next((n for n in out.values() if n), None)
    return {role: n or placed for role, n in out.items()}


@dataclass
class Standard:
    heads: list[HeadStandard]
    notes: list[str]
    inputs: lcos_head_rules.Inputs


def build(inp: lcos_head_rules.Inputs | None = None, levels: Iterable[int] = (1, 2, 3)) -> Standard:
    """Every head of the masts on `levels` under the standard."""
    inp = inp or lcos_head_rules.load_inputs()
    pairs = [p for p in sml_snapshot.pairs(inp.snapshot) if p.enabled or p.source in inp.digicon]
    by_source: dict[str, list[sml_snapshot.Pair]] = {}
    for p in pairs:
        by_source.setdefault(p.source, []).append(p)
    facts = railroad_facts.Sources.under()
    inter = frozenset(f"Switch {s}" for i in railroad_facts.read_interlockings(facts.interlockings) for s in i.switches)
    ctx = Context(by_source, inter, loop_halves(devices.load()))
    wanted = set(levels)
    heads: list[HeadStandard] = []
    notes: list[str] = []
    for mast in inp.masts:
        if int(mast["level"]) not in wanted:
            continue
        nodes = mast_nodes(mast, inp)
        built, why = mast_heads(mast, [Route.of(p) for p in by_source.get(mast["mast"], [])], nodes, ctx)
        heads += built
        notes += why
    return Standard(heads, notes, inp)


def text(h: HeadStandard) -> str:
    lines = [f"{h.id} ({h.node or 'no node'}, {h.status}): pick {h.pick or '-'}; toward {', '.join(h.dests)}"]
    lines += [f"  check {c.name} {c.clear} else {c.otherwise}: {c.reason} [{c.status}]" for c in h.checked]
    lines += [f"  leave {u.name}: {u.reason} [{u.status}]" for u in h.unchecked]
    lines += [
        f"  {label}: {', '.join(s) or '-'}"
        for label, s in (("Stop", h.stop), ("Approach", h.approach), ("optional", h.optional))
    ]
    lines += [f"  note: {n}" for n in h.notes]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=" ".join(__doc__.split("\n\n")[0].split()))
    ap.add_argument("--level", type=int, action="append", choices=(1, 2, 3), help="only masts on this level")
    args = ap.parse_args(argv)
    std = build(levels=args.level or (1, 2, 3))
    for h in std.heads:
        print(text(h))
    for n in std.notes:
        print(f"note: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
