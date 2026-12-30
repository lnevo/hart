from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from hartlib.layout import level_panels, levels

Direction = Literal["east", "west"]
State = Literal["CLOSED", "THROWN"]

# why: as JMRI's LayoutTurnout.getConnectivityStateForLayoutBlocks: RH crossover diagonal A-C, LH B-D
THROWN_PAIRS: dict[str, set[frozenset[str]]] = {
    "RH_TURNOUT": {frozenset("AC")},
    "LH_TURNOUT": {frozenset("AC")},
    "WYE_TURNOUT": {frozenset("AC")},
    "RH_XOVER": {frozenset("AC")},
    "LH_XOVER": {frozenset("BD")},
    "DOUBLE_XOVER": {frozenset("AC"), frozenset("BD")},
}
CLOSED_PAIRS: dict[str, set[frozenset[str]]] = {
    "RH_TURNOUT": {frozenset("AB")},
    "LH_TURNOUT": {frozenset("AB")},
    "WYE_TURNOUT": {frozenset("AB")},
    "RH_XOVER": {frozenset("AB"), frozenset("CD")},
    "LH_XOVER": {frozenset("AB"), frozenset("CD")},
    "DOUBLE_XOVER": {frozenset("AB"), frozenset("CD")},
}
BETWEEN = re.compile(r"^(Track \d+-\d+( at \d+)?|OS Switch \d+\w?)$")


@dataclass(frozen=True)
class Switch:
    name: str
    system: str
    kind: str
    closed_continuing: bool
    legs: dict[str, tuple[str, float]]
    x: float


@dataclass(frozen=True)
class Segment:
    ident: str
    block: str
    ends: tuple[tuple[str, str], tuple[str, str]]


@dataclass(frozen=True)
class Step:
    switch: str
    system: str
    state: State


@dataclass(frozen=True)
class Move:
    start: str
    direction: Direction
    end: str
    switches: tuple[Step, ...]
    blocks: tuple[str, ...]


@dataclass
class Panel:
    switches: dict[str, Switch]
    segments: dict[str, Segment]
    points: dict[str, tuple[float, tuple[str, ...]]]
    names: dict[str, str]

    def state_for(self, sw: Switch, a: str, b: str) -> State | None:
        pair = frozenset(a + b)
        closed = CLOSED_PAIRS.get(sw.kind, set())
        thrown = THROWN_PAIRS.get(sw.kind, set())
        if pair in closed:
            return "CLOSED" if sw.closed_continuing else "THROWN"
        if pair in thrown:
            return "THROWN" if sw.closed_continuing else "CLOSED"
        return None


def _block(seg: ET.Element) -> str:
    return seg.get("blockname") or seg.get("ident") or ""


def read_panel(tables: Path, editor: str | None = None) -> Panel:
    editor = editor or level_panels.panel_of(levels.LOWER)
    root = ET.parse(tables).getroot()
    names = {
        (t.findtext("systemName") or ""): (t.findtext("userName") or "")
        for t in root.iter("turnout")
        if t.findtext("systemName")
    }
    le = next(e for e in root.iter("LayoutEditor") if e.get("name") == editor)
    segments: dict[str, Segment] = {}
    for s in le.iter("tracksegment"):
        ends = (
            (s.get("connect1name", ""), _leg(s.get("type1", ""))),
            (s.get("connect2name", ""), _leg(s.get("type2", ""))),
        )
        segments[s.get("ident", "")] = Segment(s.get("ident", ""), _block(s), ends)
    switches: dict[str, Switch] = {}
    for t in le.iter("layoutturnout"):
        legs = {
            k.upper(): (t.get(f"connect{k}name", ""), float(t.get(f"x{k}", "0")))
            for k in "abcd"
            if t.get(f"connect{k}name")
        }
        name = t.get("turnoutname", "")
        switches[t.get("ident", "")] = Switch(
            names.get(name, name),
            name if name.startswith("M2T") else next((k for k, v in names.items() if v == name), name),
            t.get("type", ""),
            t.get("continuing", "2") == "2",
            legs,
            float(t.get("xcen", "0")),
        )
    points = {
        p.get("ident", ""): (
            float(p.get("x", "0")),
            tuple(x for x in (p.get("connect1name"), p.get("connect2name")) if x),
        )
        for p in le.iter("positionablepoint")
    }
    return Panel(switches, segments, points, names)


def _leg(kind: str) -> str:
    return kind.rsplit("_", 1)[1] if kind.startswith("TURNOUT_") else ""


def _node_x(panel: Panel, node: str, leg: str) -> float:
    if node in panel.switches:
        sw = panel.switches[node]
        return sw.legs[leg][1] if leg in sw.legs else sw.x
    return panel.points.get(node, (0.0, ()))[0]


def _onward(panel: Panel, seg: Segment, came_from: tuple[str, str]) -> tuple[str, str]:
    return seg.ends[1] if seg.ends[0] == came_from else seg.ends[0]


def _next_segment(panel: Panel, seg_id: str, node: str) -> str | None:
    pt = panel.points.get(node)
    if not pt:
        return None
    others = [s for s in pt[1] if s != seg_id]
    return others[0] if others else None


@dataclass(frozen=True)
class Search:  # why: what stays fixed during one walk: the panel, the start, the way, and where moves are collected
    panel: Panel
    start: str
    direction: Direction
    out: list[Move]


@dataclass(frozen=True)
class Trail:  # why: the way so far: switches set, blocks passed, switches already crossed
    steps: list[Step]
    blocks: list[str]
    seen: frozenset[str]


def moves_from(panel: Panel, start: str, direction: Direction) -> list[Move]:
    out: list[Move] = []
    search = Search(panel, start, direction, out)
    for seg in panel.segments.values():
        if seg.block != start:
            continue
        (n1, l1), (n2, l2) = seg.ends
        x1, x2 = _node_x(panel, n1, l1), _node_x(panel, n2, l2)
        ahead = (n2, l2) if (x2 > x1) == (direction == "east") else (n1, l1)
        _walk(search, seg.ident, ahead, Trail([], [], frozenset()))
    unique = {(m.end, m.switches): m for m in out}
    return sorted(unique.values(), key=lambda m: (m.end, len(m.switches)))


def _walk(search: Search, seg_id: str, node: tuple[str, str], trail: Trail) -> None:
    panel = search.panel
    name, leg = node
    if name in trail.seen:
        return
    if name not in panel.switches:
        nxt = _next_segment(panel, seg_id, name)
        if nxt is None:
            return
        _arrive(search, panel.segments[nxt], (name, ""), trail)
        return
    sw = panel.switches[name]
    for exit_leg, (seg_ref, _x) in sw.legs.items():
        if exit_leg == leg:
            continue
        state = panel.state_for(sw, leg, exit_leg)
        if state is None or seg_ref not in panel.segments:
            continue
        step = Step(sw.name, sw.system, state)
        onward = Trail([*trail.steps, step], trail.blocks, trail.seen | {name})
        _arrive(search, panel.segments[seg_ref], (name, exit_leg), onward)


def _arrive(search: Search, seg: Segment, came_from: tuple[str, str], trail: Trail) -> None:
    if seg.block != search.start and trail.steps and not BETWEEN.match(seg.block):
        search.out.append(Move(search.start, search.direction, seg.block, tuple(trail.steps), tuple(trail.blocks)))
        return
    if seg.block != search.start and seg.block not in trail.blocks:
        trail = Trail(trail.steps, [*trail.blocks, seg.block], trail.seen)
    _walk(search, seg.ident, _onward(search.panel, seg, came_from), trail)


def occupancy_topics(tables: Path) -> dict[str, str]:
    root = ET.parse(tables).getroot()
    system = {
        (s.findtext("userName") or ""): (s.findtext("systemName") or "")
        for s in root.iter("sensor")
        if (s.findtext("systemName") or "").startswith("M2S")
    }
    out: dict[str, str] = {}
    for b in root.iter("block"):
        name, occ = b.findtext("userName"), b.findtext("occupancysensor")
        if name and occ:
            sn = occ if occ.startswith("M2S") else system.get(occ, "")
            if sn:
                out[name] = f"track/sensor/{sn.removeprefix('M2S')}"
    return out
