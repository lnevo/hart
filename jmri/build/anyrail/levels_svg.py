#!/usr/bin/env hart-python
"""Draw each level of an AnyRail plan to scale, as SVG fragments.

    python3 jmri/build/anyrail/levels_svg.py [PLAN.any] [OUT_DIR] [--check]

Reads the plan with the schematic-maps plugin's plan reader (`schematic anyplan`, its schematic.anyplan module, from
the pinned submodule) and writes a drawing per level (lower.svg, main.svg; none for an empty level) and levels_meta.json into OUT_DIR
(`jmri/build/anyrail/levels/`, committed, so the track plan page builds without the plan). `--check` writes nothing and
stops when the committed files differ from what the plan gives, and prints SKIPPED, passing, when the default plan
is not on this machine (never in CI). PLAN.any is plan_source.PLAN unless given. The plan is the owner's, private, and never committed;
only the railroad's track is read (plan_source.railroad_parts), so no scenery or building (third-party copyright) reaches a drawing.

Coordinates are plan centimetres, y down, so the drawings line up. What a drawing holds:

- The decks, the climbs between them and which of those are helixes are found in the plan (plan_shape.shape). A level is
  the decks joined by any climb but a helix, in one drawing; plan.json names it by about how high it lies.
- A climb is drawn dotted. A helix track is drawn on the level it reaches for its top layer, down to where it first
  passes under itself or under another helix track, and on the level it starts from below that. Its two shares in
  levels_meta.json are parted at Shape.cut_cm. Any other climb is drawn on the level it climbs from.
- A turnout is labelled with the owner's switch number from the relabel edit of its level's section of
  plan_overrides.json, by its position in the plan drawn; one the edits do not name carries its T number.
"""

from __future__ import annotations

import argparse
import collections
import importlib
import json
import math
import os
import re
import sys
import types
from collections.abc import Iterable, Mapping, Sequence, Set
from pathlib import Path
from typing import Literal, NamedTuple, NotRequired, TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import layer_files, railroad_facts, relabel_places  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import plan_source  # noqa: E402

hartlib.root.use("jmri/build/anyrail")
import level_labels  # noqa: E402
import plan_shape  # noqa: E402
from level_labels import Line, Point, crossing, to_segment  # noqa: E402

Level = str  # a level's name in plan.json


def le_common() -> types.ModuleType:
    """jmri/build/schematic/le_common.py, which finds the pinned schematic-maps plugin. Imported only when the plan is read,
    so levels_page.py (which imports this file for switch_key) never loads the Layout Editor build's modules."""
    return importlib.import_module("le_common")


def anyplan() -> types.ModuleType:
    """The plugin's plan reader, schematic.anyplan (le_common.plugin_module: the pinned submodule, or SCHEMATIC_PLUGIN;
    le_common.BuildError when it is missing, off its pin or has no such module)."""
    module: types.ModuleType = le_common().plugin_module("anyplan")
    return module


def switch_key(label: str) -> tuple[int, str]:
    """Sort key for switch labels: by the leading number ("7", "101A/103A", "211A"), then the text; T labels last."""
    m = re.match(r"\d+", label)
    return (int(m.group()) if m else 10**6, label)


OVERLAP_CM = 1.5  # a helix track lies this close in plan to where it ran one turn higher
SELF_GAP_CM = 100.0  # ... and that far back along the track, so a piece's own next points never count
CLEAR_CM = 1.0  # another helix track this much higher where they cross is over this one
DEFAULT_PLAN = plan_source.PLAN  # the page draws every level from one plan
NAMED = plan_source.FACTS.levels


class LevelsError(ValueError):
    pass


# The plan as the schematic-maps plugin's reader (schematic.anyplan.read) gives it: plain dicts, typed here by the
# keys this file reads.
class End(TypedDict):
    x: float
    y: float
    z: float
    a: float  # heading, radians


PartKind = Literal["end", "track", "turnout", "threeway", "double_crossover", "crossing"]


class Part(TypedDict):
    index: int
    kind: PartKind
    ends: list[End]
    curve: Sequence[Sequence[float]] | None  # cubic Bezier control points (x, y) of a two-ended part
    cm: float | None  # a two-ended part's length
    points: NotRequired[int]  # a turnout's or three-way's points end


Link = tuple[int, int, int, int]  # (part, end, part, end): two ends that meet


class LevelCut(TypedDict):
    """anyplan.level_cuts: a run that climbs through the cut, its ends and its length on each side."""

    low: tuple[int, int]
    high: tuple[int, int]
    low_cm: float
    high_cm: float


Point3 = tuple[float, float, float]
Segment3 = tuple[Point3, Point3]
Names = Mapping[Level, Mapping[str, str]]  # labels(): {level: {plan label: owner's switch number}}


class Cut(NamedTuple):
    """The piece a helix track's top layer ends in, split there: (x, y) points above and below the split, and the
    share of the piece's length above it."""

    piece: int
    upper: list[Point]
    lower: list[Point]
    share: float


class TopLayer(NamedTuple):
    whole: set[int]  # the pieces of the top layer drawn whole
    cut: Cut


class Split(NamedTuple):
    """One level's part of a helix piece split between two levels: its points and its share of the plan length."""

    points: list[Point]
    cm: float


class Found(NamedTuple):
    """What find() makes of a plan: its shape, the name of each deck's level, and the plan's joins."""

    shape: plan_shape.Shape
    names: list[Level]  # one per deck, lowest first
    links: list[Link]

    def level(self, deck: int | None, cm: float) -> Level:
        """The level of a climb's end: its deck's, or the nearest deck's for one that ends on none."""
        decks = self.shape.decks
        return self.names[min(range(len(decks)), key=lambda n: abs(decks[n].cm - cm)) if deck is None else deck]

    def ends(self, climb: plan_shape.Climb) -> tuple[Level, Level]:
        """The levels a climb runs from and to."""
        return self.level(climb.foot, climb.foot_cm), self.level(climb.top, climb.top_cm)


class Assignment(NamedTuple):
    """assign()'s result: each part's level, the pieces of the climbs, drawn dotted, and the pieces a helix layer
    splits between two levels."""

    where: dict[int, Level]
    ramp: set[int]
    partial: dict[int, dict[Level, Split]]


class HeightCount(TypedDict):
    """The switches that sit at one of a level's heights."""

    cm: float
    switches: int


class LevelCounts(TypedDict):
    """A level's entry in levels_meta.json, less its height."""

    switches: int
    crossovers: int
    threeways: int
    flex: int
    flex_m: float
    ramp_m: float
    bbox: list[float]
    labels: list[str]


class HelixTrack(TypedDict):
    foot: str  # the owner's number of the switch at its foot
    top: str  # ... and at its top
    top_cm: float  # the height that switch sits at
    cm: float  # its length along the flex
    below_cut_cm: float  # the part of it below the cut
    cut_cm: NotRequired[float]  # its own cut, when that is not the plan's cut_cm


class Ramp(TypedDict):
    foot: Level
    top: Level
    flex_m: float


def bezier(ctrl: Sequence[Sequence[float]], n: int = 14) -> list[Point]:
    """Points along the cubic Bezier segments of ``ctrl``, n + 1 per segment."""
    out: list[Point] = []
    for s in range(0, len(ctrl) - 3, 3):
        q = ctrl[s : s + 4]
        for i in range(n + 1):
            t = i / n
            u = 1 - t
            x, y = (
                u**3 * q[0][j] + 3 * u * u * t * q[1][j] + 3 * u * t * t * q[2][j] + t**3 * q[3][j] for j in range(2)
            )
            out.append((x, y))
    return out


def poly(pts: Iterable[Sequence[float]]) -> str:
    return " ".join("%.1f,%.1f" % (x, y) for x, y in pts)


def plan_version(path: str | Path) -> str:
    try:
        return plan_source.plan_version(path)
    except ValueError as exc:
        raise LevelsError(str(exc)) from exc


def _by_index(parts: Iterable[Part]) -> dict[int, Part]:
    return {p["index"]: p for p in parts}


def _height_span(p: Part) -> float:
    return max(e["z"] for e in p["ends"]) - min(e["z"] for e in p["ends"])


def _cm(p: Part) -> float:
    """A two-ended part's length; the plan reader gives one for every two-ended part."""
    if p["cm"] is None:
        raise LevelsError(f"T{p['index']} has no length in the plan")
    return p["cm"]


def find(parts: Sequence[Part]) -> Found:
    """The plan's shape with its levels named from plan.json."""
    links: list[Link] = anyplan().joins(parts)[0]
    found = plan_shape.shape(parts, links)
    if not found.decks:
        raise LevelsError("the plan has no level track, so no level to draw")
    if found.steps:
        steep = ", ".join(f"T{i}" for i in found.steps)
        raise LevelsError(f"{steep}: rises more than {plan_shape.STEEPEST_PCT:g}% of its length; fix its heights")
    for p in parts:
        if len(p["ends"]) > 2 and _height_span(p) > anyplan().LEVEL_CM:
            raise LevelsError(f"T{p['index']} is a turnout that is not level")
    return Found(found, plan_shape.level_names(found, {row.name: row.cm for row in NAMED}), links)


def helix_walk(parts: Sequence[Part], links: Iterable[Link], chain: Set[int]) -> list[tuple[int, list[Point3]]]:
    """A helix track's pieces from its highest end down: [(piece, points)], each piece's points (x, y, z) in walking
    order."""
    by_index = _by_index(parts)
    nxt: dict[int, set[int]] = collections.defaultdict(set)
    for a, _ea, b, _eb in links:
        if a in chain and b in chain:
            nxt[a].add(b)
            nxt[b].add(a)
    ends = list(chain) if len(chain) == 1 else [i for i in chain if len(nxt[i]) < 2]
    if len(ends) not in (1, 2):
        raise LevelsError(
            f"the helix track of T{min(chain)} does not form one run (its ends are "
            f"{', '.join('T%d' % i for i in sorted(ends))})"
        )
    start = max(ends, key=lambda i: max(e["z"] for e in by_index[i]["ends"]))
    top_end = max(by_index[start]["ends"], key=lambda e: e["z"])
    here: int | None = start
    last: Point = (top_end["x"], top_end["y"])
    seen: set[int] = set()
    out: list[tuple[int, list[Point3]]] = []
    while here is not None:
        curve = by_index[here]["curve"]
        if not curve:
            raise LevelsError(f"T{here} has no curve in the plan")
        pts = bezier(curve)
        if math.dist(pts[-1], last) < math.dist(pts[0], last):
            pts = pts[::-1]
        e0, e1 = sorted(by_index[here]["ends"], key=lambda e: math.dist((e["x"], e["y"]), pts[0]))
        n = max(len(pts) - 1, 1)  # the height runs evenly along the piece from the end the walk enters at
        out.append((here, [(q[0], q[1], e0["z"] + (e1["z"] - e0["z"]) * k / n) for k, q in enumerate(pts)]))
        seen.add(here)
        last = pts[-1]
        here = next(iter(nxt[here] - seen), None)
    return out


def _crosses(p1: Sequence[float], p2: Sequence[float], q1: Sequence[float], q2: Sequence[float]) -> bool:
    """True when segment p1-p2 crosses segment q1-q2."""
    return crossing(p1, p2, q1, q2) is not None


def top_layer(walk: Sequence[tuple[int, Sequence[Point3]]], others: Sequence[Segment3] = ()) -> TopLayer | None:
    """The top layer of one helix track, as the level it reaches draws it: its walk down to the first point where it
    passes under track: its own track more than SELF_GAP_CM back along it (within OVERLAP_CM in plan of that track,
    or crossing it), or a segment of another helix track in `others` that is more than CLEAR_CM higher where they
    cross. None when the track never passes under anything (less than one turn).
    """
    segs: list[tuple[Point3, Point3, float]] = []  # (a, b, distance along the track at b)
    whole: set[int] = set()
    s = 0.0
    for piece, pts in walk:
        run = sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:])) or 1.0
        done = 0.0
        for k in range(1, len(pts)):
            a, q = pts[k - 1], pts[k]
            step = math.dist(a[:2], q[:2])
            s += step
            old = [o for o in segs if s - o[2] > SELF_GAP_CM]
            under = any(to_segment(q, o[0], o[1]) < OVERLAP_CM or _crosses(a, q, o[0], o[1]) for o in old) or any(
                _higher(a, q, o) for o in others
            )
            if under:
                flat: list[Point] = [(p[0], p[1]) for p in pts]
                return TopLayer(whole, Cut(piece, flat[:k], flat[k - 1 :], done / run))
            segs.append((a, q, s))
            done += step
        whole.add(piece)
    return None


def _higher(a: Point3, q: Point3, other: Segment3) -> bool:
    """True when segment `other` ((x, y, z), (x, y, z)) crosses a-q and lies more than CLEAR_CM above it there."""
    hit = crossing(a, q, other[0], other[1])
    if hit is None:
        return False
    t, u = hit
    return other[0][2] + u * (other[1][2] - other[0][2]) > a[2] + t * (q[2] - a[2]) + CLEAR_CM


def top_layers(parts: Sequence[Part], links: Sequence[Link], chains: Sequence[Set[int]]) -> dict[int, TopLayer | None]:
    """{chain index: top layer or None} for the helix tracks from the lower level: each cut where it first passes under
    itself or under a higher part of another track. Every other track is taken whole, so the result does not depend
    on the order the tracks are taken in."""
    walks = {n: helix_walk(parts, links, c) for n, c in enumerate(chains)}
    segs = {n: [(a, b) for _piece, pts in w for a, b in zip(pts, pts[1:])] for n, w in walks.items()}
    return {n: top_layer(w, [o for m in walks if m != n for o in segs[m]]) for n, w in walks.items()}


def assign(parts: Sequence[Part], found: Found) -> Assignment:
    """{part index: level} for every part; the pieces of every climb are `ramp`."""
    by_index = _by_index(parts)
    where = {i: name for deck, name in zip(found.shape.decks, found.names) for i in deck.parts}
    ramp: set[int] = set()
    partial: dict[int, dict[Level, Split]] = {}
    helixes = [c for c in found.shape.helixes() if len(set(found.ends(c))) == 2]
    layers = top_layers(parts, found.links, [c.parts for c in helixes])
    for climb in found.shape.climbs:
        bottom, top = found.ends(climb)
        layer = layers[helixes.index(climb)] if climb in helixes else None
        if layer:
            cut = layer.cut
            cm = _cm(by_index[cut.piece])
            partial[cut.piece] = {top: Split(cut.upper, cm * cut.share), bottom: Split(cut.lower, cm * (1 - cut.share))}
        for i in climb.parts:
            where[i] = top if layer and i in layer.whole else bottom
            ramp.add(i)
    for i, p in by_index.items():
        where.setdefault(i, found.level(None, p["ends"][0]["z"]))  # a short level piece at a height of its own
    return Assignment(where, ramp, partial)


def labels(plan_path: str | Path) -> Names:
    """{level: {plan label: owner's switch number}} of the plan drawn: each level's relabel places in plan_overrides.json,
    looked up in the plugin's graph of that plan (schematic.any_graph), whose labels are the plan's own T numbers."""
    nodes = le_common().plugin_module("any_graph").read(plan_path)["nodes"]
    folder = railroad_facts.Sources.under().plan_overrides.parent
    try:
        return {
            row.name: relabel_places.relabel_map(layer_files.read("plan_overrides", row.section, folder), nodes)
            for row in NAMED
        }
    except (relabel_places.TrackNameError, layer_files.LayerFileError) as exc:
        raise LevelsError(f"{Path(plan_path).name}: {exc}") from exc


def label_of(p: Part, names: Mapping[str, str]) -> str:
    t = "T%d" % p["index"]
    if p["kind"] == "threeway":  # the plugin labels its halves T<n> and T<n>b
        return "/".join(sorted(names[k] for k in (t, f"{t}b") if k in names)) or t
    return names.get(t, t)


def _double_crossover_lines(p: Part, e: Sequence[Point]) -> list[Line]:
    """A double crossover's four rails and the X between them."""
    # a side is the two ends that lie closest together (a track spacing apart, against the crossover's length);
    # the end headings are not along the track in every file, so they are not used
    pairings = [([0, m], [i for i in range(1, 4) if i != m]) for m in (1, 2, 3)]
    spread = sorted((math.dist(e[a[0]], e[a[1]]) + math.dist(e[b[0]], e[b[1]]), a, b) for a, b in pairings)
    if spread[1][0] - spread[0][0] < 1e-6:
        raise LevelsError(f"T{p['index']}: cannot tell the two sides of the double crossover")
    _, s1, s2 = spread[0]
    out: list[Line] = []
    # the track runs from one side's middle to the other's; the end headings are not along it in every file
    c1 = [sum(e[i][k] for i in s1) / 2 for k in (0, 1)]
    c2 = [sum(e[i][k] for i in s2) / 2 for k in (0, 1)]
    run = math.dist(c1, c2)
    if run < 1e-6:
        raise LevelsError(f"T{p['index']}: the double crossover's two sides sit at the same place")
    ux, uy = (c2[0] - c1[0]) / run, (c2[1] - c1[1]) / run
    if abs(abs((e[s1[0]][0] - e[s1[1]][0]) * -uy + (e[s1[0]][1] - e[s1[1]][1]) * ux)) < 1e-6:
        raise LevelsError(f"T{p['index']}: the double crossover's two rails lie on one line")

    def mid(q: Point, r: Point, f: float) -> Point:
        return (q[0] + (r[0] - q[0]) * f, q[1] + (r[1] - q[1]) * f)

    for i in s1:  # a rail runs straight across to the end on the other side that lies closest abeam
        j = min(s2, key=lambda m: abs((e[m][0] - e[i][0]) * -uy + (e[m][1] - e[i][1]) * ux))
        out.append(e[i] + e[j])
        other = [m for m in s2 if m != j][0]
        out.append(mid(e[i], e[other], 0.3) + mid(e[i], e[other], 0.7))
    return out


def turnout_lines(p: Part) -> list[Line]:
    """[(x1, y1, x2, y2)] drawing a turnout: the toe to each leg and the legs to each other; a three-way's points
    to its three legs; a double crossover's four rails and the X between them."""
    e: list[Point] = [(a["x"], a["y"]) for a in p["ends"]]
    k = p["kind"]
    if k == "turnout":
        toe = e[p["points"]]
        legs = [e[i] for i in range(3) if i != p["points"]]
        return [toe + leg for leg in legs] + [legs[0] + legs[1]]
    if k == "threeway":
        toe = e[p["points"]]
        return [toe + e[i] for i in range(4) if i != p["points"]]
    if k == "double_crossover":
        return _double_crossover_lines(p, e)
    raise LevelsError(f"T{p['index']} is a {k}, which this drawing has no symbol for")


class _Sheet:
    """One level's drawing as draw() builds it: the SVG lines, every drawn point, and the lengths and labels."""

    def __init__(self) -> None:
        self.out: list[str] = []
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.flex_cm, self.flex_n, self.ramp_cm = 0.0, 0, 0.0
        self.track: list[Line] = []
        self.switches: list[level_labels.Switch] = []

    def take(self, pts: Iterable[Sequence[float]]) -> None:
        for q in pts:
            self.xs.append(q[0])
            self.ys.append(q[1])

    def polyline(self, cls: str, pts: Sequence[Point]) -> None:
        self.take(pts)
        self.track += [(*a, *b) for a, b in zip(pts, pts[1:])]
        self.out.append('<polyline class="%s" points="%s"/>' % (cls, poly(pts)))

    def turnout(self, p: Part, label: str) -> None:
        lines = turnout_lines(p)
        for x1, y1, x2, y2 in lines:
            self.out.append('<line class="to" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (x1, y1, x2, y2))
        self.take([(a["x"], a["y"]) for a in p["ends"]])
        cx = sum(a["x"] for a in p["ends"]) / len(p["ends"])
        cy = sum(a["y"] for a in p["ends"]) / len(p["ends"])
        self.switches.append(level_labels.Switch(label, (cx, cy), lines))

    def label_switches(self) -> None:
        for p in level_labels.place(self.switches, self.track):
            if p.leader:
                self.out.append('<line class="tk" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % p.leader)
            self.out.append('<text class="tl" x="%.1f" y="%.1f">%s</text>' % (p.x, p.y, p.label))

    def bbox(self) -> list[float]:
        if not self.xs:
            return [0.0] * 4
        return [round(min(self.xs), 1), round(min(self.ys), 1), round(max(self.xs), 1), round(max(self.ys), 1)]


def _draw_part(sheet: _Sheet, p: Part, ramp: set[int], names: Mapping[str, str]) -> None:
    """Draw one part on its level: flex as a polyline (dotted for a ramp), a turnout as lines and its label."""
    if len(p["ends"]) == 2:
        if not p["curve"]:
            raise LevelsError(f"T{p['index']} has no curve in the plan")
        cm = _cm(p)
        if p["index"] in ramp:
            sheet.polyline("ramp", bezier(p["curve"]))
            sheet.ramp_cm += cm
        else:
            sheet.polyline("trk", bezier(p["curve"]))
            sheet.flex_cm += cm
            sheet.flex_n += 1
        return
    if len(p["ends"]) < 3:
        raise LevelsError(f"T{p['index']} has {len(p['ends'])} end; a buffer stop is not drawn")
    sheet.turnout(p, label_of(p, names))


def draw(
    parts: Sequence[Part],
    where: Mapping[int, Level],
    ramp: set[int],
    level: Level,
    partial: Mapping[int, Mapping[Level, Split]] | None = None,
    names: Mapping[str, str] | None = None,
) -> tuple[str, LevelCounts]:
    """(svg text, counts) of one level. names: the level's entry of labels(). partial: the helix pieces split between two levels, drawn on each from its own
    points and counted at its share of the piece's plan length."""
    partial = partial or {}
    sheet = _Sheet()
    for by_level in partial.values():
        split = by_level.get(level)
        if split is not None and len(split.points) > 1:
            sheet.polyline("ramp", split.points)
            sheet.ramp_cm += split.cm
    for p in parts:
        if where[p["index"]] == level and p["index"] not in partial:
            _draw_part(sheet, p, ramp, names or {})
    sheet.label_switches()
    on_level = [p for p in parts if where[p["index"]] == level]
    counts = LevelCounts(
        switches=len(sheet.switches),
        crossovers=sum(1 for p in on_level if p["kind"] == "double_crossover"),
        threeways=sum(1 for p in on_level if p["kind"] == "threeway"),
        flex=sheet.flex_n,
        flex_m=round(sheet.flex_cm / 100, 2),
        ramp_m=round(sheet.ramp_cm / 100, 2),
        bbox=sheet.bbox(),
        labels=sorted((s.label for s in sheet.switches), key=switch_key),
    )
    return "\n".join(sheet.out) + "\n", counts


def _run_through(parts: Sequence[Part], links: Sequence[Link], cut: LevelCut) -> set[int]:
    """The two-ended parts of a run that level_cuts gave."""
    ends = {(a, ka): (b, kb) for a, ka, b, kb in links} | {(b, kb): (a, ka) for a, ka, b, kb in links}
    here, out = ends[cut["low"]], set()
    while len(parts[here[0]]["ends"]) == 2:
        out.add(here[0])
        here = ends[(here[0], 1 - here[1])]
    return out


def helix_tracks(parts: Sequence[Part], found: Found, where: Mapping[int, Level], names: Names) -> list[HelixTrack]:
    """Each helix track's run from switch to switch, parted at its cut (the plugin's level_cuts) and named by the
    owner's numbers of the switches at its ends."""
    out: list[HelixTrack] = []
    helixes = found.shape.helixes()
    heights = sorted({found.shape.cut_cm(h) for h in helixes})
    for z in heights:
        mine = {i for h in helixes if found.shape.cut_cm(h) == z for i in h.parts}
        cuts: list[LevelCut] = anyplan().level_cuts(parts, found.links, z)
        for c in cuts:
            if not mine & _run_through(parts, found.links, c):
                continue
            foot, top = (label_of(parts[part], names.get(where[part], {})) for part, _end in (c["low"], c["high"]))
            row = HelixTrack(
                foot=foot,
                top=top,
                top_cm=round(parts[c["high"][0]]["ends"][0]["z"], 2),
                cm=round(c["low_cm"] + c["high_cm"], 1),
                below_cut_cm=round(c["low_cm"], 1),
            )
            if z != heights[0]:
                row["cut_cm"] = z
            out.append(row)
    return sorted(out, key=lambda t: t["foot"])


def ramps(parts: Sequence[Part], found: Found) -> list[Ramp]:
    """Each climb: the levels its ends lie on and the flex length of its pieces."""
    by_index = _by_index(parts)
    out: list[Ramp] = []
    for climb in found.shape.climbs:
        foot, top = found.ends(climb)
        out.append(Ramp(foot=foot, top=top, flex_m=round(sum(_cm(by_index[i]) for i in climb.parts) / 100, 2)))
    return sorted(out, key=lambda r: (found.names.index(r["foot"]), found.names.index(r["top"]), r["flex_m"]))


def _max_grade_pct(parts: Sequence[Part], ramp: Set[int]) -> float:
    """The steepest ramp piece's grade, per cent; 0 for a flat plan."""
    return round(max((100 * _height_span(p) / _cm(p) for p in parts if p["index"] in ramp), default=0.0), 2)


def _level_meta(level: Level, counts: LevelCounts, found: Found, on_level: Sequence[Part]) -> dict[str, object]:
    """A level's entry in levels_meta.json: height_cm is its lowest height, left out for an empty level, and heights
    the switches at each of its heights, lowest first (its lowest deck's when it has no switch)."""
    at = collections.Counter(round(p["ends"][0]["z"], 2) for p in on_level if len(p["ends"]) > 2)
    if not at and level in found.names:
        at[found.shape.decks[found.names.index(level)].cm] = 0
    rows = [HeightCount(cm=z, switches=at[z]) for z in sorted(at)]
    return dict(height_cm=rows[0]["cm"], heights=rows, **counts) if rows else dict(heights=rows, **counts)


def build(plan_path: str | Path) -> dict[str, str]:
    """{file name: text} of every output."""
    whole: list[Part] = anyplan().read(plan_path)
    parts: list[Part] = plan_source.railroad_parts(anyplan(), whole)
    if len(parts) != len(whole):
        print(f"levels_svg: {len(whole) - len(parts)} of {len(whole)} parts are loose from the railroad and left out")
    found = find(parts)
    where, ramp, partial = assign(parts, found)
    names = labels(plan_path)
    files: dict[str, str] = {}
    counts: dict[Level, LevelCounts] = {}
    for level in dict.fromkeys([*found.names, *names]):
        svg, counts[level] = draw(parts, where, ramp, level, partial, names.get(level, {}))
        if level in found.names:  # an empty level has no drawing
            files[level + ".svg"] = svg
    on = {level: [p for p in parts if where[p["index"]] == level] for level in counts}
    meta: dict[str, object] = dict(
        plan=plan_version(plan_path),
        parts=len(parts),
        levels={level: _level_meta(level, c, found, on[level]) for level, c in counts.items()},
        helix=helix_tracks(whole, found, where, names),
        ramps=ramps(parts, found),
        max_grade_pct=_max_grade_pct(parts, ramp),
    )
    if helixes := found.shape.helixes():
        meta["cut_cm"] = min(found.shape.cut_cm(h) for h in helixes)
    drawn = sum(c["switches"] for c in counts.values())
    total = sum(1 for p in parts if len(p["ends"]) > 2)
    flat = sum(c["flex"] for c in counts.values())
    flex_all = sum(1 for p in parts if len(p["ends"]) == 2 and p["index"] not in ramp)
    if drawn != total or flat != flex_all:  # every part is drawn once
        raise LevelsError(f"drew {drawn} of {total} switches and {flat} of {flex_all} flex pieces")
    files["levels_meta.json"] = json.dumps(meta, indent=1, sort_keys=True) + "\n"
    return files


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("plan", nargs="?", default=str(DEFAULT_PLAN), help="the AnyRail .any file (default: %(default)s)")
    ap.add_argument("out", nargs="?", default=str(Path(__file__).resolve().parent / "levels"))
    ap.add_argument("--check", action="store_true", help="write nothing; fail if the committed files differ")
    a = ap.parse_args(argv)
    if a.check and not Path(a.plan).is_file():
        if Path(a.plan) != DEFAULT_PLAN:
            print(f"levels_svg: {a.plan} does not exist", file=sys.stderr)
            return 2
        print(f"levels_svg: SKIPPED, not checked: {a.plan} is not on this machine")
        return 0
    try:
        reader = anyplan()
    except le_common().BuildError as e:
        if a.check and os.environ.get("SCHEMATIC_REQUIRED") != "1":  # as the schematic checks in factory/check.sh
            print(f"levels_svg: SKIPPED, the schematic-maps plugin: {e}")
            return 0
        print(f"levels_svg: the schematic-maps plugin: {e}", file=sys.stderr)
        return 2
    try:
        files = build(a.plan)
    except (LevelsError, level_labels.LabelError, reader.PlanError, OSError) as e:
        print(f"levels_svg: {e}", file=sys.stderr)
        return 2
    except ValueError as e:  # an empty level or a plan with no ramps reaches max() or min()
        print(f"levels_svg: the plan has a level or ramp set with no parts ({e})", file=sys.stderr)
        return 2
    out = Path(a.out)
    if a.check:
        stale = [n for n, t in files.items() if not (out / n).is_file() or (out / n).read_text() != t]
        if stale:
            print(
                f"levels_svg: {', '.join(stale)} in {out} differ from the plan; rerun without --check", file=sys.stderr
            )
            return 1
        print("levels_svg: the committed drawings match the plan")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for n, t in files.items():
        (out / n).write_text(t)
    print(f"wrote {len(files)} files to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
