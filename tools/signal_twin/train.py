#!/usr/bin/env hart-python
"""Walk a virtual train through the signal twin, block by block, and check each mast it passes.

A route is a hand list taken from one Signal Mast Logic pair or a chain of them: the turnouts to line, the blocks in
running order (``blocks[0]`` is where the train starts, the approach block of the first mast; the last block is the
approach block of ``dest``, where the train stops) and the masts the train passes, each with the index of the block
it protects (the train passes the mast as it enters that block). Before JMRI starts the route is checked against the
twin copy: every block, turnout and mast exists, each SML pair along it (mast to next mast, the last to ``dest``) is
in the tables, each
pair of neighbouring blocks touches on a Layout Editor panel, and each mast stands on the boundary between the
block before it and the block it protects (on a turnout leg the side is checked too).

The walk posts a known state to every turnout (closed) and layout block occupancy sensor (clear) through
``run_twin.DeviceSetter``, lines the route's turnouts (a TWOSENSOR turnout's feedback sensors follow, and a turnout
sharing them is set with it), occupies ``blocks[0]``, then for each next block: reads the settled aspect of
any mast at that boundary, occupies the block, clears the block ``--length`` behind the head, and watches the mast
drop. Three checks per mast:

* ``clear-ahead``: with the route ahead clear the mast is not Stop before the train reaches it;
* ``stop-when-occupied``: the mast drops to Stop once its first protected block is occupied (a mast already at Stop
  before the train reached it has not dropped, so this fails with ``clear-ahead``);
* ``recovers``: the mast leaves Stop once the train has cleared its blocks (up to the next mast's approach block;
  for the last mast, once the train has left the route).

Event log (``<scratch>/events.jsonl``), one JSON object per line, in time order within a route; meant to be read by
a future session replay on the website:

    {"t": 0.0,  "route": "4RA-24RA", "kind": "start",   "name": "Mast 4RA", "value": "Mast 24RA", "length": 1}
    {"t": 0.1,  "route": "4RA-24RA", "kind": "turnout", "name": "Switch 3", "value": "CLOSED"}
    {"t": 0.4,  "route": "4RA-24RA", "kind": "block",   "name": "OS Switch 3", "value": "occupied"}
    {"t": 4.5,  "route": "4RA-24RA", "kind": "aspect",  "name": "Mast 4RA", "value": "Clear", "phase": "before",
     "block": "OS Switch 3"}
    {"t": 5.2,  "route": "4RA-24RA", "kind": "check",   "name": "Mast 4RA", "value": "pass",
     "rule": "stop-when-occupied", "detail": "Stop"}
    {"t": 30.1, "route": "4RA-24RA", "kind": "end",     "name": "Mast 4RA", "value": "pass"}

``t`` is seconds since the route's walk began (one decimal), ``route`` the route's key and ``name`` a user name (a
block, turnout or mast). ``kind`` is one of ``start`` (``name`` the SML source, ``value`` its destination,
``length`` the train length in blocks), ``turnout`` (``value`` CLOSED or THROWN), ``block`` (``value`` occupied or
clear), ``aspect`` (``value`` the aspect or null; ``phase`` before, after or recovered; ``block`` the block the
train enters past the mast), ``check`` (``value`` pass or fail; ``rule`` one of the three above; ``detail`` the
aspect seen) and ``end`` (``value`` pass or fail for the whole route). Readers ignore keys they do not know.

    python3 tools/signal_twin/train.py --scratch <empty folder> [--route 4RA-24RA ...] [--route-file r.json]

Uses the run_twin safety path: the twin copy, the hardware-free profile, the operating flag check, a loopback JSON
port, JMRI stopped by its process group. ``<scratch>/result.json`` has the per-mast results. Exit 1 when a check
fails or the twin cannot run; the caller decides whether that warns or blocks.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal, NamedTuple, TextIO
from collections.abc import Callable

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
import run_twin  # noqa: E402
from run_twin import (  # noqa: E402
    ACTIVE,
    CLOSED,
    INACTIVE,
    THROWN,
    DeviceSetter,
    JsonClient,
    Names,
    all_block_sensors,
    await_aspect,
    block_sensor,
    shared_feedback,
    system_name,
    turnout_feedback,
)
from twin_tables import TwinError, paths  # noqa: E402

TURNOUT_STATES = {"CLOSED": CLOSED, "THROWN": THROWN}
STOP = "Stop"
LEGS = "abcd"
Rule = Literal["clear-ahead", "stop-when-occupied", "recovers"]


class Route(NamedTuple):
    key: str
    source: str  # the first mast passed
    dest: str  # the last SML destination; the route ends in its approach block
    turnouts: tuple[tuple[str, str], ...]  # (turnout user name, CLOSED or THROWN)
    blocks: tuple[str, ...]  # running order; blocks[0] is the approach block of the first mast
    masts: tuple[tuple[str, int], ...]  # (mast, index of the block it protects), in running order


class MastSite(NamedTuple):
    sides: frozenset[str]  # the blocks on either side of the mast
    protected: str | None  # the block it protects when the panel says which side (a turnout leg)


class Panels(NamedTuple):
    touching: frozenset[frozenset[str]]  # block pairs that meet at a turnout, anchor or edge connector
    masts: dict[str, list[MastSite]]


class Check(NamedTuple):
    mast: str
    rule: Rule
    ok: bool
    aspect: str | None


# Hand lists, each from one SML pair in tables.xml; the panel checks in check_route keep them honest.
ROUTES: dict[str, Route] = {
    r.key: r
    for r in (
        Route(
            "4RA-24RA",
            "Mast 4RA",
            "Mast 24RA",
            (("Switch 3", "CLOSED"), ("Switch 1", "CLOSED")),
            ("Track W-1", "OS Switch 3", "Track 1-3 at 3", "Track 1-3 at 1", "OS Switch 1", "Track Main West"),
            (("Mast 4RA", 1),),
        ),
        Route(
            "40LB-24L-2L",
            "Mast 40LB",
            "Mast 2L",
            (("Switch 39", "CLOSED"), ("Switch 35", "CLOSED"), ("Switch 23", "CLOSED")),
            (
                "Track Helix Outer",
                "OS Switch 39",
                "OS Switch 35b",
                "Track West Ext",
                "OS Switch 23a",
                "Track Main West",
            ),
            (("Mast 40LB", 1), ("Mast 24L", 4)),
        ),
        Route(
            "40LA-24L-2L",
            "Mast 40LA",
            "Mast 2L",
            (("Switch 39", "THROWN"), ("Switch 35", "CLOSED"), ("Switch 23", "CLOSED")),
            ("Track K-1", "OS Switch 39", "OS Switch 35b", "Track West Ext", "OS Switch 23a", "Track Main West"),
            (("Mast 40LA", 1), ("Mast 24L", 4)),
        ),
    )
}


Edges = dict[tuple[str, str], tuple[str, str, str]]  # (panel, ident) -> (block, linked panel, link id)


class _PanelReader:
    """What read_panels collects while it walks the panels: touching block pairs, mast sites and edge connectors."""

    def __init__(self) -> None:
        self.touching: set[frozenset[str]] = set()
        self.masts: dict[str, list[MastSite]] = {}
        self.edges: Edges = {}

    def touch(self, a: str, b: str) -> None:
        if a and b and a != b:
            self.touching.add(frozenset((a, b)))

    def turnouts(self, panel: ET.Element, seg: dict[str, str]) -> None:
        for lt in panel.iter("layoutturnout"):
            main = lt.get("blockname", "")
            legs = {x: lt.get(f"block{x}name") or main for x in LEGS}
            for x in LEGS:
                outside = seg.get(lt.get(f"connect{x}name", ""), "")
                self.touch(outside, legs[x])
                mast = (lt.findtext(f"signal{x.upper()}Mast") or "").strip()
                if mast and outside:
                    self.masts.setdefault(mast, []).append(MastSite(frozenset((outside, legs[x])), legs[x]))
            for a in set(legs.values()):
                for b in set(legs.values()):
                    self.touch(a, b)

    def points(self, panel: ET.Element, seg: dict[str, str]) -> None:
        name = panel.get("name", "")
        for pp in panel.iter("positionablepoint"):
            b1 = seg.get(pp.get("connect1name", ""), "")
            b2 = seg.get(pp.get("connect2name", ""), "")
            self.touch(b1, b2)
            if pp.get("type") == "EDGE_CONNECTOR" and pp.get("linkedpanel"):
                self.edges[(name, pp.get("ident", ""))] = (b1, pp.get("linkedpanel", ""), pp.get("linkpointid", ""))
            for attr in ("eastboundsignalmast", "westboundsignalmast"):
                if pp.get(attr):
                    mast_sites = self.masts.setdefault(pp.get(attr, ""), [])
                    mast_sites.append(MastSite(frozenset(b for b in (b1, b2) if b), None))

    def join_edges(self) -> None:
        for block, other_panel, other_id in self.edges.values():
            if (other_panel, other_id) in self.edges:
                other = self.edges[(other_panel, other_id)][0]
                self.touch(block, other)
                for sites in self.masts.values():  # a mast on an edge connector names one side; the far panel the other
                    for i, site in enumerate(sites):
                        if site.protected is None and site.sides in (frozenset((block,)), frozenset((other,))):
                            sites[i] = MastSite(frozenset((block, other)), None)


def read_panels(root: ET.Element) -> Panels:
    """Block contacts and mast sites from every Layout Editor panel in the tables."""
    reader = _PanelReader()
    for panel in root.iter("LayoutEditor"):
        seg = {s.get("ident", ""): s.get("blockname", "") for s in panel.iter("tracksegment")}
        reader.turnouts(panel, seg)
        reader.points(panel, seg)
    reader.join_edges()
    return Panels(frozenset(reader.touching), reader.masts)


def sml_pairs(root: ET.Element) -> set[tuple[str, str]]:
    return {
        ((sml.findtext("sourceSignalMast") or "").strip(), (dest.findtext("destinationSignalMast") or "").strip())
        for sml in root.iter("signalmastlogic")
        for dest in sml.iter("destinationMast")
    }


def _chain_problems(route: Route, pairs: set[tuple[str, str]]) -> list[str]:
    problems: list[str] = [] if route.masts else ["a route passes at least one mast"]
    chain = [m for m, _ in route.masts] + [route.dest]
    if chain[0] != route.source:
        problems.append(f"the first mast passed must be the route's source {route.source!r}")
    for a, b in zip(chain, chain[1:]):
        if (a, b) not in pairs:
            problems.append(f"no Signal Mast Logic from {a!r} to {b!r}")
    return problems


def _block_problems(route: Route, root: ET.Element, panels: Panels) -> list[str]:
    problems: list[str] = ["a route needs at least two blocks"] if len(route.blocks) < 2 else []
    for block in route.blocks:
        try:
            system_name(root, "sensor", block_sensor(root, block))
        except TwinError as exc:
            problems.append(str(exc))
    for a, b in zip(route.blocks, route.blocks[1:]):
        if frozenset((a, b)) not in panels.touching:
            problems.append(f"blocks {a!r} and {b!r} do not touch on any panel")
    return problems


def _turnout_problems(route: Route, root: ET.Element) -> list[str]:
    problems: list[str] = []
    for name, state in route.turnouts:
        if state not in TURNOUT_STATES:
            problems.append(f"turnout {name!r}: state {state!r} is not CLOSED or THROWN")
        try:
            system_name(root, "turnout", name)
        except TwinError as exc:
            problems.append(str(exc))
    return problems


def _mast_problems(route: Route, panels: Panels) -> list[str]:
    indexes = [i for _, i in route.masts]
    if indexes != sorted(set(indexes)) or any(not 1 <= i < len(route.blocks) for i in indexes):
        return [f"mast block indexes {indexes} must rise and lie in 1..{len(route.blocks) - 1}"]
    problems: list[str] = []
    for mast, i in route.masts:
        sites = panels.masts.get(mast, [])
        before, ahead = route.blocks[i - 1], route.blocks[i]
        if not sites:
            problems.append(f"mast {mast!r} is on no panel")
        elif not any(s.sides == frozenset((before, ahead)) and s.protected in (None, ahead) for s in sites):
            problems.append(f"mast {mast!r} does not face from {before!r} into {ahead!r} on any panel")
    return problems


def check_route(route: Route, root: ET.Element, panels: Panels, pairs: set[tuple[str, str]]) -> list[str]:
    """Problems with a hand-listed route against the twin copy; empty when it can be walked."""
    return [
        *_chain_problems(route, pairs),
        *_block_problems(route, root, panels),
        *_turnout_problems(route, root),
        *_mast_problems(route, panels),
    ]


def load_routes(path: Path) -> dict[str, Route]:
    """Routes from a JSON file: a list of objects with the Route fields; masts and turnouts as pairs."""
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
        routes = [
            Route(
                str(d["key"]),
                str(d["source"]),
                str(d["dest"]),
                tuple((str(n), str(s)) for n, s in d["turnouts"]),
                tuple(str(b) for b in d["blocks"]),
                tuple((str(m), int(i)) for m, i in d["masts"]),
            )
            for d in items
        ]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TwinError(f"cannot read routes from {path}: {exc}") from exc
    keys = [r.key for r in routes]
    repeated = sorted({k for k in keys if keys.count(k) > 1})
    if repeated:
        raise TwinError(f"routes in {path} repeat the key {', '.join(repeated)}")
    return {r.key: r for r in routes}


class Pace(NamedTuple):
    length: int  # the train's length in blocks
    settle: float  # seconds to wait for a mast or turnout to settle or change


class Walk:
    """One route walked over one JSON connection; events go to ``log`` as they happen."""

    def __init__(self, client: JsonClient, root: ET.Element, route: Route, log: TextIO, pace: Pace) -> None:
        if pace.length < 1:
            raise TwinError(f"train length {pace.length} must be at least one block")
        self.client, self.route, self.log = client, route, log
        self.length, self.settle = pace

        self.names = Names(root)
        feedback = turnout_feedback(root, self.names)
        self.setter = DeviceSetter(client, feedback)
        self.shared = shared_feedback(feedback)
        self.sensor = {b: self.names.system("sensor", block_sensor(root, b)) for b in route.blocks}
        self.mast = {m: self.names.system("signalmast", m) for m, _ in route.masts}  # JSON replies by system name
        self.t0 = time.monotonic()
        self.checks: list[Check] = []
        self.aspects: dict[str, dict[str, str | None]] = {m: {} for m, _ in route.masts}

    def event(self, kind: str, name: str, value: Any, **extra: Any) -> None:
        line = {
            "t": round(time.monotonic() - self.t0, 1),
            "route": self.route.key,
            "kind": kind,
            "name": name,
            "value": value,
            **extra,
        }
        self.log.write(json.dumps(line) + "\n")
        self.log.flush()

    def set_block(self, block: str, occupied: bool) -> None:
        self.setter.sensor(self.sensor[block], ACTIVE if occupied else INACTIVE)
        self.event("block", block, "occupied" if occupied else "clear")

    def line_turnout(self, name: str, state_name: str) -> None:
        """Line ``name`` and every turnout sharing its feedback sensors, then wait for its known state."""
        want = TURNOUT_STATES[state_name]
        system = self.names.system("turnout", name)
        for t in (system, *self.shared.get(system, ())):
            self.setter.turnout(t, want)
        deadline = time.monotonic() + self.settle
        while (got := self.client.request("turnout", system).get("state")) != want:
            if time.monotonic() >= deadline:
                raise TwinError(f"turnout {name!r} reads {got} after it was lined {state_name}")
            time.sleep(0.25)
        self.event("turnout", name, state_name)

    def check(self, mast: str, rule: Rule, ok: bool, aspect: str | None) -> None:
        self.checks.append(Check(mast, rule, ok, aspect))
        self.event("check", mast, "pass" if ok else "fail", rule=rule, detail=aspect)

    def read(self, mast: str, phase: str, block: str, done: Callable[[str | None], bool]) -> str | None:
        aspect, _ = await_aspect(self.client, self.mast[mast], done, self.settle)
        self.aspects[mast][phase] = aspect
        self.event("aspect", mast, aspect, phase=phase, block=block)
        return aspect

    def recover(self, occupied: set[str], head: int, done: set[str]) -> None:
        """Check each passed mast whose blocks (to the next mast's approach block) are all clear again."""
        ends = [i for _, i in self.route.masts][1:] + [len(self.route.blocks)]
        for (mast, i), end in zip(self.route.masts, ends):
            section = set(self.route.blocks[i:end])
            if mast in done or head < i or section & occupied:
                continue
            done.add(mast)
            aspect = self.read(mast, "recovered", self.route.blocks[i], lambda a: a not in (None, STOP))
            self.check(mast, "recovers", aspect not in (None, STOP), aspect)

    def run(self, all_sensors: list[str]) -> bool:
        route = self.route
        self.event("start", route.source, route.dest, length=self.length)
        self.setter.set_all_known(all_sensors)
        for name, state in route.turnouts:
            self.line_turnout(name, state)
        at = dict((i, m) for m, i in route.masts)
        occupied: list[str] = []
        recovered: set[str] = set()
        for head, block in enumerate(route.blocks):
            mast = at.get(head)
            if mast is not None:
                before = self.read(mast, "before", block, lambda a: False)
                self.check(mast, "clear-ahead", before not in (None, STOP), before)
            self.set_block(block, True)
            occupied.append(block)
            if mast is not None:
                after = self.read(mast, "after", block, lambda a: a == STOP)
                self.check(mast, "stop-when-occupied", after == STOP and before not in (None, STOP), after)
            if len(occupied) > self.length:
                self.set_block(occupied.pop(0), False)
            self.recover(set(occupied), head, recovered)
        while occupied:  # the train leaves the route
            self.set_block(occupied.pop(0), False)
            self.recover(set(occupied), len(route.blocks), recovered)
        ok = all(c.ok for c in self.checks)
        self.event("end", route.source, "pass" if ok else "fail")
        return ok


def run(args: argparse.Namespace, routes: list[Route]) -> dict[str, Any]:
    t0 = time.monotonic()
    twin, renamed = run_twin.prepare(args.scratch, args.tables, args.port)
    root = ET.parse(twin.tables).getroot()
    panels, pairs = read_panels(root), sml_pairs(root)
    problems = [f"{r.key}: {p}" for r in routes for p in check_route(r, root, panels, pairs)]
    if problems:
        raise TwinError("routes do not match the twin tables:\n  " + "\n  ".join(problems))
    sensors = all_block_sensors(root)
    result: dict[str, Any] = {"renamed": renamed, "length": args.length, "routes": {}}
    proc = run_twin.start_jmri(args.jmri_home, twin, args.scratch / "jmri.log")
    result["pid"] = proc.pid
    try:
        first = Names(root).system("signalmast", routes[0].source)
        client = run_twin.wait_ready(proc, args.port, first, args.timeout, twin)
        result["start_to_ready_s"] = round(time.monotonic() - t0, 1)
        time.sleep(args.settle)
        with (args.scratch / "events.jsonl").open("w", encoding="utf-8") as log:
            for route in routes:
                walk = Walk(client, root, route, log, Pace(args.length, args.settle))
                ok = walk.run(sensors)
                result["routes"][route.key] = {
                    "ok": ok,
                    "aspects": walk.aspects,
                    "failed": [c._asdict() for c in walk.checks if not c.ok],
                    "checks": len(walk.checks),
                }
        client.close()
    except OSError as exc:
        raise TwinError(f"lost the JMRI JSON connection on port {args.port}: {exc}") from exc
    finally:
        result["stop"] = run_twin.stop_jmri(proc)
    result["total_s"] = round(time.monotonic() - t0, 1)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scratch", type=Path, required=True, help="an empty or new folder for this run's files")
    parser.add_argument("--tables", type=Path, default=paths.TABLES_XML)
    parser.add_argument("--jmri-home", type=Path, default=Path("/Applications/JMRI"))
    parser.add_argument("--port", type=int, default=22058, help="JSON server port (not PanelPro's 2056)")
    parser.add_argument("--route", action="append", help=f"a built-in route key (default all: {', '.join(ROUTES)})")
    parser.add_argument("--route-file", type=Path, help="JSON list of routes to walk instead of the built-in ones")
    parser.add_argument("--length", type=int, default=1, help="train length in blocks")
    parser.add_argument("--timeout", type=float, default=240.0, help="seconds to wait for JMRI to be ready")
    parser.add_argument("--settle", type=float, default=4.0, help="seconds to wait for a mast to settle or change")
    args = parser.parse_args(argv)
    try:
        known = load_routes(args.route_file) if args.route_file else ROUTES
        unknown = sorted(set(args.route or []) - set(known))
        if unknown:
            raise TwinError(f"unknown route {', '.join(unknown)}; known: {', '.join(known) or 'none'}")
        routes = [known[k] for k in dict.fromkeys(args.route)] if args.route else list(known.values())
        if not routes:
            raise TwinError("no routes to walk")
        if args.length < 1:
            raise TwinError(f"--length {args.length} must be at least 1")
        args.scratch = args.scratch.resolve()
        if args.scratch.exists() and (not args.scratch.is_dir() or any(args.scratch.iterdir())):
            raise TwinError(f"{args.scratch} is not an empty folder; give a fresh one")
        args.scratch.mkdir(parents=True, exist_ok=True)
        result = run(args, routes)
    except TwinError as exc:
        print(f"train: {exc}", file=sys.stderr)
        return 1
    (args.scratch / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v["ok"] for k, v in result["routes"].items()} | {"total_s": result["total_s"]}))
    return 0 if all(v["ok"] for v in result["routes"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
